"""utils/ai_engine.py: AI hukmini o'qish va RAG ni xavfsiz chaqirish."""

import threading
from unittest.mock import AsyncMock

import pytest

from utils.ai_engine import AIEngine, parse_verdict

KEY = "AIza" + "x" * 35


@pytest.mark.parametrize(
    "text",
    [
        "TASDIQLANDI\nSababi: BOS va FVG mos.",
        "Tasdiqlayman: Bu signal SMC mantiqiga mos.",
        "Tahlil: Grafikda kuchli BOS ko'rinmoqda. RR juda yaxshi. TASDIQLAYMAN",
        "APPROVED - structure is clean",
    ],
)
def test_approvals(text):
    assert parse_verdict(text) == "approved"


@pytest.mark.parametrize(
    "text",
    [
        "RAD ETILDI\nTrendga qarshi.",
        "Rad etaman: xavfli savdo.",
        "RAD ETILDI. Sabab: avvalgi tahlilda TASDIQLANDI deb yozilgan edi, endi yo'q.",
        "NOT APPROVED: structure is unclear",
        "I do not approve this setup",
        "TASDIQLANMADI",
        "Tasdiqlamayman, signal zaif",
        "TASDIQLAMAYMAN",
        "Bu signal yaxshi ko'rinadi",  # verdikt yo'q: ehtiyotkor, rad
        "x" * 120 + " TASDIQLANDI",  # verdikt boshida emas
    ],
)
def test_rejections(text):
    assert parse_verdict(text) == "rejected"


@pytest.mark.parametrize(
    "text", ["❌ Barcha API kalitlar band.", "❌ AI xatoligi: 500", "", "   ", None]
)
def test_errors(text):
    assert parse_verdict(text) == "error"


@pytest.mark.asyncio
async def test_evaluate_still_returns_a_bool_and_text():
    engine = AIEngine(api_keys=[KEY])
    engine.get_analysis = AsyncMock(return_value="RAD ETILDI. keyin TASDIQLANDI")
    approved, text = await engine.evaluate_trade_signal({"symbol": "X"})
    assert approved is False and "RAD ETILDI" in text


class FakeRag:
    def __init__(self, result="KONTEKST", boom=False):
        self.result, self.boom, self.thread = result, boom, None

    def search(self, query):
        self.thread = threading.get_ident()
        if self.boom:
            raise RuntimeError("embedding xatosi")
        return self.result


async def run_with_rag(rag):
    engine = AIEngine(api_keys=[KEY])
    engine.rag = rag
    captured = {}

    async def fake_gemini(**kwargs):
        captured.update(kwargs)
        return "javob"

    engine._get_gemini_analysis = fake_gemini
    result = await engine.get_analysis("savol")
    return result, captured


@pytest.mark.asyncio
async def test_rag_search_does_not_run_on_the_event_loop_thread():
    rag = FakeRag()
    result, captured = await run_with_rag(rag)
    assert result == "javob"
    assert rag.thread is not None and rag.thread != threading.get_ident()
    assert "KONTEKST" in captured["full_instruction"]


@pytest.mark.asyncio
async def test_rag_none_result_does_not_leak_the_word_none():
    _, captured = await run_with_rag(FakeRag(result=None))
    assert "None" not in captured["full_instruction"]


@pytest.mark.asyncio
async def test_rag_failure_does_not_break_the_analysis():
    result, captured = await run_with_rag(FakeRag(boom=True))
    assert result == "javob"
    assert "None" not in captured["full_instruction"]
