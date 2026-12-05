"""
ai_gateway.py testlari.

Standart ishga tushirish (tarmoqsiz, Telegram'ga xabar yubormaydi):
    pytest test_gateway.py -v

Jonli testlar (haqiqiy AI va Telegram, .env kerak):
    set RUN_LIVE_TESTS=1        (Windows PowerShell: $env:RUN_LIVE_TESTS="1")
    pytest test_gateway.py -v -k live
"""
import asyncio
import json
import os
import stat
import sys
import time
from typing import Any, Dict, Generator, List

import httpx
import pytest
from fastapi.testclient import TestClient

import ai_gateway as ag


REAL_FIND_CLI = ag.find_claude_cli_path   # env fixture uni almashtiradi; CLI testlari asl funksiyani tiklaydi
LIVE = os.getenv("RUN_LIVE_TESTS") == "1"
REAL_ASYNC_CLIENT = httpx.AsyncClient          # import vaqtida, hech qanday patchdan oldin

FAKE_GEMINI_KEY = "AIzaSyFAKEKEY1234567890"


def forex_payload(**over: Any) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "symbol": "EURUSD",
        "timeframe": "H1",
        "direction": "SELL",
        "entry_price": 1.10000,
        "sl_price": 1.10150,
        "tp1_price": 1.09850,
        "tp3_price": 1.09625,
        "ema_fast": 1.0990,
        "ema_slow": 1.1030,
        "rsi": 45.0,
        "atr": 0.0010,
        "spread_points": 12,
        "balance": 78.0,
        "equity": 78.0,
        "open_positions": 0,
        "recent_candles": [{"o": 1.1005, "h": 1.1008, "l": 1.0998, "c": 1.1000}],
    }
    payload.update(over)
    return payload


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> Dict[str, Any]:
    """Har bir test uchun toza muhit: kalitlar, log papkasi va soxta Telegram."""
    sent: List[str] = []

    async def fake_telegram(text: str) -> bool:
        sent.append(text)
        return True

    monkeypatch.setattr(ag, "BASE_DIR", tmp_path)
    monkeypatch.setattr(ag, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(ag, "send_telegram_message", fake_telegram)
    monkeypatch.delenv("CLAUDE_CLI_PATH", raising=False)
    monkeypatch.setattr(ag, "find_claude_cli_path", lambda: "")
    monkeypatch.setattr(ag, "GROQ_API_KEY", "gsk_FAKEGROQKEY123456")
    monkeypatch.setattr(ag, "GEMINI_API_KEY", FAKE_GEMINI_KEY)
    monkeypatch.setattr(ag, "OPENROUTER_API_KEY", "")
    monkeypatch.setattr(ag, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(ag, "PRIORITY_LIST", ["groq", "gemini"])
    monkeypatch.setattr(ag, "BUDGET_SEC", 5.0)
    monkeypatch.setattr(ag, "MIN_PROVIDER_WINDOW", 0.2)
    monkeypatch.setattr(ag, "MIN_APPROVE_CONFIDENCE", 55)
    monkeypatch.setattr(ag, "MAX_SPREAD_ATR_PCT", 30.0)
    monkeypatch.setattr(ag, "NO_AI_DECISION", "REJECT")
    monkeypatch.setattr(ag, "_provider_cooldown", {})
    return {"sent": sent, "calls": [], "mp": monkeypatch}


@pytest.fixture()
def client(env) -> Generator[TestClient, None, None]:
    with TestClient(ag.app) as c:
        yield c


def install_provider(env: Dict[str, Any], name: str, reply: Any = None, exc: Exception = None, delay: float = 0.0) -> None:
    async def fake(system_prompt: str, user_prompt: str, timeout: float) -> str:
        env["calls"].append((name, system_prompt, user_prompt, timeout))
        if delay:
            await asyncio.sleep(delay)
        if exc:
            raise exc
        return reply

    env["mp"].setitem(ag.PROVIDER_CALLERS, name, fake)


# ---------- sof funksiyalar ----------
@pytest.mark.parametrize(
    "symbol,expected",
    [
        ("EURUSD", "FOREX"),
        ("EURUSDm", "FOREX"),
        ("GBPJPY", "FOREX_JPY"),
        ("USDJPY.a", "FOREX_JPY"),
        ("CHFSGD", "FOREX"),
        ("XAUUSD", "GOLD"),
        ("GOLD", "GOLD"),
        ("SOLUSD", "CRYPTO"),
        ("BTCUSD", "CRYPTO"),
        ("US30", "OTHER"),
    ],
)
def test_classify_symbol(symbol: str, expected: str) -> None:
    assert ag.classify_symbol(symbol) == expected


def test_redact_removes_keys_and_urls(env) -> None:
    text = f"Client error for url 'https://x/y:generateContent?key={FAKE_GEMINI_KEY}' and {ag.GROQ_API_KEY}"
    out = ag.redact(text)
    assert FAKE_GEMINI_KEY not in out
    assert ag.GROQ_API_KEY not in out
    assert "***" in out


def test_extract_json_object_variants() -> None:
    assert ag.extract_json_object('{"decision": "APPROVE"}')["decision"] == "APPROVE"
    fenced = 'Mana:\n```json\n{"decision": "REJECT", "risk_percent": 0.3}\n```'
    assert ag.extract_json_object(fenced)["risk_percent"] == 0.3
    assert ag.extract_json_object('Javob: {"decision":"APPROVE"} tugadi')["decision"] == "APPROVE"


def test_number_parsing_tolerates_text() -> None:
    assert ag._to_int("85%", 0) == 85
    assert ag._to_float("0,8", 0.0) == 0.8
    assert ag._to_float(None, 0.5) == 0.5
    assert ag._to_int("yo'q", 70) == 70


def test_metrics_forex_and_gold() -> None:
    sig = ag.TradeSignalRequest(**forex_payload())
    m = ag.compute_metrics(sig)
    assert m["kind"] == "FOREX"
    assert m["spread_atr_pct"] == pytest.approx(12 * 0.00001 / 0.0010 * 100)
    assert m["sl_atr"] == pytest.approx(1.5)
    assert m["rr_tp3"] == pytest.approx(2.5)

    gold = ag.TradeSignalRequest(
        **forex_payload(symbol="XAUUSD", entry_price=4200.5, sl_price=4212.0, tp1_price=4185.0,
                        tp3_price=4160.0, atr=6.2, spread_points=25)
    )
    gm = ag.compute_metrics(gold)
    assert gm["kind"] == "GOLD"
    assert gm["spread_atr_pct"] == pytest.approx(25 * 0.01 / 6.2 * 100)


def test_robot_spread_atr_value_has_priority() -> None:
    sig = ag.TradeSignalRequest(**forex_payload(spread_atr_pct=12.5, point=0.00001))
    assert ag.compute_metrics(sig)["spread_atr_pct"] == 12.5


def test_system_prompt_is_instrument_specific() -> None:
    forex = ag.build_system_prompt("FOREX")
    gold = ag.build_system_prompt("GOLD")
    assert "10-30 punkt" in forex and "XAUUSD" not in forex.split("INSTRUMENT:")[1].split("\n")[0]
    assert "$0.01" in gold
    assert "APPROVE" in forex and "JSON" in forex


# ---------- /health ----------
def test_health_does_not_leak_secrets(client: TestClient, env) -> None:
    env["mp"].setattr(ag, "TELEGRAM_CHAT_ID", "7295947374")
    data = client.get("/health").json()
    assert data["status"] == "online"
    assert data["telegram_chat_id"] == "***7374"
    assert FAKE_GEMINI_KEY not in str(data)
    assert data["active_ai_providers"] == ["groq", "gemini"]


# ---------- /evaluate ----------
def test_evaluate_approve_clamps_risk_and_queues_telegram(client: TestClient, env) -> None:
    install_provider(
        env, "groq",
        reply='```json\n{"decision": "approve", "risk_percent": 9, "confidence": "82%", "reason": "Trend mos <b>"}\n```',
    )
    resp = client.post("/evaluate", json=forex_payload())
    assert resp.status_code == 200
    r = resp.json()
    assert r["decision"] == "APPROVE"
    assert r["risk_percent"] == ag.MAX_ALLOWED_RISK
    assert r["confidence"] == 82
    assert r["provider_used"] == "groq"
    assert len(env["sent"]) == 1
    msg = env["sent"][0]
    assert "Qaror: <b>APPROVE</b>" in msg and "EURUSD" in msg
    assert "<b>" not in msg.split("Izoh:")[1]          # AI izohidagi HTML ekranlangan
    assert "FOREX" not in env["calls"][0][2]            # user prompt'ga ichki teg tushmagan
    assert "Spred/ATR" in env["calls"][0][2]


def test_low_confidence_approve_becomes_reject(client: TestClient, env) -> None:
    install_provider(env, "groq", reply='{"decision":"APPROVE","risk_percent":1,"confidence":40,"reason":"zaif"}')
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["decision"] == "REJECT"
    assert "Past ishonch" in r["reason"]


def test_rule_guard_blocks_wide_spread_without_calling_ai(client: TestClient, env) -> None:
    install_provider(env, "groq", reply='{"decision":"APPROVE","risk_percent":1,"confidence":90,"reason":"x"}')
    r = client.post("/evaluate", json=forex_payload(spread_points=60)).json()   # 60*0.00001/0.0010 = 60%
    assert r["decision"] == "REJECT"
    assert r["provider_used"] == "rules"
    assert env["calls"] == []
    assert len(env["sent"]) == 1


@pytest.mark.parametrize(
    "over",
    [
        {"sl_price": 1.0990},                      # SELL uchun SL entry dan past
        {"tp3_price": 1.1020},                     # SELL uchun TP entry dan yuqori
        {"atr": 0.0},
    ],
)
def test_rule_guard_rejects_bad_geometry(client: TestClient, env, over: Dict[str, Any]) -> None:
    install_provider(env, "groq", reply='{"decision":"APPROVE","confidence":90}')
    r = client.post("/evaluate", json=forex_payload(**over)).json()
    assert r["decision"] == "REJECT" and r["provider_used"] == "rules"
    assert env["calls"] == []


def test_invalid_direction_is_422(client: TestClient) -> None:
    assert client.post("/evaluate", json=forex_payload(direction="HOLD")).status_code == 422


def test_fallback_to_next_provider_and_key_never_leaks(client: TestClient, env) -> None:
    install_provider(env, "groq", exc=RuntimeError(f"Client error url=...?key={FAKE_GEMINI_KEY}"))
    install_provider(env, "gemini", reply='{"decision":"APPROVE","risk_percent":0.8,"confidence":70,"reason":"ok"}')
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["provider_used"] == "gemini" and r["decision"] == "APPROVE"
    assert [c[0] for c in env["calls"]] == ["groq", "gemini"]


def test_all_providers_fail_is_reject_and_redacted(client: TestClient, env) -> None:
    install_provider(env, "groq", exc=RuntimeError("boom"))
    install_provider(env, "gemini", exc=RuntimeError(f"HTTP 400 for url 'https://g/x?key={FAKE_GEMINI_KEY}'"))
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["decision"] == "REJECT" and r["provider_used"] == "error_fallback"
    assert FAKE_GEMINI_KEY not in r["reason"]
    assert all(FAKE_GEMINI_KEY not in m for m in env["sent"])


def test_total_time_budget_is_enforced(client: TestClient, env) -> None:
    env["mp"].setattr(ag, "BUDGET_SEC", 1.0)
    install_provider(env, "groq", reply="{}", delay=3.0)
    install_provider(env, "gemini", reply="{}", delay=3.0)
    t0 = time.monotonic()
    r = client.post("/evaluate", json=forex_payload()).json()
    elapsed = time.monotonic() - t0
    assert r["decision"] == "REJECT" and r["provider_used"] == "error_fallback"
    assert elapsed < 2.5, f"byudjet buzildi: {elapsed:.2f}s"


def test_no_keys_fails_closed_by_default(client: TestClient, env) -> None:
    env["mp"].setattr(ag, "GROQ_API_KEY", "")
    env["mp"].setattr(ag, "GEMINI_API_KEY", "")
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["decision"] == "REJECT" and r["provider_used"] == "none_fallback"


def test_no_keys_can_be_set_to_approve(client: TestClient, env) -> None:
    env["mp"].setattr(ag, "GROQ_API_KEY", "")
    env["mp"].setattr(ag, "GEMINI_API_KEY", "")
    env["mp"].setattr(ag, "NO_AI_DECISION", "APPROVE")
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["decision"] == "APPROVE" and r["risk_percent"] == ag.NO_AI_RISK


def test_evaluation_is_logged_as_jsonl(client: TestClient, env, tmp_path) -> None:
    install_provider(env, "groq", reply='{"decision":"REJECT","risk_percent":0.3,"confidence":60,"reason":"x"}')
    client.post("/evaluate", json=forex_payload())
    lines = (tmp_path / "trade_ai_logs.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 and '"signal_evaluation"' in lines[0]


# ---------- /trade-event ----------
def event_payload(**over: Any) -> Dict[str, Any]:
    payload = {
        "symbol": "EURUSD", "timeframe": "H1", "event_type": "TP1_PARTIAL", "direction": "SELL",
        "ticket": 123456, "entry_price": 1.1, "event_price": 1.0985, "new_sl": 1.1,
        "closed_lots": 0.01, "remaining_lots": 0.01, "profit_usd": 1.55,
        "balance": 79.5, "equity": 79.5, "note": "TEST <script>",
    }
    payload.update(over)
    return payload


def test_trade_event_returns_immediately_and_queues(client: TestClient, env) -> None:
    r = client.post("/trade-event", json=event_payload())
    assert r.status_code == 200
    assert r.json() == {"ok": True, "queued": True, "event_type": "TP1_PARTIAL"}
    msg = env["sent"][0]
    assert "TP1 URILDI" in msg and "Yangi SL" in msg and "Qoldi" in msg
    assert "<script>" not in msg                         # HTML ekranlangan


@pytest.mark.parametrize("ev", ["TP3_CLOSED", "SL_HIT", "CLOSED"])
def test_closed_events_have_no_new_sl_line(client: TestClient, env, ev: str) -> None:
    client.post("/trade-event", json=event_payload(event_type=ev, remaining_lots=0.0))
    msg = env["sent"][0]
    assert "Yangi SL" not in msg
    assert "Yopilish narxi" in msg
    assert "Qoldi" not in msg


def test_opened_event_shows_volume(client: TestClient, env) -> None:
    client.post("/trade-event", json=event_payload(event_type="OPENED", closed_lots=0.0, remaining_lots=0.02,
                                                   profit_usd=0.0))
    msg = env["sent"][0]
    assert "YANGI BITIM OCHILDI" in msg and "Hajm: <b>0.02 lot</b>" in msg
    assert "Natija" not in msg and "Yopildi" not in msg


def test_unknown_event_type_gets_generic_header(client: TestClient, env) -> None:
    client.post("/trade-event", json=event_payload(event_type="weird"))
    assert "BITIM HOLATI (WEIRD)" in env["sent"][0]


# ---------- Telegram yuboruvchi ----------
def test_telegram_sender_redacts_token_in_errors(env) -> None:
    env["mp"].undo()                                    # haqiqiy send_telegram_message ni tiklash
    import httpx
    ag.TELEGRAM_BOT_TOKEN = "123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ"
    ag.TELEGRAM_CHAT_ID = "1"

    class Boom(httpx.AsyncClient):
        async def post(self, *a: Any, **k: Any):
            raise httpx.ConnectError(f"fail https://api.telegram.org/bot{ag.TELEGRAM_BOT_TOKEN}/sendMessage")

    orig = httpx.AsyncClient
    httpx.AsyncClient = Boom                            # type: ignore[misc]
    try:
        assert asyncio.run(ag.send_telegram_message("x")) is False
    finally:
        httpx.AsyncClient = orig                        # type: ignore[misc]
        ag.TELEGRAM_BOT_TOKEN = ""
        ag.TELEGRAM_CHAT_ID = ""


# ---------- v2.4.0: model nomlari, SL oralig'i, yo'llar ----------
# Provayder tomonidan o'chirilgan yoki o'chirilishi e'lon qilingan nomlar (default bo'lib qolmasligi shart)
RETIRED = {"claude-sonnet-4-20250514", "gemini-2.5-flash", "gemini-2.0-flash"}


def mock_httpx(env: Dict[str, Any], reply: Dict[str, Any]) -> Dict[str, Any]:
    """httpx so'rovlarini tarmoqsiz ushlaydi: URL va tanani qaytaradi."""
    seen: Dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content or b"{}")
        return httpx.Response(200, json=reply)

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return REAL_ASYNC_CLIENT(*args, **kwargs)        # har doim HAQIQIY klass (ketma-ket chaqiruvlar uchun)

    env["mp"].setattr(httpx, "AsyncClient", factory)
    return seen


def clear_model_env(env: Dict[str, Any]) -> None:
    for name in ("GROQ_MODEL", "GEMINI_MODEL", "CLAUDE_MODEL", "OPENROUTER_MODEL"):
        env["mp"].delenv(name, raising=False)


def test_default_claude_model_is_not_retired(env) -> None:
    clear_model_env(env)
    env["mp"].setattr(ag, "ANTHROPIC_API_KEY", "sk-ant-FAKEKEY1234567")
    seen = mock_httpx(env, {"content": [{"text": "{}"}]})
    asyncio.run(ag.call_claude("sys", "usr", 3.0))
    assert seen["body"]["model"] == ag.DEFAULT_CLAUDE_MODEL
    assert seen["body"]["model"] not in RETIRED


def test_default_gemini_model_is_not_retired(env) -> None:
    clear_model_env(env)
    seen = mock_httpx(env, {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})
    asyncio.run(ag.call_gemini("sys", "usr", 3.0))
    model = seen["url"].split("/models/")[1].split(":")[0]
    assert model == ag.DEFAULT_GEMINI_MODEL
    assert model not in RETIRED


def test_models_can_be_overridden_from_env(env) -> None:
    clear_model_env(env)
    env["mp"].setenv("CLAUDE_MODEL", "claude-test-model")
    env["mp"].setenv("GEMINI_MODEL", "gemini-test-model")
    env["mp"].setattr(ag, "ANTHROPIC_API_KEY", "sk-ant-FAKEKEY1234567")
    seen = mock_httpx(env, {"content": [{"text": "{}"}]})
    asyncio.run(ag.call_claude("s", "u", 3.0))
    assert seen["body"]["model"] == "claude-test-model"
    seen = mock_httpx(env, {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})
    asyncio.run(ag.call_gemini("s", "u", 3.0))
    assert "/models/gemini-test-model:" in seen["url"]


def test_health_warns_about_retired_models(client: TestClient, env) -> None:
    clear_model_env(env)
    env["mp"].setenv("GEMINI_MODEL", "gemini-2.5-flash")
    data = client.get("/health").json()
    assert data["models"]["gemini"] == "gemini-2.5-flash"
    assert any("gemini-2.5-flash" in w for w in data["model_warnings"])


def test_health_has_no_warnings_with_default_models(client: TestClient, env) -> None:
    clear_model_env(env)
    data = client.get("/health").json()
    assert data["model_warnings"] == []
    assert set(data["models"]) == {"groq", "gemini"}          # faqat faol provayderlar


def test_sl_range_is_wider_for_volatile_instruments() -> None:
    assert ag.sl_atr_range("FOREX") == (0.8, 3.0)
    assert ag.sl_atr_range("FOREX_JPY") == (0.8, 3.0)
    for kind in ("GOLD", "METAL", "CRYPTO"):
        lo, hi = ag.sl_atr_range(kind)
        assert lo == 0.8 and hi >= 4.5
    assert "0.8-3.0" in ag.build_system_prompt("FOREX")
    assert "0.8-4.5" in ag.build_system_prompt("GOLD")


def test_root_redirects_to_docs_and_favicon_is_silent(client: TestClient) -> None:
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/docs"
    assert client.get("/favicon.ico").status_code == 204


def test_gateway_module_has_no_pytest_collectable_names() -> None:
    """ai_gateway.py ni PyCharm/pytest tasodifan test fayli deb ochsa ham, undan 'test_' funksiyasi chiqmasligi shart."""
    import inspect

    funcs = [n for n, f in vars(ag).items() if n.startswith("test_") and inspect.isroutine(f)]
    classes = [n for n, c in vars(ag).items() if n.startswith("Test") and inspect.isclass(c)]
    assert funcs == [] and classes == []


def test_telegram_check_endpoint_is_still_served(client: TestClient, env) -> None:
    r = client.post("/test-telegram")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "Gateway v" in env["sent"][0] and ag.app.version in env["sent"][0]


# ---------- v2.5: kalitsiz Claude CLI (OAuth) provayderi ----------
posix_only = pytest.mark.skipif(
    os.name == "nt", reason="soxta CLI jarayon testlari Linux/macOS da; Windows buyruqlari sof funksiyalar bilan sinaladi"
)


def make_fake_cli(tmp_path, body: str) -> str:
    """Soxta 'claude' (Python skripti): stdin ni o'qiydi, so'ng `body` ni bajaradi."""
    script = tmp_path / "claude"
    script.write_text(
        f"#!{sys.executable}\nimport os, sys, json, time\nargs = sys.argv[1:]\nprompt = sys.stdin.read()\n{body}\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


APPROVE_JSON = '{"decision":"APPROVE","risk_percent":1.0,"confidence":82,"reason":"cli ok"}'
RECORD = (
    'open(os.environ["FAKE_OUT"], "w").write(json.dumps({"args": args, "prompt": prompt, '
    '"has_key": "ANTHROPIC_API_KEY" in os.environ}))\n'
)
HANG = 'open(os.environ["FAKE_PID"], "w").write(str(os.getpid()))\ntime.sleep(30)\n'


def pid_alive(pid: int) -> bool:
    if os.path.exists("/proc/self"):
        try:
            with open(f"/proc/{pid}/stat") as f:
                return f.read().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
        except OSError:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def assert_child_dies(pid_file) -> None:
    pid = int(pid_file.read_text())
    deadline = time.monotonic() + 3.0
    while pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not pid_alive(pid), f"CLI jarayoni (pid {pid}) tirik qoldi"


def use_cli(env, tmp_path, body: str):
    env["mp"].setattr(ag, "find_claude_cli_path", REAL_FIND_CLI)
    env["mp"].setenv("CLAUDE_CLI_PATH", make_fake_cli(tmp_path, body))
    env["mp"].setenv("FAKE_OUT", str(tmp_path / "out.json"))
    env["mp"].setenv("FAKE_PID", str(tmp_path / "pid.txt"))
    env["mp"].delenv("CLAUDE_CLI_MODEL", raising=False)


def test_cli_command_construction_for_windows_and_posix() -> None:
    win = r"C:\Users\Asus\AppData\Roaming\npm\claude.cmd"
    assert ag._cli_command(win, []) == ("cmd.exe", ["/c", win, "-p"])
    assert ag._cli_command(r"C:\x\CLAUDE.BAT", ["--model", "m"]) == ("cmd.exe", ["/c", r"C:\x\CLAUDE.BAT", "-p", "--model", "m"])
    assert ag._cli_command("/usr/bin/claude", ["--model", "m"]) == ("/usr/bin/claude", ["-p", "--model", "m"])
    assert ag._cli_command(r"C:\x\claude.exe", []) == (r"C:\x\claude.exe", ["-p"])


def test_cli_model_args_default_and_override(env) -> None:
    env["mp"].delenv("CLAUDE_CLI_MODEL", raising=False)
    assert ag._cli_model_args() == []
    env["mp"].setenv("CLAUDE_CLI_MODEL", "oauth-default")
    assert ag._cli_model_args() == []
    env["mp"].setenv("CLAUDE_CLI_MODEL", "claude-haiku-5-5")
    assert ag._cli_model_args() == ["--model", "claude-haiku-5-5"]


def test_kill_command_takes_down_the_whole_process_tree_on_windows() -> None:
    assert ag._kill_command(1234) == ["taskkill", "/PID", "1234", "/T", "/F"]


def test_find_claude_cli_path_prefers_explicit_path_even_if_quoted(env, tmp_path) -> None:
    fake = tmp_path / "my_claude.exe"
    fake.write_text("x")
    env["mp"].setattr(ag, "find_claude_cli_path", REAL_FIND_CLI)
    env["mp"].setenv("CLAUDE_CLI_PATH", f'"{fake}"')
    assert ag.find_claude_cli_path() == str(fake)


def test_find_claude_cli_path_returns_empty_when_not_installed(env, tmp_path) -> None:
    mp = env["mp"]
    mp.setattr(ag, "find_claude_cli_path", REAL_FIND_CLI)
    mp.delenv("CLAUDE_CLI_PATH", raising=False)
    mp.setattr(ag.shutil, "which", lambda name: None)
    for var in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        mp.setenv(var, str(tmp_path))
    assert ag.find_claude_cli_path() == ""


def test_claude_cli_is_active_only_when_installed_and_listed(env) -> None:
    mp = env["mp"]
    mp.setattr(ag, "PRIORITY_LIST", ["groq", "claude_cli", "gemini"])
    mp.setattr(ag, "find_claude_cli_path", lambda: "")
    assert ag.get_active_providers() == ["groq", "gemini"]
    mp.setattr(ag, "find_claude_cli_path", lambda: "C:/x/claude.cmd")
    assert ag.get_active_providers() == ["groq", "claude_cli", "gemini"]


def test_health_reports_claude_cli(client: TestClient, env) -> None:
    env["mp"].setattr(ag, "PRIORITY_LIST", ["groq", "claude_cli"])
    env["mp"].setattr(ag, "find_claude_cli_path", lambda: "C:/x/claude.cmd")
    env["mp"].delenv("CLAUDE_CLI_MODEL", raising=False)
    data = client.get("/health").json()
    assert data["claude_cli_available"] is True
    assert data["models"]["claude_cli"] == "oauth-default"
    assert data["model_warnings"] == []


@posix_only
def test_cli_gets_prompt_on_stdin_and_returns_stdout(env, tmp_path) -> None:
    use_cli(env, tmp_path, RECORD + f"print({APPROVE_JSON!r})")
    out = asyncio.run(ag.call_claude_cli("SYS-PROMPT", "USER-PROMPT", 5.0))
    assert json.loads(out)["decision"] == "APPROVE"
    seen = json.loads((tmp_path / "out.json").read_text())
    assert seen["args"] == ["-p"]
    assert "SYS-PROMPT" in seen["prompt"] and "USER-PROMPT" in seen["prompt"]
    assert "=== MT5 SAVDO SIGNALI MA'LUMOTLARI ===" in seen["prompt"]


@posix_only
def test_cli_passes_model_flag_only_when_configured(env, tmp_path) -> None:
    use_cli(env, tmp_path, RECORD + f"print({APPROVE_JSON!r})")
    env["mp"].setenv("CLAUDE_CLI_MODEL", "claude-haiku-5-5")
    asyncio.run(ag.call_claude_cli("s", "u", 5.0))
    assert json.loads((tmp_path / "out.json").read_text())["args"] == ["-p", "--model", "claude-haiku-5-5"]


@posix_only
def test_cli_never_sees_the_api_key_so_it_uses_oauth(env, tmp_path) -> None:
    use_cli(env, tmp_path, RECORD + f"print({APPROVE_JSON!r})")
    env["mp"].setenv("ANTHROPIC_API_KEY", "sk-ant-PARENTKEY123456")
    asyncio.run(ag.call_claude_cli("s", "u", 5.0))
    assert json.loads((tmp_path / "out.json").read_text())["has_key"] is False


@posix_only
def test_cli_nonzero_exit_raises_with_redacted_message(env, tmp_path) -> None:
    use_cli(env, tmp_path, 'sys.stderr.write("auth failed sk-ant-SECRETKEY12345"); sys.exit(2)')
    env["mp"].setattr(ag, "ANTHROPIC_API_KEY", "sk-ant-SECRETKEY12345")
    with pytest.raises(RuntimeError) as exc:
        asyncio.run(ag.call_claude_cli("s", "u", 5.0))
    assert "auth failed" in str(exc.value) and "sk-ant-SECRETKEY12345" not in str(exc.value)


@posix_only
def test_cli_empty_output_is_an_error(env, tmp_path) -> None:
    use_cli(env, tmp_path, "pass")
    with pytest.raises(RuntimeError):
        asyncio.run(ag.call_claude_cli("s", "u", 5.0))


def test_cli_missing_binary_is_an_error(env) -> None:
    env["mp"].setattr(ag, "find_claude_cli_path", lambda: "")
    with pytest.raises(RuntimeError, match="topilmadi"):
        asyncio.run(ag.call_claude_cli("s", "u", 1.0))


@posix_only
def test_cli_timeout_kills_the_process(env, tmp_path) -> None:
    use_cli(env, tmp_path, HANG)
    t0 = time.monotonic()
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(ag.call_claude_cli("s", "u", 0.6))
    assert time.monotonic() - t0 < 3.0
    assert_child_dies(tmp_path / "pid.txt")


@posix_only
def test_cli_is_killed_when_the_outer_budget_cancels_it(env, tmp_path) -> None:
    use_cli(env, tmp_path, HANG)

    async def run() -> None:
        await asyncio.wait_for(ag.call_claude_cli("s", "u", 10.0), timeout=0.6)    # tashqi byudjet avval tugaydi

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(run())
    assert_child_dies(tmp_path / "pid.txt")


@posix_only
def test_evaluate_can_be_answered_by_claude_cli(client: TestClient, env, tmp_path) -> None:
    use_cli(env, tmp_path, f"print({APPROVE_JSON!r})")
    env["mp"].setattr(ag, "PRIORITY_LIST", ["claude_cli", "groq"])
    install_provider(env, "groq", reply='{"decision":"REJECT","risk_percent":0.3,"confidence":90,"reason":"groq"}')
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["provider_used"] == "claude_cli" and r["decision"] == "APPROVE"
    assert env["calls"] == []                                   # Groq chaqirilmagan
    assert "CLAUDE_CLI" in env["sent"][0]


@posix_only
def test_slow_cli_times_out_and_next_provider_answers(client: TestClient, env, tmp_path) -> None:
    use_cli(env, tmp_path, HANG)
    env["mp"].setattr(ag, "PRIORITY_LIST", ["claude_cli", "groq"])
    env["mp"].setattr(ag, "PROVIDER_TIMEOUT", 0.6)
    install_provider(env, "groq", reply='{"decision":"APPROVE","risk_percent":0.8,"confidence":70,"reason":"groq ok"}')
    t0 = time.monotonic()
    r = client.post("/evaluate", json=forex_payload()).json()
    assert r["provider_used"] == "groq" and r["decision"] == "APPROVE"
    assert time.monotonic() - t0 < 3.5
    assert_child_dies(tmp_path / "pid.txt")


GRANDCHILD = (
    'import subprocess\n'
    'g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])\n'
    'open(os.environ["FAKE_PID"], "w").write(str(os.getpid()))\n'
    'open(os.environ["FAKE_PID"] + ".child", "w").write(str(g.pid))\n'
    'time.sleep(30)\n'
)


@posix_only
def test_cli_timeout_also_kills_grandchild_processes(env, tmp_path) -> None:
    """Haqiqiy claude (node) bolalar ochadi: faqat asosiy jarayonni o'ldirish yetmaydi."""
    use_cli(env, tmp_path, GRANDCHILD)
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(ag.call_claude_cli("s", "u", 0.8))
    assert_child_dies(tmp_path / "pid.txt")
    assert_child_dies(tmp_path / "pid.txt.child")


def test_terminate_process_is_safe_when_process_already_finished() -> None:
    class Done:
        returncode = 0

    asyncio.run(ag._terminate_process(Done()))             # xato ko'tarmasligi kerak


def test_startup_warns_about_duplicate_env_keys(env, tmp_path, caplog) -> None:
    (tmp_path / ".env").write_text("CLAUDE_MODEL=claude-haiku-5-5\nCLAUDE_MODEL=claude-sonnet-4-20250514\n", encoding="utf-8")
    with caplog.at_level("WARNING", logger="GeminiAIGateway"):
        with TestClient(ag.app):
            pass
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "CLAUDE_MODEL" in text and "2 marta" in text


def test_startup_budget_warning_is_not_hidden_by_claude_cli(env, caplog) -> None:
    env["mp"].setattr(ag, "PRIORITY_LIST", ["claude_cli", "groq"])
    env["mp"].setattr(ag, "find_claude_cli_path", lambda: "C:/x/claude.cmd")
    env["mp"].setattr(ag, "BUDGET_SEC", 6.0)
    with caplog.at_level("WARNING", logger="GeminiAIGateway"):
        with TestClient(ag.app):
            pass
    assert any("AI_TOTAL_BUDGET_SEC" in r.getMessage() for r in caplog.records)


# ---------- .env dublikatlari (python-dotenv OXIRGI qiymatni oladi) ----------
def test_find_env_duplicates_reports_names_and_counts_never_values(tmp_path) -> None:
    p = tmp_path / ".env"
    p.write_text(
        "GROQ_API_KEY=gsk_SECRETVALUE123\n# GEMINI_MODEL=old-comment\nGEMINI_MODEL=gemini-2.5-flash\n"
        "GEMINI_MODEL=gemini-3.5-flash\nexport B=2\nB=3\nCLAUDE_MODEL=a\nclaude_model=lower\n\nC=1\n",
        encoding="utf-8",
    )
    dups = ag.find_env_duplicates(p)
    assert dups == {"GEMINI_MODEL": 2, "B": 2}                   # izoh qatori va kichik harfli boshqa nom sanalmaydi
    assert "gsk_SECRETVALUE123" not in str(dups)


def test_find_env_duplicates_missing_file_is_empty(tmp_path) -> None:
    assert ag.find_env_duplicates(tmp_path / "yoq.env") == {}


def test_health_warns_about_duplicate_env_keys(client: TestClient, env, tmp_path) -> None:
    (tmp_path / ".env").write_text("CLAUDE_MODEL=claude-haiku-5-5\nCLAUDE_MODEL=claude-sonnet-4-20250514\n", encoding="utf-8")
    data = client.get("/health").json()
    assert data["env_duplicates"] == {"CLAUDE_MODEL": 2}


# ---------- JONLI TESTLAR (RUN_LIVE_TESTS=1) ----------
@pytest.mark.skipif(not LIVE, reason="RUN_LIVE_TESTS=1 kerak")
def test_live_evaluate_gold_short() -> None:
    payload = {
        "symbol": "GOLD", "timeframe": "H1", "direction": "SELL",
        "entry_price": 3640.50, "sl_price": 3646.20, "tp1_price": 3631.95, "tp3_price": 3626.25,
        "ema_fast": 3644.10, "ema_slow": 3655.80, "rsi": 44.5, "atr": 19.2, "spread_points": 55,
        "balance": 699.28, "equity": 699.28, "open_positions": 0,
        "recent_candles": [
            {"o": 3644.0, "h": 3645.5, "l": 3642.0, "c": 3644.8},
            {"o": 3644.8, "h": 3645.1, "l": 3640.2, "c": 3640.5},
        ],
    }
    with TestClient(ag.app) as c:
        resp = c.post("/evaluate", json=payload)
    assert resp.status_code == 200
    result = resp.json()
    print("AI Qarori:", result)
    assert result["decision"] in ("APPROVE", "REJECT")
    assert 0.0 <= result["risk_percent"] <= ag.MAX_ALLOWED_RISK
    assert result["provider_used"]


@pytest.mark.skipif(not LIVE, reason="RUN_LIVE_TESTS=1 kerak")
def test_live_trade_event_tp1_partial() -> None:
    with TestClient(ag.app) as c:
        resp = c.post("/trade-event", json=event_payload(symbol="GOLD", note="[PYTEST SINOV] TP1"))
    assert resp.status_code == 200
    assert resp.json()["event_type"] == "TP1_PARTIAL"


# ---------- Provayder so'rovlari (tarmoqsiz, httpx MockTransport) ----------
def test_gemini_key_goes_in_header_not_url(env) -> None:
    import httpx

    seen: Dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        return httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": '{"decision":"REJECT"}'}]}}]}
        )

    real_client = httpx.AsyncClient

    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    env["mp"].setattr(httpx, "AsyncClient", factory)
    out = asyncio.run(ag.call_gemini("sys", "usr", 3.0))
    assert out == '{"decision":"REJECT"}'
    assert FAKE_GEMINI_KEY not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == FAKE_GEMINI_KEY
