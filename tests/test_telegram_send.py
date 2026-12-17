"""TelegramNotifier.send va send_photo: bo'lish, fallback, qayta urinish."""

import asyncio
import copy
import json
import logging
import os
import re
import sys

import aiohttp
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils import telegram as tg  # noqa: E402
from utils.telegram_text import is_balanced, utf16_len  # noqa: E402

TOKEN = "TEST_TOKEN_123"


class FakeResp:
    def __init__(self, status=200, body="{}"):
        self.status, self._body = status, body

    async def text(self):
        return self._body

    async def json(self):
        return json.loads(self._body)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    closed = False

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kw):
        snap = dict(kw)
        if (
            "json" in snap
        ):  # send() shu dict'ni keyin o'zgartiradi; so'rov vaqtidagi nusxa kerak
            snap["json"] = copy.deepcopy(snap["json"])
        self.calls.append((url, snap))
        item = self.responses.pop(0) if self.responses else FakeResp(200)
        if isinstance(item, Exception):
            raise item
        return item


class FakeForm:
    def __init__(self):
        self.fields = {}

    def add_field(self, name, value, **kw):
        self.fields[name] = value


@pytest.fixture
def sleeps(monkeypatch):
    rec = []

    async def fake_sleep(sec=0, *a, **k):
        rec.append(sec)

    monkeypatch.setattr(tg.asyncio, "sleep", fake_sleep)
    return rec


def make(responses):
    n = tg.TelegramNotifier.__new__(tg.TelegramNotifier)
    n.token = TOKEN
    n.base = f"https://api.telegram.org/bot{TOKEN}"
    n.proxy = None
    n.admins = ["111"]
    n._session = FakeSession(responses)
    return n


def run(coro):
    return asyncio.run(coro)


def endpoint(call):
    return call[0].rsplit("/", 1)[1]


# ── time moduli ───────────────────────────────────────────────────────────────
def test_time_name_is_the_module_not_datetime_time():
    """Admin 'tarif qo'shish' f"p_{int(time.time())}" ishlatadi."""
    assert tg.time.time() > 1_000_000


# ── send() ────────────────────────────────────────────────────────────────────
def test_send_short_text_is_one_html_message(sleeps):
    n = make([FakeResp(200)])
    assert run(n.send("<b>Salom</b>")) is True
    ((url, kw),) = n._session.calls
    assert endpoint((url, kw)) == "sendMessage"
    assert kw["json"]["parse_mode"] == "HTML" and kw["json"]["text"] == "<b>Salom</b>"


def test_send_long_text_splits_into_valid_html_chunks_keyboard_on_first(
    sleeps,
):
    text = "<b>" + "\n".join(f"qator {i} <code>{i}</code>" for i in range(900)) + "</b>"
    n = make([])
    assert run(n.send(text, kb='{"k":1}')) is True
    calls = n._session.calls
    assert len(calls) >= 2
    for i, (_, kw) in enumerate(calls):
        chunk = kw["json"]["text"]
        assert utf16_len(chunk) <= 4096 and is_balanced(chunk)
        assert ("reply_markup" in kw["json"]) == (i == 0)


def test_send_retries_without_html_when_telegram_cannot_parse_entities(sleeps):
    bad = FakeResp(
        400,
        '{"ok":false,"description":"Bad Request: can\'t parse entities: '
        'Unsupported start tag"}',
    )
    n = make([bad, FakeResp(200)])
    assert run(n.send("Narx <b>1.0</b> & <i>buzuq")) is True
    first, second = n._session.calls
    assert first[1]["json"]["parse_mode"] == "HTML"
    assert "parse_mode" not in second[1]["json"]
    assert (
        "<" not in second[1]["json"]["text"] and "Narx 1.0" in second[1]["json"]["text"]
    )


def test_send_honours_retry_after_on_429(sleeps):
    limited = FakeResp(
        429, '{"ok":false,"error_code":429,"parameters":{"retry_after":2}}'
    )
    n = make([limited, FakeResp(200)])
    assert run(n.send("x")) is True
    assert len(n._session.calls) == 2 and max(sleeps) >= 2


def test_send_does_not_retry_forbidden(sleeps):
    n = make([FakeResp(403, '{"ok":false,"description":"Forbidden: bot was blocked"}')])
    assert run(n.send("x")) is False
    assert len(n._session.calls) == 1


def test_send_retries_gateway_errors(sleeps):
    n = make([FakeResp(502, "bad gateway"), FakeResp(200)])
    assert run(n.send("x")) is True
    assert len(n._session.calls) == 2


def test_send_reports_failure_when_a_later_chunk_fails(sleeps):
    text = "\n".join(f"qator {i} " + "x" * 40 for i in range(200))  # 2+ bo'lak
    n = make([FakeResp(200), FakeResp(403, "forbidden")])
    assert run(n.send(text)) is False


def test_send_never_prints_the_bot_token(sleeps, capsys):
    boom = RuntimeError(
        f"Cannot connect to https://api.telegram.org/bot{TOKEN}/sendMessage"
    )
    n = make([boom, boom, boom])
    assert run(n.send("x")) is False
    out = capsys.readouterr()
    assert TOKEN not in out.out + out.err


# ── send_photo() ──────────────────────────────────────────────────────────────
@pytest.fixture
def forms(monkeypatch):
    made = []

    def factory():
        f = FakeForm()
        made.append(f)
        return f

    monkeypatch.setattr(aiohttp, "FormData", factory)
    return made


def test_send_photo_short_caption_is_a_single_request(sleeps, forms):
    n = make([FakeResp(200)])
    assert run(n.send_photo(b"png", "<b>BTC</b>", kb='{"k":1}')) is True
    assert [endpoint(c) for c in n._session.calls] == ["sendPhoto"]
    assert (
        forms[0].fields["caption"] == "<b>BTC</b>"
        and forms[0].fields["reply_markup"] == '{"k":1}'
    )


def test_send_photo_long_caption_sends_the_rest_as_a_followup_message(sleeps, forms):
    text = "\n".join(f"<b>{i}</b> qator <code>{i * 3}</code>" for i in range(60))
    n = make([FakeResp(200), FakeResp(200)])
    assert run(n.send_photo(b"png", text, kb='{"k":1}')) is True
    kinds = [endpoint(c) for c in n._session.calls]
    assert kinds == ["sendPhoto", "sendMessage"]
    caption = forms[0].fields["caption"]
    assert utf16_len(caption) <= 1024 and is_balanced(caption)
    assert forms[0].fields["reply_markup"] == '{"k":1}'
    follow = n._session.calls[1][1]["json"]
    assert "reply_markup" not in follow and is_balanced(follow["text"])
    strip = lambda s: re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", s))  # noqa: E731
    assert strip(caption + follow["text"]) == strip(text)


def test_send_photo_failure_falls_back_to_the_full_text_with_the_keyboard(
    sleeps, forms
):
    n = make([FakeResp(400, "bad"), FakeResp(200)])
    assert run(n.send_photo(b"png", "<b>BTC</b> signal", kb='{"k":1}')) is True
    kinds = [endpoint(c) for c in n._session.calls]
    assert kinds == ["sendPhoto", "sendMessage"]
    fallback = n._session.calls[1][1]["json"]
    assert (
        fallback["text"] == "<b>BTC</b> signal"
        and fallback["reply_markup"] == '{"k":1}'
    )


def test_send_photo_log_never_contains_the_token(sleeps, forms, caplog):
    boom = RuntimeError(
        f"Cannot connect to https://api.telegram.org/bot{TOKEN}/sendPhoto"
    )
    n = make([boom, FakeResp(200)])
    with caplog.at_level(logging.WARNING):
        run(n.send_photo(b"png", "x"))
    assert TOKEN not in caplog.text
