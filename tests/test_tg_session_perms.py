"""utils/tg_channel_reader.py: Telegram sessiya fayli hisobga to'liq kirish beradi,
shuning uchun faqat egasi o'qiy olishi kerak."""

import os
import stat

import pytest

from utils import tg_channel_reader as tg

posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX ruxsatlari")


@posix_only
def test_secure_session_file_sets_owner_only(tmp_path):
    f = tmp_path / "mj_reader.session"
    f.write_text("x")
    os.chmod(f, 0o644)
    tg.secure_session_file(str(tmp_path / "mj_reader"))
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600


def test_secure_session_file_missing_file_is_harmless(tmp_path):
    tg.secure_session_file(str(tmp_path / "nope"))


@posix_only
@pytest.mark.asyncio
async def test_login_leaves_the_session_file_private(tmp_path, monkeypatch):
    base = tmp_path / "mj_reader"
    monkeypatch.setattr(tg, "SESSION_PATH", str(base))
    session_file = tmp_path / "mj_reader.session"

    class FakeClient:
        async def sign_in(self, **kwargs):
            session_file.write_text("secret")
            os.chmod(session_file, 0o666)

        async def disconnect(self):
            pass

    tg._ACTIVE_CLIENTS["u1"] = {"client": FakeClient(), "phone": "+1", "hash": "h"}
    ok, _ = await tg.finish_phone_login("u1", code="12345")
    assert ok
    assert stat.S_IMODE(os.stat(session_file).st_mode) == 0o600
