"""utils/ocr_fallback.py: skanerlangan PDF lar uchun OCR zaxirasi."""

import logging
import os
import subprocess
from unittest.mock import MagicMock

import pytest

from utils import ocr_fallback as ocr


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "kitob.pdf"
    path.write_bytes(b"%PDF-1.4 test-content-1")
    return str(path)


# ── matnni tozalash ───────────────────────────────────────────────────────────
def test_clean_drops_noise_lines_and_keeps_sentences():
    raw = (
        "Order block narx qaytib keladigan zona hisoblanadi.\n"
        "| | |\n"
        "1.19000\n"
        "4.17000\n"
        "1 1,\n"
        "\n\n\n"
        "BOS sinishidan keyin FVG kutiladi.\n"
    )
    cleaned = ocr.clean_ocr_text(raw)
    assert "Order block narx qaytib keladigan zona hisoblanadi." in cleaned
    assert "BOS sinishidan keyin FVG kutiladi." in cleaned
    assert "1.19000" not in cleaned and "| | |" not in cleaned
    assert "\n\n\n" not in cleaned


def test_clean_collapses_inner_whitespace_and_handles_empty():
    assert ocr.clean_ocr_text("Risk   savdoga   1% dan oshmasin") == (
        "Risk savdoga 1% dan oshmasin"
    )
    assert ocr.clean_ocr_text("") == ""
    assert ocr.clean_ocr_text(None) == ""


# ── sidecar (kesh) fayli ──────────────────────────────────────────────────────
def test_sidecar_path_sits_next_to_the_pdf(pdf):
    assert ocr.sidecar_path(pdf) == pdf[: -len(".pdf")] + "_OCR.txt"


def test_sidecar_round_trip_without_the_header(pdf):
    ocr.write_sidecar(pdf, "[Sahifa 1]\nSalom dunyo matni.", "eng+tur", 110)
    assert ocr.read_sidecar(pdf) == "[Sahifa 1]\nSalom dunyo matni."


def test_sidecar_is_stale_when_the_pdf_changes(pdf):
    ocr.write_sidecar(pdf, "eski matn", "eng", 110)
    with open(pdf, "ab") as f:
        f.write(b"changed")
    assert ocr.read_sidecar(pdf) is None


@pytest.mark.parametrize(
    "content", ["", "hech qanday sarlavha\nmatn", "#OCR-SIDECAR\nx"]
)
def test_missing_or_malformed_sidecar_is_ignored(pdf, content):
    assert ocr.read_sidecar(pdf) is None
    with open(ocr.sidecar_path(pdf), "w", encoding="utf-8") as f:
        f.write(content)
    assert ocr.read_sidecar(pdf) is None


def test_sidecar_write_is_atomic_and_leaves_no_temp_files(pdf, tmp_path):
    ocr.write_sidecar(pdf, "matn", "eng", 110)
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


def test_is_sidecar_of_existing_pdf(pdf, tmp_path):
    side = ocr.sidecar_path(pdf)
    ocr.write_sidecar(pdf, "matn", "eng", 110)
    assert ocr.is_sidecar_of_existing_pdf(side) is True
    other = tmp_path / "oddiy_OCR.txt"
    other.write_text("PDF yo'q")
    assert ocr.is_sidecar_of_existing_pdf(str(other)) is False
    plain = tmp_path / "kitob.txt"
    plain.write_text("oddiy")
    assert ocr.is_sidecar_of_existing_pdf(str(plain)) is False


# ── qachon OCR kerak ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "pages, expected",
    [
        ([""] * 10, True),
        (["matn " * 20] * 7 + [""] * 3, True),  # 30% bo'sh
        (["matn " * 20] * 9 + [""], False),  # 10% bo'sh: oddiy matnli PDF
        (["  \n "] * 4, True),
        ([], False),
    ],
)
def test_needs_ocr(pages, expected):
    assert ocr.needs_ocr(pages) is expected


# ── OCR jarayoni ──────────────────────────────────────────────────────────────
@pytest.fixture
def fake_engine(monkeypatch):
    calls = []

    def fake_ocr_page(path, page_no, langs, dpi):
        calls.append(page_no)
        return f"OCR matni {page_no}: order block va likvidlik haqida."

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_page", fake_ocr_page)
    return calls


def test_only_image_pages_are_ocred_and_text_pages_are_kept(pdf, fake_engine):
    pages = [
        "Matnli sahifa bir: oddiy PDF matni shu yerda.",
        "",
        "",
        "Matnli sahifa to'rt: yana matn.",
    ]
    text = ocr.extract_with_ocr(pdf, pages)
    assert fake_engine == [2, 3]
    assert (
        text.index("[Sahifa 1]") < text.index("[Sahifa 2]") < text.index("[Sahifa 4]")
    )
    assert (
        "Matnli sahifa bir" in text and "OCR matni 2" in text and "OCR matni 3" in text
    )


def test_result_is_cached_in_a_sidecar(pdf, fake_engine):
    text = ocr.extract_with_ocr(pdf, ["", ""])
    assert ocr.read_sidecar(pdf) == text


def test_unavailable_ocr_returns_empty_and_warns(pdf, monkeypatch, caplog):
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    monkeypatch.setattr(
        ocr, "ocr_page", MagicMock(side_effect=AssertionError("chaqirilmasin"))
    )
    with caplog.at_level(logging.WARNING):
        assert ocr.extract_with_ocr(pdf, ["", ""]) == ""
    assert "tesseract" in caplog.text.lower()
    assert not os.path.exists(ocr.sidecar_path(pdf))


def test_one_failing_page_does_not_break_the_rest(pdf, monkeypatch):
    def flaky(path, page_no, langs, dpi):
        if page_no == 2:
            raise RuntimeError("tesseract qulab tushdi")
        return "Yaxshi sahifa matni: BOS va CHoCH tushuntirilgan."

    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_page", flaky)
    text = ocr.extract_with_ocr(pdf, ["", "", ""])
    assert "[Sahifa 1]" in text and "[Sahifa 3]" in text and "[Sahifa 2]" not in text


def test_nothing_recognised_returns_empty_and_writes_no_sidecar(pdf, monkeypatch):
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_page", lambda *a: "| | 1.2 \n 3,4")
    assert ocr.extract_with_ocr(pdf, ["", ""]) == ""
    assert not os.path.exists(ocr.sidecar_path(pdf))


def test_page_limit_protects_against_endless_jobs(pdf, fake_engine):
    ocr.extract_with_ocr(pdf, [""] * 50, max_pages=5)
    assert fake_engine == [1, 2, 3, 4, 5]


# ── tashqi buyruqlar xavfsizligi ──────────────────────────────────────────────
def test_ocr_page_uses_argument_lists_without_a_shell(pdf, monkeypatch, tmp_path):
    seen = []

    def fake_run(cmd, **kwargs):
        seen.append((cmd, kwargs))
        if cmd[0] == "pdftoppm":
            (tmp_path / "unused").write_text("")
            prefix = cmd[-1]
            with open(prefix + "-001.png", "wb") as f:
                f.write(b"png")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return subprocess.CompletedProcess(cmd, 0, "Topilgan matn".encode(), b"")

    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    out = ocr.ocr_page(pdf, 3, "eng+tur", 110)
    assert out == "Topilgan matn"
    for cmd, kwargs in seen:
        assert isinstance(cmd, list) and not kwargs.get("shell")
        assert kwargs.get("timeout")
    render, recognise = seen[0][0], seen[1][0]
    assert os.path.isabs(render[render.index("-png") + 1])
    assert recognise[recognise.index("-l") + 1] == "eng+tur"


@pytest.mark.parametrize("bad", ["eng; rm -rf /", "-c foo", "", "eng+", "../etc"])
def test_invalid_language_codes_are_rejected(bad):
    with pytest.raises(ValueError):
        ocr.validate_langs(bad)


def test_valid_language_codes_pass():
    assert ocr.validate_langs("eng+tur+rus") == "eng+tur+rus"
