"""utils/dashboard.py xavfsizligi: sessiya kaliti, parol, webhook sirri, navbat."""

import json
import threading

import pytest
from flask import Flask
from flask.sessions import SecureCookieSessionInterface

from utils import dashboard, webhook_queue

OLD_SECRET_KEY = "gemini_terminal_ultra_v27"
OLD_DEFAULT_PASSWORD = "gemini2024"
CFG = {"symbols": ["EUR/USD", "XAU/USD"]}
GOOD = {
    "symbol": "EUR/USD",
    "direction": "buy",
    "entry": 1.1,
    "sl": 1.095,
    "tp1": 1.1075,
}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("WEBHOOK_SECRET", "DASHBOARD_PASSWORD", "DASHBOARD_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def queue_file(tmp_path, monkeypatch):
    path = tmp_path / "webhook_queue.json"
    monkeypatch.setattr(webhook_queue, "QUEUE_FILE", str(path))
    return path


def make_app(cfg=None, state=None):
    state = state if state is not None else {"ai_requests": [], "symbols": {}}
    app = dashboard.create_app(state, cfg if cfg is not None else CFG, threading.Lock())
    app.config["TESTING"] = True
    return app, state


def login(client, password, addr="10.0.0.1"):
    return client.post(
        "/login", data={"password": password}, environ_base={"REMOTE_ADDR": addr}
    )


def is_logged_in(client):
    with client.session_transaction() as sess:
        return bool(sess.get("logged"))


# ── sessiya kaliti ────────────────────────────────────────────────────────────
def test_secret_key_is_not_the_old_hardcoded_one():
    app, _ = make_app()
    assert app.secret_key != OLD_SECRET_KEY
    assert len(str(app.secret_key)) >= 32


def test_secret_key_can_come_from_environment(monkeypatch):
    monkeypatch.setenv("DASHBOARD_SECRET_KEY", "k" * 40)
    app, _ = make_app()
    assert app.secret_key == "k" * 40


def test_cookie_forged_with_the_old_public_key_is_rejected():
    app, _ = make_app()
    forger = Flask("forger")
    forger.secret_key = OLD_SECRET_KEY
    forged = (
        SecureCookieSessionInterface()
        .get_signing_serializer(forger)
        .dumps({"logged": True})
    )
    with app.test_client() as client:
        client.set_cookie("session", forged)
        assert client.get("/api/symbols_data").get_json() == {"err": "unauth"}
        assert client.get("/").status_code == 302


# ── parol ─────────────────────────────────────────────────────────────────────
def test_old_default_password_no_longer_logs_in():
    app, _ = make_app(cfg={"symbols": []})  # web.password yo'q
    with app.test_client() as client:
        login(client, OLD_DEFAULT_PASSWORD)
        assert not is_logged_in(client)


def test_old_default_password_is_refused_even_when_written_in_config():
    app, _ = make_app(cfg={"web": {"password": OLD_DEFAULT_PASSWORD}})
    with app.test_client() as client:
        login(client, OLD_DEFAULT_PASSWORD)
        assert not is_logged_in(client)


def test_no_password_configured_means_nobody_can_log_in():
    app, _ = make_app(cfg={})
    with app.test_client() as client:
        login(client, "")
        assert not is_logged_in(client)


def test_password_from_environment_works(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "Str0ng-pass-from-env")
    app, _ = make_app(cfg={})
    with app.test_client() as client:
        login(client, "wrong")
        assert not is_logged_in(client)
        login(client, "Str0ng-pass-from-env")
        assert is_logged_in(client)


def test_password_from_config_still_works():
    app, _ = make_app(cfg={"web": {"password": "cfg-pass-12345"}})
    with app.test_client() as client:
        login(client, "cfg-pass-12345")
        assert is_logged_in(client)


def test_login_is_locked_after_repeated_failures(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "Str0ng-pass-from-env")
    app, _ = make_app()
    with app.test_client() as client:
        for _ in range(5):
            assert login(client, "bad", addr="10.9.9.9").status_code != 429
        assert login(client, "bad", addr="10.9.9.9").status_code == 429
        # to'g'ri parol ham qulf davomida o'tmaydi
        assert login(client, "Str0ng-pass-from-env", addr="10.9.9.9").status_code == 429
        assert not is_logged_in(client)
        # boshqa IP ta'sirlanmaydi
        login(client, "Str0ng-pass-from-env", addr="10.1.1.1")
        assert is_logged_in(client)


# ── webhook ───────────────────────────────────────────────────────────────────
def post_webhook(client, payload, headers=None, addr="10.0.0.2", query=None):
    return client.post(
        "/webhook" + (query or ""),
        json=payload,
        headers=headers or {},
        environ_base={"REMOTE_ADDR": addr},
    )


def queued(queue_file):
    return json.loads(queue_file.read_text()) if queue_file.exists() else []


def test_webhook_is_disabled_when_no_secret_is_configured(queue_file):
    app, _ = make_app()
    with app.test_client() as client:
        res = post_webhook(client, GOOD)
        assert res.status_code == 503
    assert queued(queue_file) == []


def test_webhook_rejects_missing_or_wrong_secret(queue_file, monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cr3t-value-123")
    app, _ = make_app()
    with app.test_client() as client:
        assert post_webhook(client, GOOD).status_code == 401
        assert post_webhook(client, dict(GOOD, secret="nope")).status_code == 401
        res = post_webhook(client, GOOD, headers={"X-Webhook-Secret": "nope"})
        assert res.status_code == 401
    assert queued(queue_file) == []


@pytest.mark.parametrize("where", ["header", "body", "query"])
def test_webhook_accepts_correct_secret_everywhere(queue_file, monkeypatch, where):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cr3t-value-123")
    app, _ = make_app()
    with app.test_client() as client:
        if where == "header":
            res = post_webhook(
                client, GOOD, headers={"X-Webhook-Secret": "s3cr3t-value-123"}
            )
        elif where == "body":
            res = post_webhook(client, dict(GOOD, secret="s3cr3t-value-123"))
        else:
            res = post_webhook(client, GOOD, query="?secret=s3cr3t-value-123")
        assert res.status_code == 200
    items = queued(queue_file)
    assert len(items) == 1
    assert items[0]["symbol"] == "EUR/USD"
    assert "secret" not in items[0]  # sir navbatga tushmaydi
    assert "received_at" in items[0]


def test_webhook_rejects_invalid_signal_even_with_correct_secret(
    queue_file, monkeypatch
):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cr3t-value-123")
    app, _ = make_app()
    hdr = {"X-Webhook-Secret": "s3cr3t-value-123"}
    with app.test_client() as client:
        assert (
            post_webhook(client, dict(GOOD, symbol="DOGE/USD"), hdr).status_code == 400
        )
        assert post_webhook(client, dict(GOOD, sl=1.2), hdr).status_code == 400
        assert post_webhook(client, dict(GOOD, direction="x"), hdr).status_code == 400
        res = client.post("/webhook", data="not json", headers=hdr)
        assert res.status_code == 400
    assert queued(queue_file) == []


def test_webhook_rejects_huge_bodies(queue_file, monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cr3t-value-123")
    app, _ = make_app()
    hdr = {"X-Webhook-Secret": "s3cr3t-value-123"}
    with app.test_client() as client:
        res = post_webhook(client, dict(GOOD, reason="A" * 200_000), hdr)
        assert res.status_code == 413
    assert queued(queue_file) == []


def test_webhook_failed_attempts_are_rate_limited(queue_file, monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cr3t-value-123")
    app, _ = make_app()
    with app.test_client() as client:
        codes = [
            post_webhook(client, GOOD, addr="10.7.7.7").status_code for _ in range(8)
        ]
        assert 429 in codes
        good = post_webhook(
            client,
            GOOD,
            headers={"X-Webhook-Secret": "s3cr3t-value-123"},
            addr="10.7.7.7",
        )
        assert good.status_code == 429


def test_concurrent_webhooks_do_not_lose_signals(queue_file, monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cr3t-value-123")
    app, _ = make_app()
    hdr = {"X-Webhook-Secret": "s3cr3t-value-123"}
    codes = []

    def worker():
        with app.test_client() as client:
            codes.append(post_webhook(client, GOOD, hdr).status_code)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes.count(200) == 20
    assert len(queued(queue_file)) == 20


# ── umumiy holat sinxronizatsiyasi ────────────────────────────────────────────
def test_state_file_sync_never_overwrites_the_panic_flag(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "bot_state.json").write_text(
        json.dumps({"panic_request": False, "ai_requests": [], "symbols": {}})
    )
    app, state = make_app(
        state={"panic_request": True, "ai_requests": [], "symbols": {}}
    )
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged"] = True
        assert client.get("/api/symbols_data").status_code == 200
    assert state["panic_request"] is True


def test_state_file_sync_when_enabled_updates_data_but_not_control_flags(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DASHBOARD_SYNC_STATE", "1")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "bot_state.json").write_text(
        json.dumps(
            {
                "panic_request": False,
                "ai_requests": ["evil"],
                "symbols": {"EUR/USD": {"price": 1.23}},
                "last_ai_report": "from-file",
            }
        )
    )
    app, state = make_app(
        state={"panic_request": True, "ai_requests": [], "symbols": {}}
    )
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged"] = True
        data = client.get("/api/symbols_data").get_json()
    assert data["last_ai_report"] == "from-file"
    assert "EUR/USD" in data["symbols"]
    assert state["panic_request"] is True
    assert state["ai_requests"] == []
