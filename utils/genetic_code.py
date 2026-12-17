"""GENETIK_KOD.md ning avtomatik bloklarini koddan chiqaradi (sof funksiyalar, tarmoqsiz).

Maqsad: hujjatdagi ro'yxatlar (modullar, jadvallar, tugmalar, sozlamalar, testlar) qo'lda
yozilmasin va koddan ortda qolmasin. `GENETIK_KOD.md` da shunday bloklar bor:

    <!-- AUTO:modules -->
    ...
    <!-- /AUTO:modules -->

`render_all(root)` har blokning matnini beradi, `apply_blocks` ularni hujjatga yozadi,
`stale_blocks` esa hujjat koddan eskirganini aniqlaydi (tests/test_genetic_code.py).
Algoritmlar, oqimlar va formulalar hujjatning qo'lda yozilgan bo'limlarida.

Chiqish deterministik: vaqt, tasodif va mashinaga xos yo'l yo'q. Imzolar manba matnidan
olinadi (`ast.get_source_segment`), shuning uchun Python versiyasiga bog'liq emas.
"""

import ast
import os
import re
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

SUMMARY_LIMIT = 110

# Indekslanmaydigan fayllar: ko'chirilgan nusxa (root bot.py ning dublikati) va bir martalik diagnostika.
IGNORED_FILES = frozenset({"utils/bot.py", "yf_diag.py"})
SCAN_DIRS = ("core", "utils", "scripts")
SKIP_DIR_NAMES = frozenset({"__pycache__", ".git", ".venv", "venv", "node_modules"})

# Kodda `cfg[section]` sifatida o'qiladigan settings.yaml bo'limlari.
CFG_SECTIONS = (
    "smc", "tp", "trend", "risk", "session", "mtf", "scan", "news", "filters",
    "psychology", "web",
)

BLOCK_NAMES = (
    "modules", "tables", "callbacks", "buttons", "db_settings", "cfg_keys", "env_vars", "tests",
)


@dataclass
class ModuleInfo:
    """Bitta .py faylning qisqacha tavsifi."""

    path: str
    summary: str
    items: List[str] = field(default_factory=list)


# --------------------------------------------------------------------------- fayllar


def _is_hidden_dir(name: str) -> bool:
    return name in SKIP_DIR_NAMES or name.startswith(".")


def list_python_files(root) -> List[str]:
    """Indekslanadigan .py fayllar (nisbiy, `/` bilan, tartiblangan).

    Root dagi `*.py` (test_*.py dan tashqari) va `core/`, `utils/`, `scripts/` ichidagilari.
    """
    base = Path(root)
    found: Set[str] = set()
    for entry in base.iterdir():
        if entry.is_file() and entry.suffix == ".py" and not entry.name.startswith("test_"):
            found.add(entry.name)
    for sub in SCAN_DIRS:
        top = base / sub
        if not top.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = sorted(d for d in dirnames if not _is_hidden_dir(d))
            for name in filenames:
                if name.endswith(".py"):
                    rel = Path(dirpath, name).relative_to(base).as_posix()
                    found.add(rel)
    return sorted(rel for rel in found if rel not in IGNORED_FILES)


def _read(base: Path, rel: str) -> str:
    return (base / rel).read_text(encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- modul tavsifi


def _first_line(doc: Optional[str]) -> str:
    if not doc:
        return ""
    for line in doc.strip().splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def _trim(text: str) -> str:
    text = " ".join(text.split())
    if len(text) > SUMMARY_LIMIT:
        return text[:SUMMARY_LIMIT].rstrip() + "…"
    return text


def _seg(source: str, node: Optional[ast.AST]) -> str:
    if node is None:
        return ""
    return ast.get_source_segment(source, node) or ""


def _signature(source: str, node) -> str:
    """`(a: int, b=1, *rest, key=None, **kw) -> bool`, manba matnidan (versiyaga bog'liq emas)."""
    args = node.args
    parts: List[str] = []

    def one(arg: ast.arg, default: Optional[ast.AST]) -> str:
        text = arg.arg
        if arg.annotation is not None:
            text += f": {_seg(source, arg.annotation)}"
            if default is not None:
                text += f" = {_seg(source, default)}"
        elif default is not None:
            text += f"={_seg(source, default)}"
        return text

    positional = list(args.posonlyargs) + list(args.args)
    defaults: List[Optional[ast.AST]] = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    for index, (arg, default) in enumerate(zip(positional, defaults)):
        parts.append(one(arg, default))
        if args.posonlyargs and index == len(args.posonlyargs) - 1:
            parts.append("/")
    if args.vararg is not None:
        star = "*" + args.vararg.arg
        if args.vararg.annotation is not None:
            star += f": {_seg(source, args.vararg.annotation)}"
        parts.append(star)
    elif args.kwonlyargs:
        parts.append("*")
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        parts.append(one(arg, default))
    if args.kwarg is not None:
        kw = "**" + args.kwarg.arg
        if args.kwarg.annotation is not None:
            kw += f": {_seg(source, args.kwarg.annotation)}"
        parts.append(kw)
    text = "(" + ", ".join(parts) + ")"
    if node.returns is not None:
        text += f" -> {_seg(source, node.returns)}"
    return text


_MARKED_DECORATORS = ("staticmethod", "classmethod", "property")


def _decorator_prefix(node) -> str:
    names = [d.id for d in node.decorator_list if isinstance(d, ast.Name) and d.id in _MARKED_DECORATORS]
    return "".join(f"@{n} " for n in names)


def _function_line(source: str, node, indent: str = "") -> str:
    keyword = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    line = f"{indent}{_decorator_prefix(node)}{keyword} {node.name}{_signature(source, node)}"
    summary = _trim(_first_line(ast.get_docstring(node)))
    return f"{line}  # {summary}" if summary else line


def _class_header(source: str, node: ast.ClassDef) -> str:
    bases = [_seg(source, b) for b in node.bases] + [
        f"{k.arg}={_seg(source, k.value)}" for k in node.keywords if k.arg
    ]
    line = f"class {node.name}" + (f"({', '.join(bases)})" if bases else "")
    summary = _trim(_first_line(ast.get_docstring(node)))
    return f"{line}  # {summary}" if summary else line


def _is_public(name: str) -> bool:
    return not name.startswith("_")


# Orkestrator fayllarida klass metodlarining hammasi (shu jumladan `_` bilan boshlanganlari) ro'yxatga olinadi:
# ularning ichki metodlari tizimning asosiy skeletini tashkil qiladi (halqalar, darvozalar, tugma ishlovchilari).
PRIVATE_METHOD_FILES = frozenset({"bot.py", "core/manager.py", "utils/telegram.py", "utils/mt5_client.py"})


def describe_module(path: str, source: str, include_private_methods: bool = False) -> ModuleInfo:
    """Modul sarlavhasi (docstring 1-qatori) va ochiq funksiya/klass/metodlari.

    `include_private_methods=True` bo'lsa klass metodlarining hammasi (dunder lardan tashqari,
    `__init__` bundan mustasno) chiqadi; modul darajasidagi `_` funksiyalar baribir tashlanadi.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        return ModuleInfo(path=path, summary=f"(o'qib bo'lmadi: {type(exc).__name__})", items=[])
    items: List[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_public(node.name):
            items.append(_function_line(source, node))
        elif isinstance(node, ast.ClassDef) and _is_public(node.name):
            items.append(_class_header(source, node))
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    _is_public(member.name)
                    or member.name == "__init__"
                    or (include_private_methods and not member.name.startswith("__"))
                ):
                    items.append(_function_line(source, member, indent="    "))
    return ModuleInfo(path=path, summary=_trim(_first_line(ast.get_docstring(tree))), items=items)


# --------------------------------------------------------------------------- baza


_CREATE_RE = re.compile(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+(\w+)\s*\(", re.IGNORECASE)
_ALTER_RE = re.compile(r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+([A-Za-z_]\w*[^\"'\n]*)", re.IGNORECASE)


def extract_tables(source: str) -> List[Tuple[str, str]]:
    """`CREATE TABLE IF NOT EXISTS` bloklari: [(jadval, ustunlar matni)] (uchrash tartibida)."""
    out: List[Tuple[str, str]] = []
    for match in _CREATE_RE.finditer(source):
        depth, pos = 1, match.end()
        while pos < len(source) and depth:
            char = source[pos]
            depth += (char == "(") - (char == ")")
            pos += 1
        if depth:
            continue
        body = source[match.end():pos - 1]
        out.append((match.group(1), " ".join(body.split())))
    return out


def extract_added_columns(source: str) -> List[Tuple[str, str]]:
    """Literal `ALTER TABLE x ADD COLUMN ...` migratsiyalari: [(jadval, ustun tavsifi)]."""
    return [(m.group(1), m.group(2).strip()) for m in _ALTER_RE.finditer(source)]


# --------------------------------------------------------------------------- telegram


_CB_DATA_RE = re.compile(r"""callback_data['"]\s*:\s*f?["']([A-Za-z0-9_]+)(:?)""")
_STARTSWITH_RE = re.compile(
    r"""(?:\bd|\bdata|cb\.get\(['"]data['"],\s*['"]['"]\))\.startswith\(\s*(\(?[^)]*\)?)\)"""
)
_EQ_RE = re.compile(r"""\bd\s*==\s*["']([A-Za-z0-9_]+)["']""")
_IN_RE = re.compile(r"""\bd\s+in\s+[\(\[\{]([^)\]\}]*)[\)\]\}]""")
_LITERAL_RE = re.compile(r"""["']([A-Za-z0-9_]+:?)["']""")
_BUTTON_RE = re.compile(r"""['"]text['"]\s*:\s*(["'])((?:(?!\1).)+)\1""")


def extract_callbacks(source: str) -> List[str]:
    """Inline tugma `callback_data` prefikslari va ularni qabul qiluvchi tekshiruvlar (tartiblangan)."""
    found: Set[str] = set()
    for match in _CB_DATA_RE.finditer(source):
        found.add(match.group(1) + match.group(2))
    for match in _STARTSWITH_RE.finditer(source):
        found.update(_LITERAL_RE.findall(match.group(1)))
    found.update(_EQ_RE.findall(source))
    for match in _IN_RE.finditer(source):
        found.update(_LITERAL_RE.findall(match.group(1)))
    return sorted(found)


def _decode_escapes(text: str) -> str:
    if "\\" not in text:
        return text
    try:
        return ast.literal_eval(f'"{text}"')
    except (ValueError, SyntaxError):
        return text


BUTTON_MAX_LEN = 48
BUTTON_FILES = ("utils/telegram.py", "core/manager.py")


def extract_menu_buttons(source: str) -> List[str]:
    """Doimiy (f-string bo'lmagan) tugma yozuvlari (tartiblangan, takrorsiz).

    Faqat qisqa matnlar: uzun `text` qiymatlari tugma emas, xabar matni.
    """
    labels = {_decode_escapes(m.group(2)) for m in _BUTTON_RE.finditer(source)}
    return sorted(
        label for label in labels
        if len(label) <= BUTTON_MAX_LEN
        and any(ch.isalpha() for ch in label)
        and not label.rstrip().endswith((".", "!"))  # gap bilan tugagani xabar matni
    )


# --------------------------------------------------------------------------- sozlamalar


_DB_SETTING_RE = re.compile(r"""get_setting\(\s*(["'])(\w+)\1\s*(?:,\s*([^,)]+?))?\s*\)""")
_ENV_RE = re.compile(r"""os\.(?:getenv|environ\.get)\(\s*["']([A-Z][A-Z0-9_]*)["']""")


def _default_repr(raw: Optional[str]) -> str:
    if raw is None:
        return "None"
    raw = raw.strip()
    try:
        return repr(ast.literal_eval(raw))
    except (ValueError, SyntaxError):
        return "dinamik"


def extract_db_settings(source: str) -> List[Tuple[str, str]]:
    """Bazadagi sozlamani o'qish chaqiruvlari: [(kalit, sukut)] (tartiblangan, takrorsiz).

    Sukut literal bo'lmasa (hisoblanadigan) "dinamik" deb yoziladi.
    """
    return sorted({(m.group(2), _default_repr(m.group(3))) for m in _DB_SETTING_RE.finditer(source)})


def extract_env_vars(source: str) -> List[str]:
    """Muhit o'zgaruvchilari nomlari (getenv va environ.get chaqiruvlaridagi literal nomlar)."""
    return sorted(set(_ENV_RE.findall(source)))


# `news` va `session` oddiy o'zgaruvchi nomi sifatida boshqa ma'noda ham uchraydi (yangilik hodisasi,
# Flask sessiyasi), shuning uchun ularni faqat `news_cfg` / `session_cfg` shaklida taniymiz.
_PLAIN_SECTIONS = tuple(s for s in CFG_SECTIONS if s not in ("news", "session"))


def _cfg_patterns() -> List["re.Pattern[str]"]:
    sec = "|".join(CFG_SECTIONS)
    plain = "|".join(_PLAIN_SECTIONS)
    return [
        re.compile(rf"""\b(?:self\.)?(?:({plain})|({sec})_cfg)\.get\(\s*["'](\w+)["']"""),
        re.compile(rf"""get\(\s*["']({sec})["']\s*,\s*\{{\}}\s*\)\.get\(\s*["'](\w+)["']"""),
        re.compile(rf"""get\(\s*["']({sec})["']\s*\)\s*or\s*\{{\}}\s*\)\.get\(\s*["'](\w+)["']"""),
    ]


_CFG_PATTERNS = _cfg_patterns()


def extract_cfg_keys(source: str) -> Dict[str, Set[str]]:
    """settings.yaml bo'limlari bo'yicha kodda o'qiladigan kalitlar (regex; to'liq bo'lmasligi mumkin)."""
    out: Dict[str, Set[str]] = {}
    for index, pattern in enumerate(_CFG_PATTERNS):
        for groups in pattern.findall(source):
            if index == 0:
                section, key = (groups[0] or groups[1]), groups[2]
            else:
                section, key = groups
            out.setdefault(section, set()).add(key)
    return out


# --------------------------------------------------------------------------- bloklar (render)


def _count_tests(source: str) -> int:
    return len(re.findall(r"^\s*(?:async\s+)?def\s+test_\w+", source, re.MULTILINE))


def _render_modules(base: Path, files: List[str]) -> str:
    groups: Dict[str, List[str]] = {"": []}
    for rel in files:
        head = rel.split("/", 1)[0] if "/" in rel else ""
        groups.setdefault(head, []).append(rel)
    lines: List[str] = []
    for head in ("",) + SCAN_DIRS:
        members = groups.get(head) or []
        if not members:
            continue
        lines.append(f"**{head + '/' if head else 'Root (loyiha ildizi)'}**")
        lines.append("")
        lines.append("```text")
        for rel in members:
            info = describe_module(rel, _read(base, rel), include_private_methods=rel in PRIVATE_METHOD_FILES)
            lines.append(f"{rel} — {info.summary}" if info.summary else rel)
            lines.extend(f"    {item}" for item in info.items)
        lines.append("```")
        lines.append("")
    return "\n".join(lines).rstrip("\n")


def _render_tables(base: Path, files: List[str]) -> str:
    lines: List[str] = []
    for rel in files:
        source = _read(base, rel)
        tables = extract_tables(source)
        added = extract_added_columns(source)
        if not tables and not added:
            continue
        lines.append(f"`{rel}`")
        lines.append("")
        lines.append("```sql")
        for name, columns in tables:
            lines.append(f"{name}({columns})")
        for name, column in added:
            lines.append(f"-- migratsiya: {name} + {column}")
        lines.append("```")
        lines.append("")
    return "\n".join(lines).rstrip("\n") or "(jadval topilmadi)"


def _bullets(items: Iterable[str]) -> str:
    return ", ".join(f"`{item}`" for item in items) or "(yo'q)"


def render_all(root) -> Dict[str, str]:
    """Hamma AUTO blok matnlari: {blok_nomi: matn}."""
    base = Path(root)
    files = list_python_files(base)
    sources = {rel: _read(base, rel) for rel in files}

    callbacks: Set[str] = set()
    buttons: Set[str] = set()
    env_vars: Set[str] = set()
    db_settings: Set[Tuple[str, str]] = set()
    cfg_keys: Dict[str, Set[str]] = {}
    for rel, source in sources.items():
        callbacks.update(extract_callbacks(source))
        if rel in BUTTON_FILES:
            buttons.update(extract_menu_buttons(source))
        env_vars.update(extract_env_vars(source))
        db_settings.update(extract_db_settings(source))
        for section, keys in extract_cfg_keys(source).items():
            cfg_keys.setdefault(section, set()).update(keys)

    settings_lines = [f"- `{key}` (sukut {default})" for key, default in sorted(db_settings)]
    cfg_lines = [f"- `{section}`: {_bullets(sorted(keys))}" for section, keys in sorted(cfg_keys.items())]

    tests_dir = base / "tests"
    test_lines: List[str] = []
    if tests_dir.is_dir():
        for path in sorted(tests_dir.glob("test_*.py")):
            count = _count_tests(path.read_text(encoding="utf-8", errors="replace"))
            test_lines.append(f"{path.name} ({count})")

    return {
        "modules": _render_modules(base, files),
        "tables": _render_tables(base, files),
        "callbacks": _bullets(sorted(callbacks)),
        "buttons": _bullets(sorted(buttons)),
        "db_settings": "\n".join(settings_lines) or "(yo'q)",
        "cfg_keys": "\n".join(cfg_lines) or "(yo'q)",
        "env_vars": _bullets(sorted(env_vars)),
        "tests": "```text\n" + "\n".join(test_lines) + "\n```" if test_lines else "(testlar yo'q)",
    }


# --------------------------------------------------------------------------- hujjat bilan ishlash


def _markers(name: str) -> Tuple[str, str]:
    return f"<!-- AUTO:{name} -->\n", f"<!-- /AUTO:{name} -->"


def _normalize(text: str) -> str:
    return text.rstrip("\n") + "\n"


def apply_blocks(doc: str, blocks: Dict[str, str]) -> str:
    """AUTO belgilari orasidagi matnni almashtiradi. Belgisi yo'q blok uchun KeyError."""
    for name, content in blocks.items():
        start_tag, end_tag = _markers(name)
        start = doc.find(start_tag)
        end = doc.find(end_tag, start + len(start_tag)) if start >= 0 else -1
        if start < 0 or end < 0:
            raise KeyError(name)
        doc = doc[: start + len(start_tag)] + _normalize(content) + doc[end:]
    return doc


def stale_blocks(doc: str, blocks: Dict[str, str]) -> List[str]:
    """Hujjatdagi matni koddan chiqarilganidan farq qiladigan (yoki belgisi yo'q) bloklar nomlari."""
    stale: List[str] = []
    for name, content in blocks.items():
        start_tag, end_tag = _markers(name)
        start = doc.find(start_tag)
        end = doc.find(end_tag, start + len(start_tag)) if start >= 0 else -1
        if start < 0 or end < 0:
            stale.append(name)
            continue
        current = doc[start + len(start_tag): end]
        if _normalize(current) != _normalize(content):
            stale.append(name)
    return stale
