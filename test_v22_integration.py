"""
Gemini_SMC_Titan_V22 robotlari (V22.5 oltin, SOLUSD) <-> ai_gateway.py shartnoma testi.

So'rov shablonlari robot .mq5 fayllaridan O'ZIDAN ajratib olinadi. Fayl topilmasa test o'tkazib yuboriladi.
Fayllarni shu papkaga qo'ying yoki yo'lni muhit o'zgaruvchisi bilan bering:
    V22_MQ5=...\\Gemini_SMC_Titan_V22_AI.mq5   V22_SOL_MQ5=...\\Gemini_SMC_Titan_V22_SOLUSD.mq5
Ishga tushirish:  pytest test_v22_integration.py -v
"""
import os
from typing import Optional

import pytest

try:                                   # asosiy test fayli ikki nomdan biri bilan turishi mumkin
    from test_gateway import env, client, install_provider  # noqa: F401  (fixture'lar)
except ImportError:
    from test_ai_gateway import env, client, install_provider  # noqa: F401
from test_mpp_integration import extract_format, mql_extract_string

_HERE = os.path.dirname(os.path.abspath(__file__))


def _find(env_name: str, default_name: str) -> Optional[str]:
    path = os.getenv(env_name) or os.path.join(_HERE, default_name)
    return path if os.path.exists(path) else None


V22_AI = _find("V22_MQ5", "Gemini_SMC_Titan_V22_AI.mq5")
V22_SOL = _find("V22_SOL_MQ5", "Gemini_SMC_Titan_V22_SOLUSD.mq5")

# (fayl, simvol, digits, spred (punkt), atr, kirish)
CASES = [
    pytest.param(V22_AI, "XAUUSD", 2, 35, 15.0, 3600.00, id="V22.5-XAUUSD"),
    pytest.param(V22_AI, "GOLD", 2, 35, 15.0, 3600.00, id="V22.5-GOLD"),
    pytest.param(V22_SOL, "SOLUSD", 2, 12, 2.5, 140.00, id="SOLUSD"),
]


def _src(path: Optional[str]) -> str:
    if not path:
        pytest.skip("robot .mq5 fayli topilmadi")
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _evaluate_body(src: str, sym: str, spread: int, atr: float, entry: float, direction: str) -> str:
    sign = 1 if direction == "BUY" else -1
    candle = extract_format(src, "bool QueryAiRiskGateway(", "candlesJson += StringFormat(")
    candles = "[" + ",".join(
        candle % (entry + 0.5 * atr, entry + atr, entry - 0.2 * atr, entry) for _ in range(5)) + "]"
    fmt = extract_format(src, "bool QueryAiRiskGateway(")
    sl = entry - sign * 2.0 * atr
    args = (sym, "M15", direction,
            entry, sl, entry + sign * 2.0 * atr, entry + sign * 5.0 * atr,
            entry * 0.999, entry * 1.001, 44.5, atr,
            spread, 699.28, 699.28, 0, candles)
    return fmt % args


@pytest.mark.parametrize("path,sym,digits,spread,atr,entry", CASES)
@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_v22_evaluate_payload_accepted(client, env, path, sym, digits, spread, atr, entry, direction) -> None:
    src = _src(path)
    install_provider(env, "groq", reply='{"decision":"approve","risk_percent":1.0,"confidence":78,"reason":"Trend mos, spred past"}')
    body = _evaluate_body(src, sym, spread, atr, entry, direction)
    r = client.post("/evaluate", content=body.encode("utf-8"), headers={"Content-Type": "application/json"})
    assert r.status_code == 200, (r.status_code, r.text, body)
    # V22 robotlari 'point' yubormaydi: gateway taxminiy punkt bilan ham spredni noto'g'ri rad etmasligi shart
    assert env["calls"], f"spred qoidasi AI ni chaqirtirmadi: {r.text}"
    assert mql_extract_string(r.text, "decision").strip().upper() == "APPROVE"
    assert 0.1 <= float(mql_extract_string(r.text, "risk_percent")) <= 1.5


@pytest.mark.parametrize("ev,direction", [("OPENED", "BUY"), ("TP1_PARTIAL", "SELL"), ("TP2_PARTIAL", "BUY")])
def test_v22_trade_events_accepted(client, env, ev, direction) -> None:
    src = _src(V22_AI)
    fmt = extract_format(src, "void NotifyGatewayTradeEvent(")
    closed, rem = (0.0, 0.01) if ev == "OPENED" else (0.01, 0.01)
    body = fmt % ("XAUUSD", "M15", ev, direction, 12345678, 3600.0, 3615.0, 3600.0,
                  closed, rem, 1.55, 699.28, 700.0, "Test")
    r = client.post("/trade-event", content=body.encode("utf-8"), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["event_type"] == ev
    assert env["sent"] and "XAUUSD" in env["sent"][-1]
