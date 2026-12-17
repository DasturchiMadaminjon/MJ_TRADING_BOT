"""Skanerlangan (rasm) PDF lar uchun OCR zaxirasi.

PDF da matn qatlami bo'lmasa, RAG hech narsa o'qiy olmaydi. Bu modul bunday sahifalarni
`pdftoppm` (poppler) va `tesseract` orqali o'qiydi, natijani PDF yonidagi
`<nom>_OCR.txt` ("sidecar") faylga keshlaydi: keyingi qurishda OCR qayta ishlamaydi.
Kesh PDF ning SHA-1 i bilan bog'langan: PDF o'zgarsa, kesh eskirgan hisoblanadi.

Tashqi dasturlar bo'lmasa modul xato bermaydi: bo'sh matn qaytaradi va ogohlantiradi.
"""

import glob
import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_LANGS = "eng"  # o'zbek (lotin) uchun "eng" aniqroq: turk modelida q harfi yo'q
DEFAULT_DPI = 200
DEFAULT_MAX_PAGES = 800
MIN_PAGE_CHARS = 20  # sahifa matni shundan kam bo'lsa u "rasm" hisoblanadi
MIN_OCR_PAGE_CHARS = 40  # tozalangandan keyin shundan kam bo'lsa sahifa tashlanadi
SCANNED_SHARE = 0.3  # sahifalarning shu ulushi rasm bo'lsa, hujjat skanerlangan
SIDECAR_SUFFIX = "_OCR.txt"
_HEADER_RE = re.compile(r"^#OCR-SIDECAR sha1=([0-9a-f]{40})(?:\s|$)")
_LANGS_RE = re.compile(r"^[A-Za-z0-9_]+(\+[A-Za-z0-9_]+)*$")
_INSTALL_HINT = (
    "OCR uchun tesseract va pdftoppm kerak: Linux: `apt install tesseract-ocr "
    "tesseract-ocr-eng poppler-utils`; Windows: Tesseract va "
    "Poppler ni o'rnatib, PATH ga qo'shing."
)


def validate_langs(langs: str) -> str:
    """tesseract til kodlari ('eng+tur'). Buyruqqa tushadi: qat'iy tekshiriladi."""
    if not isinstance(langs, str) or not _LANGS_RE.match(langs):
        raise ValueError(f"Noto'g'ri OCR til kodi: {langs!r}")
    return langs


def file_sha1(path: str) -> str:
    digest = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean_ocr_text(raw: Optional[str]) -> str:
    """OCR shovqinini (chizma belgilari, o'q raqamlari) olib tashlaydi."""
    if not raw:
        return ""
    kept = []
    for line in raw.splitlines():
        line = " ".join(line.split())
        non_space = len(line.replace(" ", ""))
        letters = sum(ch.isalpha() for ch in line)
        if letters >= 3 and letters / non_space >= 0.6:
            kept.append(line)
    return "\n".join(kept)


def needs_ocr(page_texts: List[str]) -> bool:
    """Sahifalarning kamida 30% i matnsiz bo'lsa, hujjat skanerlangan hisoblanadi."""
    if not page_texts:
        return False
    blank = sum(1 for t in page_texts if len((t or "").strip()) < MIN_PAGE_CHARS)
    return blank / len(page_texts) >= SCANNED_SHARE


# ── sidecar (kesh) ────────────────────────────────────────────────────────────
def sidecar_path(pdf_path: str) -> str:
    return os.path.splitext(pdf_path)[0] + SIDECAR_SUFFIX


def is_sidecar_of_existing_pdf(path: str) -> bool:
    """`x_OCR.txt` va yonida `x.pdf` bor bo'lsa True: PDF keshi."""
    if not path.lower().endswith(SIDECAR_SUFFIX.lower()):
        return False
    stem = path[: -len(SIDECAR_SUFFIX)]
    return any(os.path.isfile(stem + ext) for ext in (".pdf", ".PDF"))


def write_sidecar(pdf_path: str, text: str, langs: str, dpi: int) -> None:
    target = sidecar_path(pdf_path)
    tmp = target + ".tmp"
    header = f"#OCR-SIDECAR sha1={file_sha1(pdf_path)} langs={langs} dpi={dpi}"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(header + "\n" + text)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def read_sidecar(pdf_path: str) -> Optional[str]:
    """Kesh matni; fayl yo'q, sarlavha buzuq yoki PDF o'zgargan bo'lsa None."""
    target = sidecar_path(pdf_path)
    try:
        with open(target, "r", encoding="utf-8") as f:
            content = f.read()
        header, sep, body = content.partition("\n")
        match = _HEADER_RE.match(header)
        if not sep or not match or match.group(1) != file_sha1(pdf_path):
            return None
        return body
    except OSError:
        return None


# ── OCR ───────────────────────────────────────────────────────────────────────
def ocr_available() -> bool:
    return bool(shutil.which("tesseract") and shutil.which("pdftoppm"))


def ocr_page(
    pdf_path: str, page_no: int, langs: str, dpi: int, timeout: int = 90
) -> str:
    """Bitta sahifani rasmga aylantirib o'qiydi (argument ro'yxati, shell yo'q)."""
    langs = validate_langs(langs)
    with tempfile.TemporaryDirectory() as tmp:
        prefix = os.path.join(tmp, "page")
        subprocess.run(
            [
                "pdftoppm",
                "-r",
                str(int(dpi)),
                "-gray",
                "-f",
                str(int(page_no)),
                "-l",
                str(int(page_no)),
                "-png",
                os.path.abspath(pdf_path),
                prefix,
            ],
            check=True,
            capture_output=True,
            timeout=timeout,
        )
        images = sorted(glob.glob(prefix + "*.png"))
        if not images:
            return ""
        result = subprocess.run(
            ["tesseract", images[0], "stdout", "-l", langs, "--psm", "6"],
            check=True,
            capture_output=True,
            timeout=timeout,
        )
        return result.stdout.decode("utf-8", "ignore")


def extract_with_ocr(
    pdf_path: str,
    page_texts: List[str],
    langs: Optional[str] = None,
    dpi: Optional[int] = None,
    max_pages: Optional[int] = None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> str:
    """Matnsiz sahifalarni OCR qiladi, matnli sahifalarni o'zgartirmay saqlaydi.

    Natija `[Sahifa N]` belgilari bilan; kamida bitta sahifa o'qilsa keshga yoziladi.
    OCR vositalari yo'q yoki hech narsa o'qilmasa bo'sh matn qaytadi.
    """
    langs = validate_langs(langs or DEFAULT_LANGS)
    dpi = int(dpi or DEFAULT_DPI)
    limit = int(max_pages or DEFAULT_MAX_PAGES)
    name = os.path.basename(pdf_path)
    if not ocr_available():
        logger.warning(
            f"[OCR] '{name}' skanerlangan, tesseract/pdftoppm yo'q. {_INSTALL_HINT}"
        )
        return ""

    blank = [
        i
        for i, t in enumerate(page_texts, 1)
        if len((t or "").strip()) < MIN_PAGE_CHARS
    ]
    todo = set(blank[:limit])
    logger.info(f"[OCR] '{name}': {len(todo)} ta sahifa o'qiladi ({langs}, {dpi} dpi).")

    parts, recognised, done = [], 0, 0
    for number, original in enumerate(page_texts, 1):
        if number in todo:
            done += 1
            try:
                text = clean_ocr_text(ocr_page(pdf_path, number, langs, dpi))
            except Exception as e:  # bitta sahifa butun hujjatni to'xtatmasin
                logger.warning(f"[OCR] '{name}' {number}-sahifa: {type(e).__name__}")
                text = ""
            if len(text) >= MIN_OCR_PAGE_CHARS:
                recognised += 1
                parts.append(f"[Sahifa {number}]\n{text}")
            if progress and done % 25 == 0:
                progress(done, len(todo))
            if done % 25 == 0:
                logger.info(f"[OCR] '{name}': {done}/{len(todo)}")
        elif (original or "").strip():
            parts.append(f"[Sahifa {number}]\n{original.strip()}")

    if not recognised:
        logger.warning(f"[OCR] '{name}': hech qaysi sahifadan matn o'qilmadi.")
        return ""
    result = "\n\n".join(parts)
    try:
        write_sidecar(pdf_path, result, langs, dpi)
    except OSError as e:
        logger.warning(f"[OCR] kesh yozilmadi ({type(e).__name__}): qayta o'qiladi")
    logger.info(f"[OCR] '{name}': {recognised} sahifa o'qildi, {len(result)} belgi.")
    return result
