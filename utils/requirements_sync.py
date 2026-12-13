"""requirements.txt ni o'rnatilgan kutubxonalar versiyalari bilan to'ldirish.

``pip install mplfinance`` kabi buyruqdan keyin ro'yxatni qo'lda yangilash o'rniga:
loyiha ``.py`` fayllaridagi importlar skanerlanadi, har biriga mos paketning
O'RNATILGAN versiyasi topilib, ``requirements.txt`` ga ``paket==versiya`` yoziladi.

- Faqat ``.py`` fayllar o'qiladi (``.env``, bazalar, kalitlar o'qilmaydi).
- ``tests/``, virtual muhitlar, keshlar va ma'lumot papkalari o'tkazib yuboriladi.
- Hech qachon qator o'chirilmaydi; faqat mavjud paketlar ``==`` ga o'tkaziladi
  va yetishmayotganlari oxiriga qo'shiladi. Qator oxiri (CRLF/LF) saqlanadi.
- ``importlib.import_module("...")`` kabi satr orqali importlar skanerda ko'rinmaydi:
  ularni ``--add`` bilan bering.
"""

from __future__ import annotations

import argparse
import ast
import importlib.metadata as md
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Collection, Iterable, Mapping, Optional, Sequence

#: Skanerlanmaydigan papka nomlari (nuqta bilan boshlanganlar va ``pyvenv.cfg``
#: bor papkalar ham o'tkazib yuboriladi).
EXCLUDED_DIRS = frozenset(
    {
        "tests",
        "logs",
        "data",
        "vector_db",
        "bilim_bazasi",
        "node_modules",
        "build",
        "dist",
        "__pycache__",
        "site-packages",
    }
)

_LINE_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?P<extras>\[[^\]]*\])?"
    r"(?P<spec>(?:\s*(?:===|==|~=|!=|<=|>=|<|>)\s*[^\s,;#]+(?:\s*,)?)*)"
    r"(?P<tail>.*)$"
)


@dataclass(frozen=True)
class ScanResult:
    """Loyiha skanerining natijasi."""

    modules: frozenset[str]  # absolyut importlar (nuqtali nomlar)
    local: frozenset[str]  # loyihaning o'z yuqori darajadagi nomlari
    broken: tuple[str, ...]  # o'qib/parse qilib bo'lmagan fayllar


@dataclass(frozen=True)
class Resolution:
    """Import nomlarini o'rnatilgan paketlarga moslash natijasi."""

    pins: dict[str, str]  # paket nomi -> o'rnatilgan versiya
    missing: list[str]  # o'rnatilmagan/topilmagan import nomlari
    ambiguous: dict[str, list[str]]  # modul -> nomzod paketlar


@dataclass(frozen=True)
class Change:
    """Bitta qator o'zgarishi. ``old=None``: avval versiya ko'rsatilmagan/yo'q edi."""

    name: str
    old: Optional[str]
    new: str


@dataclass(frozen=True)
class MergeResult:
    """requirements matnini yangilash natijasi."""

    text: str
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class Environment:
    """Skanerga kerak bo'lgan Python muhiti ma'lumotlari (testda almashtiriladi)."""

    stdlib: Collection[str]
    dist_map: Mapping[str, Sequence[str]]
    version_of: Callable[[str], str]


def normalize_name(name: str) -> str:
    """PEP 503 bo'yicha: ``Python_Dotenv`` -> ``python-dotenv``."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _skip_dir(path: Path, name: str) -> bool:
    """Papkani skanerdan chiqarish kerakmi (maxfiy, kesh, ma'lumot, virtual muhit)."""
    return (
        name.startswith(".") or name in EXCLUDED_DIRS or (path / "pyvenv.cfg").exists()
    )


def _imports_of(tree: ast.AST) -> set[str]:
    """AST dagi absolyut import nomlari (nisbiy importlar tashlanadi)."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module)
            # ``from google import genai``: ``genai`` modul bo'lishi mumkin
            found.update(
                f"{node.module}.{alias.name}"
                for alias in node.names
                if alias.name != "*"
            )
    return found


def scan_project(root: Path) -> ScanResult:
    """``root`` ichidagi barcha ``.py`` fayllardagi importlarni yig'adi."""
    modules: set[str] = set()
    local: set[str] = set()
    broken: list[str] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() and not _skip_dir(entry, entry.name):
            local.add(entry.name)
        elif entry.is_file() and entry.suffix == ".py":
            local.add(entry.stem)
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if not _skip_dir(base / d, d))
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            path = base / filename
            try:
                tree = ast.parse(path.read_bytes())
            except (OSError, SyntaxError, ValueError):
                broken.append(path.relative_to(root).as_posix())
                continue
            modules |= _imports_of(tree)
    return ScanResult(frozenset(modules), frozenset(local), tuple(broken))


def third_party_modules(scan: ScanResult, stdlib: Collection[str]) -> list[str]:
    """Standart kutubxona va loyihaning o'z modullarini chiqarib tashlaydi."""
    return [
        module
        for module in sorted(scan.modules)
        if module.split(".")[0] not in stdlib and module.split(".")[0] not in scan.local
    ]


def _choose_distribution(module: str, candidates: Sequence[str]) -> Optional[str]:
    """Nomzoddan birini tanlaydi: ``google.generativeai`` -> ``google-generativeai``."""
    if len(candidates) == 1:
        return candidates[0]
    parts = module.split(".")
    for depth in range(2, len(parts) + 1):
        wanted = normalize_name("-".join(parts[:depth]))
        matches = [c for c in candidates if normalize_name(c) == wanted]
        if len(matches) == 1:
            return matches[0]
    return None


def resolve_pins(
    modules: Iterable[str],
    dist_map: Mapping[str, Sequence[str]],
    version_of: Callable[[str], str],
) -> Resolution:
    """Import nomlarini o'rnatilgan paket versiyalariga aylantiradi."""
    pins: dict[str, str] = {}
    seen: set[str] = set()
    missing: list[str] = []
    ambiguous: dict[str, list[str]] = {}
    resolved: list[str] = []
    for module in modules:
        top = module.split(".")[0]
        unique: dict[str, str] = {}
        for name in dist_map.get(top, ()):
            unique.setdefault(normalize_name(name), name)
        candidates = [unique[key] for key in sorted(unique)]
        if not candidates:
            if top not in missing:
                missing.append(top)
            continue
        chosen = _choose_distribution(module, candidates)
        if chosen is None:
            ambiguous[module] = candidates
            continue
        resolved.append(module)
        if normalize_name(chosen) in seen:
            continue
        try:
            pins[chosen] = version_of(chosen)
        except md.PackageNotFoundError:
            if top not in missing:
                missing.append(top)
            continue
        seen.add(normalize_name(chosen))
    # ``google`` noaniq, lekin ``google.genai`` aniq bo'lsa, birinchisi xato emas
    ambiguous = {
        module: found
        for module, found in ambiguous.items()
        if not any(done.startswith(f"{module}.") for done in resolved)
    }
    return Resolution(pins, missing, ambiguous)


def _split_eol(line: str) -> tuple[str, str]:
    """Qatorni (matn, qator oxiri) ga ajratadi."""
    for eol in ("\r\n", "\n", "\r"):
        if line.endswith(eol):
            return line[: -len(eol)], eol
    return line, ""


def merge_requirements(text: str, pins: Mapping[str, str]) -> MergeResult:
    """Mavjud paketlarni ``pins`` ga o'tkazadi, yetishmaganini oxiriga qo'shadi."""
    wanted = {normalize_name(name): (name, ver) for name, ver in pins.items()}
    eol = "\r\n" if "\r\n" in text else "\n"
    seen: set[str] = set()
    changes: list[Change] = []
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        body, line_eol = _split_eol(line)
        match = _LINE_RE.match(body)
        tail = match.group("tail") if match else ""
        key = normalize_name(match.group("name")) if match else ""
        if (
            match is None
            or key not in wanted
            or (tail and not tail[0].isspace() and tail[0] not in ";#")
            or tail.lstrip().startswith("@")
        ):
            out.append(line)
            continue
        seen.add(key)
        new_spec = f"=={wanted[key][1]}"
        old_spec = match.group("spec").strip()
        if old_spec.replace(" ", "") == new_spec:
            out.append(line)
            continue
        changes.append(Change(match.group("name"), old_spec or None, new_spec))
        head = f"{match.group('name')}{match.group('extras') or ''}"
        out.append(f"{head}{new_spec}{tail}{line_eol}")
    additions = sorted(
        (item for key, item in wanted.items() if key not in seen),
        key=lambda item: normalize_name(item[0]),
    )
    if additions and out and not out[-1].endswith(("\n", "\r")):
        out[-1] += eol
    for name, version in additions:
        out.append(f"{name}=={version}{eol}")
        changes.append(Change(name, None, f"=={version}"))
    return MergeResult("".join(out), tuple(changes))


def real_environment() -> Environment:
    """Joriy muhit: standart kutubxona nomlari, import->paket xaritasi, versiyalar."""
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None or not hasattr(md, "packages_distributions"):
        raise RuntimeError("Bu skript Python 3.10 yoki yangiroq versiyani talab qiladi")
    return Environment(
        stdlib=frozenset(stdlib),
        dist_map=md.packages_distributions(),
        version_of=md.version,
    )


def _read_text(path: Path) -> str:
    """UTF-8 matn, CRLF/LF saqlangan (``Path.read_text(newline=)`` faqat 3.13+)."""
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def _write_atomic(path: Path, text: str) -> None:
    """Faylni vaqtinchalik nusxa orqali almashtiradi (yarim yozilgan fayl qolmaydi)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="update_requirements.py",
        description="requirements.txt ni o'rnatilgan versiyalar bilan to'ldiradi.",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="faylni yangilaydi (eski nusxa: <fayl>.bak); usiz faqat reja ko'rsatiladi",
    )
    parser.add_argument(
        "--file",
        default="requirements.txt",
        help="fayl nomi (standart: requirements.txt)",
    )
    parser.add_argument(
        "--exclude",
        nargs="+",
        action="extend",
        default=[],
        metavar="PAKET",
        help="bu paketlarga tegilmasin: yozilmaydi va mavjud qatori o'zgarmaydi",
    )
    parser.add_argument(
        "--add",
        nargs="+",
        action="extend",
        default=[],
        metavar="PAKET",
        help="importdan topilmaydigan paketlarni qo'shish (pip nomi bilan)",
    )
    return parser


def _report(
    out: Callable[[str], None],
    scan: ScanResult,
    res: Resolution,
    unknown_extra: list[str],
) -> None:
    for rel in scan.broken:
        out(f"Ogohlantirish: o'qib bo'lmadi, o'tkazib yuborildi: {rel}")
    for name in res.missing:
        out(f"O'rnatilmagan (yozilmadi): {name}")
    for module, candidates in res.ambiguous.items():
        out(f"Noaniq: {module} -> {', '.join(candidates)} (qo'lda --add bilan bering)")
    for name in unknown_extra:
        out(f"O'rnatilmagan (yozilmadi): {name}")


def main(
    argv: Sequence[str],
    root: Optional[Path] = None,
    out: Callable[[str], None] = print,
    environment: Optional[Environment] = None,
) -> int:
    """CLI kirish nuqtasi. Chiqish kodi: 0 = muvaffaqiyat, 2 = muhit mos emas."""
    args = _build_parser().parse_args(list(argv))
    root = root or Path(__file__).resolve().parent.parent
    try:
        env = environment or real_environment()
    except RuntimeError as exc:
        out(str(exc))
        return 2
    scan = scan_project(root)
    res = resolve_pins(
        third_party_modules(scan, env.stdlib), env.dist_map, env.version_of
    )
    pins = dict(res.pins)
    pinned = {normalize_name(name) for name in pins}
    unknown_extra: list[str] = []
    for name in args.add:
        if normalize_name(name) in pinned:
            continue
        try:
            pins[name] = env.version_of(name)
            pinned.add(normalize_name(name))
        except md.PackageNotFoundError:
            unknown_extra.append(name)
    excluded = {normalize_name(name) for name in args.exclude}
    for name in sorted(pins, key=normalize_name):
        if normalize_name(name) in excluded:
            out(f"O'tkazib yuborildi (--exclude): {name}")
    pins = {n: v for n, v in pins.items() if normalize_name(n) not in excluded}
    _report(out, scan, res, unknown_extra)
    path = root / args.file
    original = _read_text(path) if path.exists() else ""
    merged = merge_requirements(original, pins)
    if not merged.changes:
        out(f"{args.file}: o'zgarish yo'q.")
        return 0
    for change in merged.changes:
        if change.old is None:
            out(f"  + {change.name}{change.new}")
        else:
            out(f"  ~ {change.name}: {change.old} -> {change.new}")
    if not args.write:
        out("Yozilmadi (reja). Yozish: python scripts/update_requirements.py --write")
        return 0
    if path.exists():
        _write_atomic(path.with_name(path.name + ".bak"), original)
    _write_atomic(path, merged.text)
    out(f"{args.file} yangilandi ({len(merged.changes)} ta o'zgarish).")
    return 0
