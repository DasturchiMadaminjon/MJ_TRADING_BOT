"""utils/rag_engine.py + OCR: skanerlangan PDF bilim bazasiga matn bo'lib kiradi."""

import asyncio
import os
import time
from unittest.mock import MagicMock, patch

import pytest
from pypdf import PdfWriter

from utils import ocr_fallback as ocr
from utils.rag_engine import RAGEngine

KEY = "AIza" + "x" * 35


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RAG_OCR", raising=False)
    with patch("utils.rag_engine.genai.Client") as client_cls:
        resp = MagicMock()
        resp.embeddings = [MagicMock(values=[0.1, 0.2, 0.3])]
        client_cls.return_value.models.embed_content.return_value = resp
        eng = RAGEngine(
            api_keys=KEY,
            k_base_dir=str(tmp_path / "kb"),
            index_file=str(tmp_path / "vector_db" / "index.json"),
        )
    return eng


def scanned_pdf(folder, name="skan.pdf", pages=3):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        writer.write(f)
    return path


@pytest.fixture
def fake_ocr(monkeypatch):
    calls = []

    def page(path, page_no, langs, dpi):
        calls.append(page_no)
        return f"OCR sahifa {page_no}: order block va CHoCH tushuntirilgan matn."

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_page", page)
    return calls


def test_scanned_pdf_yields_text_through_ocr(engine, fake_ocr):
    path = scanned_pdf(engine.k_base_dir)
    text = engine.extract_text_advanced(path)
    assert "OCR sahifa 1" in text and "OCR sahifa 3" in text
    assert fake_ocr == [1, 2, 3]


def test_second_extraction_uses_the_sidecar_not_ocr(engine, fake_ocr):
    path = scanned_pdf(engine.k_base_dir)
    first = engine.extract_text_advanced(path)
    assert "OCR sahifa 1" in first
    fake_ocr.clear()
    assert engine.extract_text_advanced(path) == first
    assert fake_ocr == []


def test_prebuilt_sidecar_is_used_without_any_ocr_tool(engine, monkeypatch):
    path = scanned_pdf(engine.k_base_dir)
    ocr.write_sidecar(
        path, "[Sahifa 1]\nTayyor OCR matni: SMC asoslari.", "eng+tur", 110
    )
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    assert "Tayyor OCR matni" in engine.extract_text_advanced(path)


def test_ocr_can_be_switched_off(engine, fake_ocr, monkeypatch):
    monkeypatch.setenv("RAG_OCR", "0")
    path = scanned_pdf(engine.k_base_dir)
    assert engine.extract_text_advanced(path).strip() == ""
    assert fake_ocr == []


def test_text_pdf_is_never_ocred(engine, fake_ocr):
    path = os.path.join(engine.k_base_dir, "matnli.pdf")
    with open(path, "wb") as f:
        f.write(b"%PDF-1.4")
    page = MagicMock()
    page.extract_text.return_value = (
        "Bu oddiy matnli sahifa, unda matn qatlami bor. " * 3
    )
    reader = MagicMock()
    reader.pages = [page] * 5
    with patch("pypdf.PdfReader", return_value=reader):
        text = engine.extract_text_advanced(path)
    assert "matnli sahifa" in text
    assert fake_ocr == []


def test_missing_ocr_tools_keep_the_old_behaviour(engine, monkeypatch):
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    path = scanned_pdf(engine.k_base_dir)
    assert engine.extract_text_advanced(path).strip() == ""


@pytest.mark.asyncio
async def test_index_has_one_source_per_pdf_not_pdf_plus_sidecar(engine, fake_ocr):
    path = scanned_pdf(engine.k_base_dir)
    engine.extract_text_advanced(path)  # sidecar yaratadi
    assert os.path.exists(ocr.sidecar_path(path))
    await engine.build_index(force=True)
    assert engine.documents
    assert all("[Manba: skan.pdf]" in d for d in engine.documents)
    assert not any("_OCR.txt" in d for d in engine.documents)


@pytest.mark.asyncio
async def test_orphan_sidecar_is_indexed_as_a_normal_text_file(engine):
    side = os.path.join(engine.k_base_dir, "yolgiz_OCR.txt")
    with open(side, "w", encoding="utf-8") as f:
        f.write("PDF yo'q, lekin bu matn bazaga kirishi kerak. " * 5)
    await engine.build_index(force=True)
    assert any("[Manba: yolgiz_OCR.txt]" in d for d in engine.documents)


def test_kb_stats_hide_sidecars_of_existing_pdfs(engine):
    path = scanned_pdf(engine.k_base_dir)
    ocr.write_sidecar(path, "[Sahifa 1]\nOCR matni", "eng+tur", 110)
    assert os.path.exists(ocr.sidecar_path(path))
    names = [f["name"] for f in engine.get_kb_stats()["files"]]
    assert names == ["skan.pdf"]


@pytest.mark.asyncio
async def test_slow_extraction_does_not_block_the_event_loop(engine):
    with open(os.path.join(engine.k_base_dir, "a.txt"), "w", encoding="utf-8") as f:
        f.write("matn " * 30)
    stamps = []

    def slow_extract(path):
        import time

        time.sleep(0.4)
        return "uzoq davom etgan OCR natijasi " * 5

    engine.extract_text_advanced = slow_extract

    async def ticker():
        while True:
            await asyncio.sleep(0.02)
            stamps.append(time.monotonic())

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0.1)  # ticker avval ishga tushib, bir necha belgi qoldirsin
    try:
        await engine.build_index(force=True)
    finally:
        task.cancel()
    assert len(stamps) >= 5
    longest_stall = max(b - a for a, b in zip(stamps, stamps[1:]))
    assert longest_stall < 0.25, f"event loop {longest_stall:.2f}s qotib qoldi"
