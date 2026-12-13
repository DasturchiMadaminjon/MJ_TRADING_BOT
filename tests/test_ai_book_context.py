"""AI baholash so'rovi: kitob qoidalari ro'yxati promptga qo'shiladi va RAG qidiruvi qisqa so'rov bilan ishlaydi."""

from unittest.mock import AsyncMock

import pytest

from utils.ai_engine import AIEngine

KEY = "AIza" + "x" * 35

SIGNAL = {
    "symbol": "EUR/USD",
    "direction": "buy",
    "entry": 1.1,
    "sl": 1.09,
    "tp1": 1.115,
    "quality": 80.0,
    "reason": "SMC Pullback (Q:80%)",
    "book_context": "KITOB QOIDALARI: tekshiring... Joriy holat: London killzone",
}


@pytest.mark.asyncio
async def test_prompt_contains_the_book_context_and_keeps_verdict_first_rule():
    engine = AIEngine(api_keys=[KEY])
    engine.get_analysis = AsyncMock(return_value="TASDIQLANDI")
    approved, _ = await engine.evaluate_trade_signal(SIGNAL)
    prompt = engine.get_analysis.await_args.args[0]
    assert approved is True
    assert "KITOB QOIDALARI" in prompt and "London killzone" in prompt
    assert "VERDICT FIRST" in prompt
    assert prompt.index("KITOB QOIDALARI") < prompt.index("VERDICT FIRST")


@pytest.mark.asyncio
async def test_without_book_context_the_prompt_is_unchanged_in_meaning():
    engine = AIEngine(api_keys=[KEY])
    engine.get_analysis = AsyncMock(return_value="TASDIQLANDI")
    await engine.evaluate_trade_signal({"symbol": "X"})
    prompt = engine.get_analysis.await_args.args[0]
    assert "KITOB QOIDALARI" not in prompt and "None" not in prompt


@pytest.mark.asyncio
async def test_rag_gets_a_short_focused_query_not_the_whole_prompt():
    engine = AIEngine(api_keys=[KEY])
    engine.get_analysis = AsyncMock(return_value="TASDIQLANDI")
    await engine.evaluate_trade_signal(SIGNAL)
    kwargs = engine.get_analysis.await_args.kwargs
    query = kwargs["rag_query"]
    assert "EUR/USD" in query and len(query) < 300
    assert "KITOB QOIDALARI" not in query


class FakeRag:
    def __init__(self):
        self.queries = []

    def search(self, query):
        self.queries.append(query)
        return "KONTEKST"


@pytest.mark.asyncio
async def test_get_analysis_uses_rag_query_when_given_and_the_prompt_otherwise():
    engine = AIEngine(api_keys=[KEY])
    engine.rag = FakeRag()

    async def fake_gemini(**kwargs):
        return "javob"

    engine._get_gemini_analysis = fake_gemini
    await engine.get_analysis("uzun savol", rag_query="qisqa")
    await engine.get_analysis("boshqa savol")
    assert engine.rag.queries == ["qisqa", "boshqa savol"]
