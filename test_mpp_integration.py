"""
MultiPairPro.mq5 <-> ai_gateway.py shartnoma (contract) testi.

Robot yuboradigan JSON shabloni .mq5 fayldan O'ZIDAN ajratib olinadi (StringFormat literali),
shuning uchun EA kodi o'zgarsa va gateway bilan mos kelmay qolsa, bu test yiqiladi.

Ishga tushirish (tarmoqsiz, Telegram'ga xabar yubormaydi):
    pytest test_mpp_integration.py -v
Robot fayli (MultiPairPro.mq5) shu papkada bo'lmasa testlar O'TKAZIB YUBORILADI (xato emas).
Oltin versiyasini tekshirish:  set MPP_MQ5=D:\\yo'l\\MultiPairPro_Gold.mq5   (PowerShell: $env:MPP_MQ5="...")
"""
import os
import re
from typing import List, Tuple

import pytest

try:                                   # asosiy test fayli ikki nomdan biri bilan turishi mumkin
    from test_gateway import env, client, install_provider  # noqa: F401  (fixture'lar)
except ImportError:
    from test_ai_gateway import env, client, install_provider  # noqa: F401

_HERE = os.path.dirname(os.path.abspath(__file__))
# Robot fayli shu papkada bo'lsa avtomatik topiladi; boshqa joyda bo'lsa MPP_MQ5 muhit o'zgaruvchisi bilan yo'lni bering
# (MultiPairPro_Gold.mq5 ni tekshirish uchun ham shu o'zgaruvchi).
MQ5_PATH = os.getenv("MPP_MQ5") or os.path.join(_HERE, "MultiPairPro.mq5")

# (instrument, digits, point, spread_points, atr, entry)
SYMBOLS: List[Tuple[str, int, float, int, float, float]] = [
    ("EURUSD", 5, 0.00001, 16, 0.00115, 1.10000),
    ("AUDUSD", 5, 0.00001, 18, 0.00112, 0.65000),
    ("USDCAD", 5, 0.00001, 22, 0.00141, 1.35000),
    ("USDJPY", 3, 0.001, 16, 0.106, 150.000),
    ("EURJPY", 3, 0.001, 26, 0.143, 160.000),
    ("USDCHF", 5, 0.00001, 22, 0.00103, 0.88000),
    ("AUDJPY", 3, 0.001, 25, 0.132, 98.000),
    ("XAUUSD", 2, 0.01, 35, 15.0, 3600.00),        # oltin profili (v1.02 + MPP_Gold_XAUUSD.set)
]


# ---------- .mq5 dan StringFormat shablonini ajratish ----------
def _read_src() -> str:
    if not os.path.exists(MQ5_PATH):
        pytest.skip(f"robot fayli topilmadi: {MQ5_PATH} (MultiPairPro.mq5 ni shu papkaga qo'ying yoki MPP_MQ5 ni bering)")
    with open(MQ5_PATH, encoding="utf-8") as f:
        return f.read()


def extract_format(src: str, after: str, needle: str = "string payload = StringFormat(") -> str:
    """`after` dan keyingi birinchi `needle` ning ketma-ket qo'shtirnoqli literallarini yig'adi (MQL tutashtirishi)."""
    pos = src.index(needle, src.index(after)) + len(needle)
    chunks: List[str] = []
    for i, line in enumerate(src[pos:].splitlines()):
        s = line.strip()
        if i == 0 and s == "":
            continue
        m = re.match(r'^"((?:[^"\\]|\\.)*)"\s*,?\s*$', s)
        if not m:
            break
        chunks.append(m.group(1))
    assert chunks, f"shablon topilmadi: {after} / {needle}"
    return "".join(chunks).replace('\\"', '"').replace("%I64u", "%d")


def mql_extract_string(js: str, key: str) -> str:
    """MQL5 ExtractJsonString ning aynan nusxasi."""
    pattern = '"' + key + '":'
    pos = js.find(pattern)
    if pos < 0:
        return ""
    pos += len(pattern)
    while pos < len(js) and js[pos] in (" ", '"'):
        pos += 1
    end = pos
    while end < len(js):
        if js[end] in ('"', ",", "}"):
            break
        end += 1
    return js[pos:end]


def dts(v: float, digits: int) -> str:
    return f"{v:.{digits}f}"


# Gateway talab qiladigan asosiy maydonlar. point va spread_atr_pct IXTIYORIY: eski robotlar yubormaydi,
# gateway ularni instrument turiga qarab o'zi aniqlaydi.
CORE_KEYS = ("symbol", "timeframe", "direction", "entry_price", "sl_price", "tp1_price", "tp3_price", "ema_fast",
             "ema_slow", "rsi", "atr", "spread_points", "balance", "equity", "open_positions", "recent_candles")
OPTIONAL_KEYS = ("point", "spread_atr_pct")
_PLACEHOLDER = r"%[-+ #0-9.]*[sdif]"


def payload_keys(fmt: str) -> List[str]:
    """StringFormat shablonidagi JSON kalitlari TARTIBI bilan. Kalitsiz placeholder bo'lsa xato."""
    keys = re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)":"?' + _PLACEHOLDER, fmt)
    assert len(keys) == len(re.findall(_PLACEHOLDER, fmt)), f"kalitga bog'lanmagan placeholder bor: {fmt[:120]}"
    return keys


def build_evaluate(src: str, sym: str, digits: int, point: float, spread_pts: int, atr: float, entry: float,
                   direction: str = "SELL", sl_mult: float = 1.5) -> str:
    """Robotning HAQIQIY shabloni bo'yicha /evaluate tanasi. Maydonlar kalit bo'yicha to'ldiriladi,
    shuning uchun point/spread_atr_pct yubormaydigan eski robot ham, yuboradigan yangisi ham sinaladi."""
    fmt_candle = extract_format(src, "bool QueryAi(", "candles += StringFormat(")
    candles = "[" + ",".join(
        fmt_candle % (dts(entry + 0.5 * atr, digits), dts(entry + atr, digits), dts(entry - 0.2 * atr, digits), dts(entry, digits))
        for _ in range(5)) + "]"
    sign = 1 if direction == "BUY" else -1
    sl = entry - sign * sl_mult * atr
    tp1 = entry + sign * sl_mult * atr                # 1R
    tp3 = entry + sign * 2.5 * sl_mult * atr          # 2.5R
    values = {
        "symbol": sym, "timeframe": "H1", "direction": direction,
        "entry_price": dts(entry, digits), "sl_price": dts(sl, digits),
        "tp1_price": dts(tp1, digits), "tp3_price": dts(tp3, digits),
        "ema_fast": dts(entry * 0.999, digits), "ema_slow": dts(entry * 1.001, digits),
        "rsi": 44.5, "atr": dts(atr, digits), "spread_points": spread_pts,
        "point": f"{point:.8f}", "spread_atr_pct": spread_pts * point / atr * 100.0,
        "balance": 78.0, "equity": 78.0, "open_positions": 0, "recent_candles": candles,
    }
    fmt = extract_format(src, "bool QueryAi(")
    keys = payload_keys(fmt)
    unknown = [k for k in keys if k not in values]
    assert not unknown, f"robot yangi maydon yuboradi: {unknown} - testga qo'shing va gateway qabul qilishini tekshiring"
    return fmt % tuple(values[k] for k in keys)


def build_event(src: str, sym: str, digits: int, event_type: str, direction: str, entry: float, atr: float,
                profit: float, closed: float, rem: float, note: str) -> str:
    fmt = extract_format(src, "void NotifyEvent(")
    args = (sym, "H1", event_type, direction, 12345678,
            dts(entry, digits), dts(entry + atr, digits), dts(entry - 0.1 * atr, digits),
            closed, rem, profit, 79.5, 79.5, note)
    return fmt % args


# ---------- testlar ----------
def test_format_extraction_sanity() -> None:
    src = _read_src()
    f_eval = extract_format(src, "bool QueryAi(")
    f_evt = extract_format(src, "void NotifyEvent(")
    for key in CORE_KEYS:
        assert f'"{key}":' in f_eval, key
    for key in ("event_type", "ticket", "entry_price", "event_price", "new_sl", "closed_lots", "remaining_lots",
                "profit_usd", "note"):
        assert f'"{key}":' in f_evt, key


def test_robot_sends_point_and_spread_atr_pct_or_explains_why_not() -> None:
    """v1.03+ robot point va spread_atr_pct yuboradi. Eski robot yubormasa test O'TKAZIB YUBORILADI (gateway o'zi taxmin qiladi)."""
    keys = payload_keys(extract_format(_read_src(), "bool QueryAi("))
    missing = [k for k in OPTIONAL_KEYS if k not in keys]
    if missing:
        pytest.skip(f"MultiPairPro.mq5 eski versiya: {missing} yubormaydi (gateway instrument turiga qarab taxmin qiladi). "
                    "Yangi (v1.04) fayl tavsiya etiladi.")


def _fake_robot(extra: str) -> str:
    """Sintetik MQL parcha: sinov yordamchilari robot faylisiz ham tekshiriladi."""
    return (
        'bool QueryAi(...)\n   string payload = StringFormat(\n'
        '      "{\\"symbol\\":\\"%s\\",\\"timeframe\\":\\"%s\\",\\"direction\\":\\"%s\\","\n'
        '      "\\"entry_price\\":%s,\\"sl_price\\":%s,\\"tp1_price\\":%s,\\"tp3_price\\":%s,"\n'
        '      "\\"ema_fast\\":%s,\\"ema_slow\\":%s,\\"rsi\\":%.2f,\\"atr\\":%s,\\"spread_points\\":%d,"\n'
        + extra +
        '      "\\"balance\\":%.2f,\\"equity\\":%.2f,\\"open_positions\\":%d,\\"recent_candles\\":%s}",\n'
        '      a, b);\n'
        '   candles += StringFormat(\n      "{\\"o\\":%s,\\"h\\":%s,\\"l\\":%s,\\"c\\":%s}",\n      x);\n'
    )


def test_payload_keys_follow_the_format_order() -> None:
    assert payload_keys('{"a":"%s","b":%.2f,"c":%d}') == ["a", "b", "c"]


def test_payload_keys_rejects_placeholder_without_key() -> None:
    with pytest.raises(AssertionError):
        payload_keys('{"a":"%s",%d}')


def test_build_evaluate_adapts_to_old_robot_without_optional_fields() -> None:
    import json
    old = build_evaluate(_fake_robot(""), "EURUSD", 5, 0.00001, 16, 0.00115, 1.1)
    new = build_evaluate(_fake_robot('      "\\"point\\":%s,\\"spread_atr_pct\\":%.2f,"\n'), "EURUSD", 5, 0.00001, 16, 0.00115, 1.1)
    assert set(json.loads(old)) == set(CORE_KEYS)
    assert set(json.loads(new)) == set(CORE_KEYS) | set(OPTIONAL_KEYS)


def test_build_evaluate_fails_loudly_on_unknown_new_robot_field() -> None:
    with pytest.raises(AssertionError, match="yangi maydon"):
        build_evaluate(_fake_robot('      "\\"magic\\":%d,"\n'), "EURUSD", 5, 0.00001, 16, 0.00115, 1.1)


@pytest.mark.parametrize("sym,digits,point,spr,atr,entry", SYMBOLS)
@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_robot_evaluate_payload_accepted_for_all_symbols(client, env, sym, digits, point, spr, atr, entry,
                                                           direction) -> None:
    install_provider(env, "groq", reply='{"decision":"approve","risk_percent":1.2,"confidence":78,"reason":"Trend mos, spred past"}')
    body = build_evaluate(_read_src(), sym, digits, point, spr, atr, entry, direction)
    r = client.post("/evaluate", content=body.encode("utf-8"), headers={"Content-Type": "application/json"})
    assert r.status_code == 200, (r.status_code, r.text, body)

    # EA shu matnni o'zining ExtractJsonString funksiyasi bilan o'qiydi
    decision = mql_extract_string(r.text, "decision").strip().upper()
    risk = float(mql_extract_string(r.text, "risk_percent"))
    provider = mql_extract_string(r.text, "provider_used")
    assert decision == "APPROVE"
    assert 0.1 <= risk <= 1.5
    assert provider == "groq"
    # Telegram xabari shu instrument bilan ketdi
    assert any(sym in m for m in env["sent"])


def test_wide_spread_is_rejected_by_rule_guard_not_by_ai(client, env) -> None:
    """Robot yuborgan spread_atr_pct (ATR ulushi) bo'yicha: 40% > 30% -> AI chaqirilmaydi."""
    install_provider(env, "groq", reply='{"decision":"APPROVE","risk_percent":1,"confidence":90,"reason":"x"}')
    body = build_evaluate(_read_src(), "EURUSD", 5, 0.00001, 46, 0.00115, 1.10000)   # 0.00046/0.00115 = 40%
    r = client.post("/evaluate", content=body.encode(), headers={"Content-Type": "application/json"}).json()
    assert r["decision"] == "REJECT"
    assert env["calls"] == []


@pytest.mark.parametrize("ev,direction", [
    ("OPENED", "BUY"), ("TP1_PARTIAL", "SELL"), ("TP2_PARTIAL", "BUY"),
    ("TP3_CLOSED", "SELL"), ("SL_HIT", "BUY"), ("CLOSED", "SELL"),
])
@pytest.mark.parametrize("sym,digits,point,spr,atr,entry", SYMBOLS[:3] + SYMBOLS[5:])
def test_robot_trade_events_accepted(client, env, ev, direction, sym, digits, point, spr, atr, entry) -> None:
    note = "EA tomonidan yopildi (Juma / kunlik chegara / qo'lda) | Jami natija: 5.12$" if ev == "CLOSED" else "Test"
    closed, rem = (0.0, 0.01) if ev == "OPENED" else ((0.01, 0.01) if ev.startswith("TP1") or ev.startswith("TP2") else (0.01, 0.0))
    body = build_event(_read_src(), sym, digits, ev, direction, entry, atr, 1.25, closed, rem, note)
    r = client.post("/trade-event", content=body.encode("utf-8"), headers={"Content-Type": "application/json"})
    assert r.status_code == 200, (r.status_code, r.text, body)
    assert r.json()["event_type"] == ev
    assert env["sent"] and sym in env["sent"][-1]


def test_daily_target_close_event_text_reaches_telegram(client, env) -> None:
    body = build_event(_read_src(), "AUDJPY", 3, "CLOSED", "BUY", 98.0, 0.132, 3.40, 0.01, 0.0,
                       "EA tomonidan yopildi (Juma / kunlik chegara / qo'lda) | Jami natija: 5.12$")
    client.post("/trade-event", content=body.encode(), headers={"Content-Type": "application/json"})
    assert "kunlik chegara" in env["sent"][0]


# ---------- oltin profili <-> AI ko'rsatmasi (v2.4.0) ----------
def gold_profile_sl_atr(src: str) -> float:
    """SR_ResolveProfile ning oltin tarmog'idagi SL ko'paytuvchisi (.mq5 dan o'qiladi)."""
    body = src[src.index("void SR_ResolveProfile("):]
    body = body[: body.index("\n  }")]
    return float(re.search(r"slAtr\s*=\s*([0-9.]+)\s*;", body).group(1))


def test_gold_profile_sl_is_inside_range_told_to_ai(client, env) -> None:
    """Oltin profili SL ni ATR ning 3.5 baravari qiladi. AI ko'rsatmasi shu qiymatni 'juda keng' demasligi shart."""
    src = _read_src()
    if "void SR_ResolveProfile(" not in src:
        pytest.skip("MultiPairPro.mq5 da SR_ResolveProfile yo'q (eski versiya, oltin profili v1.03 dan). v1.04 faylni qo'ying.")
    sl_mult = gold_profile_sl_atr(src)
    assert sl_mult >= 3.0, "profil o'zgargan bo'lsa ham test mantiqi saqlansin"
    install_provider(env, "groq", reply='{"decision":"approve","risk_percent":1.0,"confidence":75,"reason":"ok"}')
    body = build_evaluate(src, "XAUUSD", 2, 0.01, 35, 15.0, 3600.00, "BUY", sl_mult=sl_mult)
    r = client.post("/evaluate", content=body.encode(), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and env["calls"], r.text
    _, system_prompt, user_prompt, _ = env["calls"][0]
    m = re.search(r"ATR ning (\d+(?:\.\d+)?)-(\d+(?:\.\d+)?) oralig'ida", system_prompt)
    assert m, "ko'rsatmada SL oralig'i topilmadi"
    lo, hi = float(m.group(1)), float(m.group(2))
    shown = float(re.search(r"SL masofasi: (\d+\.\d+) ATR", user_prompt).group(1))
    assert shown == pytest.approx(sl_mult, abs=0.01)
    assert lo <= shown <= hi, f"AI ga SL {shown} ATR ko'rsatiladi, lekin ko'rsatma {lo}-{hi} ni 'mantiqiy' deydi"
