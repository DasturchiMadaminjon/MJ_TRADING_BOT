"""
AI provayderlarni jonli tekshirish (Telegram'ga xabar YUBORMAYDI, savdo qilmaydi).

.env dagi kalitlar va modellar bilan har bir faol provayderga bitta namunaviy oltin signalini yuboradi va
natijani ko'rsatadi: ishladimi, qaysi model, necha soniya, qanday qaror.

Ishga tushirish (gateway ishlab turmasa ham bo'ladi):
    python check_providers.py                (hammasi)
    python check_providers.py gemini claude  (faqat tanlanganlar)
"""
import asyncio
import sys
import time
from typing import Any, Dict, List, Optional

import ai_gateway as ag

# Namunaviy signal: oltin BUY, SL = 3.5 ATR (MultiPairPro oltin profili), R:R = 2.5
SAMPLE = {
    "symbol": "GOLD",
    "timeframe": "H1",
    "direction": "BUY",
    "entry_price": 3600.00,
    "sl_price": 3547.50,
    "tp1_price": 3652.50,
    "tp3_price": 3731.25,
    "ema_fast": 3590.0,
    "ema_slow": 3500.0,
    "rsi": 42.0,
    "atr": 15.0,
    "spread_points": 35,
    "balance": 78.0,
    "equity": 78.0,
    "open_positions": 0,
    "point": 0.01,
    "spread_atr_pct": 2.3,
    "recent_candles": [
        {"o": 3592.0, "h": 3598.0, "l": 3590.0, "c": 3597.0},
        {"o": 3597.0, "h": 3601.0, "l": 3595.0, "c": 3599.0},
    ],
}

CHECK_TIMEOUT = 20.0  # tekshiruvda kutish vaqti: sekin bo'lsa ham javobni ko'ramiz, so'ng 'SEKIN' deb belgilaymiz


async def _check_one(provider: str, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "provider": provider,
        "model": ag.model_for(provider),
        "ok": False,
        "seconds": 0.0,
        "slow": False,
        "decision": "",
        "risk": 0.0,
        "confidence": 0,
        "error": "",
        "retired": ag.model_for(provider) in ag.RETIRED_MODELS,
    }
    started = time.monotonic()
    try:
        raw = await asyncio.wait_for(ag.PROVIDER_CALLERS[provider](system_prompt, user_prompt, CHECK_TIMEOUT), CHECK_TIMEOUT)
        decision = ag.build_decision(ag.extract_json_object(raw), provider)
        result.update(ok=True, decision=decision.decision, risk=decision.risk_percent, confidence=decision.confidence)
    except asyncio.TimeoutError:
        result["error"] = f"vaqt tugadi ({CHECK_TIMEOUT:.0f}s)"
    except Exception as exc:  # noqa: BLE001
        result["error"] = ag.redact(f"{type(exc).__name__}: {exc}")[:220]
    result["seconds"] = time.monotonic() - started
    # Ishlab chiqarishda provayder shu vaqtdan keyin uziladi (AI_PROVIDER_TIMEOUT_SEC)
    result["slow"] = result["ok"] and result["seconds"] > ag.PROVIDER_TIMEOUT
    return result


async def run_check(providers: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Faol (kalitli yoki Claude CLI) provayderlarni ketma-ket sinaydi. Kalitlar natijaga tushmaydi."""
    active = ag.get_active_providers()
    wanted = [p for p in active if not providers or p in providers]
    signal = ag.TradeSignalRequest(**SAMPLE)
    metrics = ag.compute_metrics(signal)
    system_prompt = ag.build_system_prompt(metrics["kind"])
    user_prompt = ag.build_user_prompt(signal, metrics)
    return [await _check_one(p, system_prompt, user_prompt) for p in wanted]


def format_result(r: Dict[str, Any]) -> str:
    head = f"{r['provider']:<11}{r['model']:<30}{r['seconds']:5.1f}s  "
    if r["ok"]:
        tail = f"[OK]   qaror={r['decision']} risk={r['risk']}% ishonch={r['confidence']}%"
        if r["slow"]:
            tail += f"  [SEKIN: ishlab chiqarishda {ag.PROVIDER_TIMEOUT:.0f}s dan keyin uziladi]"
    else:
        tail = f"[XATO] {r['error']}"
    if r["retired"]:
        tail += f"  [ESKIRGAN MODEL: {ag.RETIRED_MODELS[r['model']]} - .env da yangilang]"
    return head + tail


def main(argv: List[str]) -> int:
    results = asyncio.run(run_check([a.lower() for a in argv] or None))
    if not results:
        print("Faol provayder topilmadi: .env da kamida bitta API kaliti yoki o'rnatilgan Claude CLI (claude_cli) bo'lishi kerak.")
        return 2
    print(f"Namunaviy signal: GOLD BUY, SL 3.5 ATR | ishlab chiqarish byudjeti: {ag.BUDGET_SEC:.1f}s, "
          f"bitta provayder: {ag.PROVIDER_TIMEOUT:.1f}s\n")
    for r in results:
        print(format_result(r))
    failed = [r["provider"] for r in results if not r["ok"]]
    print("\nHammasi ishlayapti." if not failed else f"\nIshlamayotganlar: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
