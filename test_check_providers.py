"""check_providers.py testlari (tarmoqsiz, soxta provayderlar bilan)."""
import asyncio
import os
import stat
import sys

import pytest

import ai_gateway as ag
import check_providers as cp

FAKE_KEY = "AIzaSyFAKEKEY1234567890"


@pytest.fixture()
def keys(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(ag, "GROQ_API_KEY", "gsk_FAKEGROQKEY123456")
    monkeypatch.setattr(ag, "GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(ag, "OPENROUTER_API_KEY", "")
    monkeypatch.setattr(ag, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(ag, "PRIORITY_LIST", ["groq", "gemini"])
    monkeypatch.setattr(ag, "PROVIDER_TIMEOUT", 4.0)
    return monkeypatch


GOOD = '{"decision":"APPROVE","risk_percent":1.0,"confidence":80,"reason":"ok"}'


def test_ok_and_failure_are_reported_and_keys_never_leak(keys) -> None:
    async def good(s, u, t):
        return GOOD

    async def bad(s, u, t):
        raise RuntimeError(f"404 model not found url=https://x/y?key={FAKE_KEY}")

    keys.setitem(ag.PROVIDER_CALLERS, "groq", good)
    keys.setitem(ag.PROVIDER_CALLERS, "gemini", bad)
    res = asyncio.run(cp.run_check())
    assert [r["provider"] for r in res] == ["groq", "gemini"]
    assert res[0]["ok"] and res[0]["decision"] == "APPROVE" and res[0]["model"] == ag.model_for("groq")
    assert not res[1]["ok"] and "404" in res[1]["error"] and FAKE_KEY not in res[1]["error"]
    assert all(FAKE_KEY not in cp.format_result(r) for r in res)


def test_unparsable_reply_is_a_failure_not_a_crash(keys) -> None:
    async def junk(s, u, t):
        return "men JSON emasman"

    keys.setitem(ag.PROVIDER_CALLERS, "groq", junk)
    keys.setitem(ag.PROVIDER_CALLERS, "gemini", junk)
    res = asyncio.run(cp.run_check())
    assert all(not r["ok"] and r["error"] for r in res)


def test_slow_provider_is_flagged(keys) -> None:
    keys.setattr(ag, "PROVIDER_TIMEOUT", 0.05)

    async def slow(s, u, t):
        await asyncio.sleep(0.2)
        return GOOD

    keys.setitem(ag.PROVIDER_CALLERS, "groq", slow)
    res = asyncio.run(cp.run_check(["groq"]))
    assert res[0]["ok"] and res[0]["slow"] is True
    assert "SEKIN" in cp.format_result(res[0])


def test_no_keys_means_nothing_to_check(keys) -> None:
    keys.setattr(ag, "GROQ_API_KEY", "")
    keys.setattr(ag, "GEMINI_API_KEY", "")
    assert asyncio.run(cp.run_check()) == []


def test_retired_model_is_called_out(keys) -> None:
    keys.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    async def good(s, u, t):
        return GOOD

    keys.setitem(ag.PROVIDER_CALLERS, "gemini", good)
    res = asyncio.run(cp.run_check(["gemini"]))
    assert "ESKIRGAN" in cp.format_result(res[0])


@pytest.mark.skipif(os.name == "nt", reason="soxta CLI skripti Linux/macOS uchun")
def test_claude_cli_is_checked_through_the_real_call_path_and_flagged_slow(keys, tmp_path) -> None:
    """claude_cli kalitsiz: faol ro'yxatga CLI topilsa kiradi va haqiqiy call_claude_cli orqali sinaladi."""
    script = tmp_path / "claude"
    script.write_text(
        f"#!{sys.executable}\nimport sys, time\nsys.stdin.read()\ntime.sleep(0.4)\nprint({GOOD!r})\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    keys.setattr(ag, "GROQ_API_KEY", "")
    keys.setattr(ag, "GEMINI_API_KEY", "")
    keys.setattr(ag, "PRIORITY_LIST", ["claude_cli"])
    keys.setattr(ag, "PROVIDER_TIMEOUT", 0.1)
    keys.setenv("CLAUDE_CLI_PATH", str(script))
    keys.delenv("CLAUDE_CLI_MODEL", raising=False)
    res = asyncio.run(cp.run_check())
    assert [r["provider"] for r in res] == ["claude_cli"]
    assert res[0]["ok"] and res[0]["model"] == "oauth-default" and res[0]["slow"] is True
    assert "SEKIN" in cp.format_result(res[0])


def test_main_no_provider_message_mentions_claude_cli(keys, capsys) -> None:
    keys.setattr(ag, "GROQ_API_KEY", "")
    keys.setattr(ag, "GEMINI_API_KEY", "")
    assert cp.main([]) == 2
    assert "Claude CLI" in capsys.readouterr().out
