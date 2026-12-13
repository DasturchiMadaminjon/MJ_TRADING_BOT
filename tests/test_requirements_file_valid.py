"""requirements.txt har qatori pip tushunadigan talab bo'lishi kerak.

Yolg'iz marker qatori (masalan `sys_platform ==win32`) pip uchun paket nomi bo'lib
ko'rinadi va `pip install -r requirements.txt` ni to'liq to'xtatadi.
"""

import codecs
import re
from pathlib import Path
from typing import List, Tuple

import pytest
from packaging.requirements import InvalidRequirement, Requirement

REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"

#: PEP 508 muhit o'zgaruvchilari: ular hech qachon paket nomi emas.
MARKER_VARIABLES = frozenset(
    {
        "os_name",
        "sys_platform",
        "platform_machine",
        "platform_python_implementation",
        "platform_release",
        "platform_system",
        "platform_version",
        "python_version",
        "python_full_version",
        "implementation_name",
        "implementation_version",
        "extra",
    }
)

_BOMS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")

pytestmark = pytest.mark.skipif(
    not REQUIREMENTS.exists(), reason="requirements.txt loyiha ildizida yo'q"
)


def requirement_lines() -> List[Tuple[int, str]]:
    """(qator raqami, izohsiz matn); bo'sh, izoh va `-r`/`--index-url` qatorlarsiz."""
    raw = REQUIREMENTS.read_bytes()
    encoding = next((enc for bom, enc in _BOMS if raw.startswith(bom)), "utf-8")
    found: List[Tuple[int, str]] = []
    for number, line in enumerate(raw.decode(encoding).splitlines(), start=1):
        text = re.sub(r"\s+#.*$", "", line).strip()
        if text and not text.startswith(("#", "-")):
            found.append((number, text))
    return found


def test_every_line_is_a_valid_requirement() -> None:
    bad: List[str] = []
    for number, text in requirement_lines():
        try:
            Requirement(text)
        except InvalidRequirement:
            bad.append(f"{number}: {text}")
    assert not bad, "pip tushunmaydigan qatorlar: " + "; ".join(bad)


def test_no_line_is_a_lone_environment_marker() -> None:
    lone: List[str] = []
    for number, text in requirement_lines():
        match = _NAME.match(text)
        if match and match.group(0).lower().replace("-", "_") in MARKER_VARIABLES:
            lone.append(f"{number}: {text}")
    assert not lone, (
        "marker paket nomi sifatida yozilgan (u `paket ; marker` ning o'ng qismi "
        "bo'lishi kerak): " + "; ".join(lone)
    )
