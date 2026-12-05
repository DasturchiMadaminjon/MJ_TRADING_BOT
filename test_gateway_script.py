"""
GatewayTest.mq5 (MT5 sinov skripti) <-> ai_gateway.py shartnoma (contract) testi.

Skript yuboradigan JSON shablonlari va endpoint yo'llari .mq5 fayldan O'ZIDAN ajratib olinadi. Skript yoki gateway
o'zgarib, bir-biriga mos kelmay qolsa, bu test yiqiladi. Tarmoqsiz, Telegram'ga xabar yubormaydi.

Ishga tushirish:
    pytest test_gateway_script.py -v
Skript fayli (GatewayTest.mq5) shu papkada bo'lmasa testlar O'TKAZIB YUBORILADI (xato emas). Boshqa joyda bo'lsa:
    $env:CONN_MQ5="D:\\yo'l\\GatewayTest.mq5"
"""
import os
import re
from typing import List, Set, Tuple

import pytest

try:                                   # asosiy test fayli ikki nomdan biri bilan turishi mumkin
    from test_gateway import env, client, install_provider  # noqa: F401  (fixture'lar)
except ImportError:
    from test_ai_gateway import env, client, install_provider  # noqa: F401
from test_mpp_integration import CORE_KEYS, dts, extract_format, mql_extract_string, payload_keys

_HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.getenv("CONN_MQ5") or os.path.join(_HERE, "GatewayTest.mq5")
MPP_PATH = os.getenv("MPP_MQ5") or os.path.join(_HERE, "MultiPairPro.mq5")

TEST_TF = "TEST-H1"          # skript Telegram'da haqiqiy signaldan ajratib turish uchun shu belgini qo'yadi

# (instrument, digits, point, spread_points, atr, entry)
SYMBOLS: List[Tuple[str, int, float, int, float, float]] = [
    ("EURUSD", 5, 0.00001, 16, 0.00115, 1.10000),
    ("USDJPY", 3, 0.001, 16, 0.106, 150.000),
    ("XAUUSD", 2, 0.01, 35, 15.0, 3600.00),
    ("XRPUSD", 5, 0.00001, 150, 0.0120, 0.82000),     # kripto: point yuborilmasa gateway 0.01 deb taxmin qiladi
]


@pytest.fixture()
def src() -> str:
    if not os.path.exists(SCRIPT_PATH):
        pytest.skip(f"skript fayli topilmadi: {SCRIPT_PATH} (GatewayTest.mq5 ni shu papkaga qo'ying yoki CONN_MQ5 ni bering)")
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        return f.read()


# ---------- skript shablonlaridan so'rov tanasini yasash ----------
def build_script_evaluate(src: str, sym: str, digits: int, point: float, spread_pts: int, atr: float, entry: float,
                          direction: str = "SELL") -> str:
    """Skriptning HAQIQIY shabloni bo'yicha /evaluate tanasi. Maydonlar kalit bo'yicha to'ldiriladi."""
    fmt_candle = extract_format(src, "bool CollectSample(", "candles += StringFormat(")
    candles = "[" + ",".join(
        fmt_candle % (dts(entry + 0.5 * atr, digits), dts(entry + atr, digits),
                      dts(entry - 0.2 * atr, digits), dts(entry, digits))
        for _ in range(5)) + "]"
    sign = 1 if direction == "BUY" else -1
    sl = entry - sign * 1.5 * atr
    values = {
        "symbol": sym, "timeframe": TEST_TF, "direction": direction,
        "entry_price": dts(entry, digits), "sl_price": dts(sl, digits),
        "tp1_price": dts(entry + sign * 1.5 * atr, digits), "tp3_price": dts(entry + sign * 3.75 * atr, digits),
        "ema_fast": dts(entry * 0.999, digits), "ema_slow": dts(entry * 1.001, digits),
        "rsi": 45.0, "atr": dts(atr, digits), "spread_points": spread_pts,
        "point": f"{point:.8f}", "spread_atr_pct": spread_pts * point / atr * 100.0,
        "balance": 78.0, "equity": 78.0, "open_positions": 0, "recent_candles": candles,
    }
    fmt = extract_format(src, "string BuildEvaluatePayload(")
    keys = payload_keys(fmt)
    unknown = [k for k in keys if k not in values]
    assert not unknown, f"skript yangi maydon yuboradi: {unknown} - testga qo'shing va gateway qabul qilishini tekshiring"
    missing = [k for k in CORE_KEYS if k not in keys]
    assert not missing, f"skript gateway talab qiladigan maydonni yubormaydi: {missing}"
    return fmt % tuple(values[k] for k in keys)


def build_script_event(src: str, sym: str, digits: int, direction: str, entry: float, atr: float) -> str:
    values = {
        "symbol": sym, "timeframe": TEST_TF, "direction": direction, "ticket": 0,
        "entry_price": dts(entry, digits), "event_price": dts(entry, digits), "new_sl": dts(entry - atr, digits),
        "closed_lots": 0.0, "remaining_lots": 0.0, "profit_usd": 0.0, "balance": 78.0, "equity": 78.0,
    }
    fmt = extract_format(src, "string BuildEventPayload(")
    keys = payload_keys(fmt)
    unknown = [k for k in keys if k not in values]
    assert not unknown, f"skript hodisaga yangi maydon qo'shgan: {unknown}"
    return fmt % tuple(values[k] for k in keys)


def mql_extract_array(js: str, key: str) -> str:
    """GatewayTest.mq5 dagi ExtractJsonArray ning nusxasi: "key":[ ... ] orasidagi matn."""
    pattern = '"' + key + '":['
    pos = js.find(pattern)
    if pos < 0:
        return ""
    pos += len(pattern)
    end = js.find("]", pos)
    if end < 0:
        return ""
    return js[pos:end]


# ---------- fayl va tuzilma ----------
def test_script_file_is_ascii_only(src: str) -> None:
    """MetaEditor kodirovka bilan muammo chiqarmasligi uchun faqat ASCII."""
    bad = sorted({ch for ch in src if ord(ch) > 127})
    assert not bad, f"ASCII bo'lmagan belgilar: {bad}"


def test_script_is_a_script_with_onstart(src: str) -> None:
    assert re.search(r"^void\s+OnStart\s*\(\s*\)", src, re.M), "skriptda OnStart() yo'q"
    assert "OnTick" not in src and "OnInit" not in src


def test_script_endpoints_and_methods_match_gateway_routes(client, src: str) -> None:
    used: Set[Tuple[str, str]] = set(re.findall(r'Http\("(GET|POST)",\s*base \+ "(/[a-z-]+)"', src))
    assert used == {("GET", "/health"), ("POST", "/evaluate"), ("POST", "/trade-event"), ("POST", "/test-telegram")}
    routes = {(m, r.path) for r in client.app.routes for m in getattr(r, "methods", set())}
    for method, path in used:
        assert (method, path) in routes, f"gateway da {method} {path} yo'q"


def test_script_explains_the_common_webrequest_errors(src: str) -> None:
    for code in (4014, 5200, 5201, 5202):
        assert f"case {code}:" in src, f"{code} xatosi tushuntirilmagan"
    assert "Allow WebRequest" in src, "4014 uchun MT5 sozlamasi yo'li ko'rsatilmagan"


def test_script_default_timeout_equals_robot_default(src: str) -> None:
    """Sinov robot bilan bir xil kutish vaqtida bo'lsin: sinovda vaqt tugasa, robotda ham tugaydi."""
    if not os.path.exists(MPP_PATH):
        pytest.skip("MultiPairPro.mq5 topilmadi")
    with open(MPP_PATH, encoding="utf-8") as f:
        mpp = f.read()
    robot = re.search(r"input\s+int\s+InpAiTimeoutMs\s*=\s*(\d+)", mpp)
    script = re.search(r"input\s+int\s+InpTimeoutMs\s*=\s*(\d+)", src)
    assert robot and script
    assert robot.group(1) == script.group(1)


# ---------- gateway skript so'rovini qabul qiladimi ----------
@pytest.mark.parametrize("sym,digits,point,spr,atr,entry", SYMBOLS)
@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_script_evaluate_payload_accepted_and_marked_as_test(client, env, src, sym, digits, point, spr, atr,
                                                             entry, direction) -> None:
    install_provider(env, "groq", reply='{"decision":"approve","risk_percent":1.2,"confidence":78,"reason":"Sinov"}')
    body = build_script_evaluate(src, sym, digits, point, spr, atr, entry, direction)
    r = client.post("/evaluate", content=body.encode("utf-8"), headers={"Content-Type": "application/json"})
    assert r.status_code == 200, (r.status_code, r.text, body)

    assert mql_extract_string(r.text, "decision").strip().upper() == "APPROVE"
    assert mql_extract_string(r.text, "provider_used") == "groq"
    assert len(env["calls"]) == 1, "AI haqiqatan chaqirilishi kerak (qoida bilan rad etilmasligi kerak)"
    # Telegram'dagi xabar haqiqiy signaldan ajralib turadi
    assert env["sent"] and sym in env["sent"][-1] and TEST_TF in env["sent"][-1]


def test_script_event_payload_accepted_and_marked_as_test(client, env, src) -> None:
    body = build_script_event(src, "EURUSD", 5, "SELL", 1.10000, 0.00115)
    r = client.post("/trade-event", content=body.encode("utf-8"), headers={"Content-Type": "application/json"})
    assert r.status_code == 200, (r.status_code, r.text, body)
    assert mql_extract_string(r.text, "ok") == "true"
    assert mql_extract_string(r.text, "event_type") == "OPENED"
    assert env["sent"] and TEST_TF in env["sent"][-1]


def test_script_marks_both_requests_with_the_test_timeframe_label(src: str) -> None:
    """Telegramdagi sinov xabari haqiqiy signal bilan adashmasligi uchun ikkala so'rov ham TEST- belgisini oladi."""
    assert re.search(r'string TestTimeframe\(\).*?return "TEST-" \+ t;', src, re.S), "TestTimeframe() 'TEST-' qaytarmaydi"
    assert TEST_TF.startswith("TEST-")
    for fn in ("string BuildEvaluatePayload(", "string BuildEventPayload("):
        body = src[src.index(fn):]
        body = body[:body.index("return payload;")]
        assert re.search(r"\n\s*s\.sym,\s*TestTimeframe\(\),", body), f"{fn} timeframe sifatida TestTimeframe() yubormaydi"


def test_script_sends_point_and_spread_atr_pct_like_the_v104_robot(src: str) -> None:
    """Bularsiz gateway kripto/oltin spredini taxmin qiladi: sinov robotning haqiqiy so'roviga o'xshamay qoladi."""
    keys = payload_keys(extract_format(src, "string BuildEvaluatePayload("))
    for k in ("point", "spread_atr_pct"):
        assert k in keys, f"skript {k} yubormaydi"


def test_script_event_note_says_it_is_not_a_real_trade(src: str) -> None:
    fmt = extract_format(src, "string BuildEventPayload(")
    assert re.search(r'"note":"[^"]*sinov[^"]*"', fmt), "hodisa izohi bu haqiqiy bitim emasligini aytishi shart"


# ---------- skript javobni to'g'ri o'qiydimi ----------
def test_script_reads_health_response_like_gateway_sends_it(client, env, src: str) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert mql_extract_string(r.text, "status") == "online"
    assert mql_extract_string(r.text, "version") != ""
    assert mql_extract_string(r.text, "telegram_enabled") in ("true", "false")
    providers = mql_extract_array(r.text, "active_ai_providers")
    assert '"groq"' in providers and '"gemini"' in providers
    for key in ("status", "version", "telegram_enabled"):          # skript aynan shu kalitlarni o'qiydi
        assert f'"{key}"' in src
    assert "active_ai_providers" in src


def test_script_reads_test_telegram_response(client, env, src: str) -> None:
    r = client.post("/test-telegram", content=b"{}", headers={"Content-Type": "application/json"})
    assert r.status_code == 200
    assert mql_extract_string(r.text, "ok") == "true"
    assert len(env["sent"]) == 1


# ---------- nazorat (mutatsiya) testlari: sinov o'zi ham to'g'ri yiqilishi kerak ----------
def test_build_fails_loudly_when_script_sends_unknown_field(src: str) -> None:
    broken = src.replace('\\"atr\\":%s', '\\"atr_x\\":%s', 1)
    assert broken != src
    with pytest.raises(AssertionError, match="yangi maydon"):
        build_script_evaluate(broken, "EURUSD", 5, 0.00001, 16, 0.00115, 1.1)


def test_build_fails_loudly_when_script_drops_a_core_field(src: str) -> None:
    broken = src.replace('\\"open_positions\\":%d,', "", 1)
    assert broken != src
    with pytest.raises(AssertionError):
        build_script_evaluate(broken, "EURUSD", 5, 0.00001, 16, 0.00115, 1.1)


def test_mql_extract_array_mirror_basics() -> None:
    assert mql_extract_array('{"a":["x","y"],"b":1}', "a") == '"x","y"'
    assert mql_extract_array('{"a":[],"b":1}', "a") == ""
    assert mql_extract_array('{"b":1}', "a") == ""
