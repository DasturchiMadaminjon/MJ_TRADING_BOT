"""
TG Channel Reader (Telethon) — Yopiq va ochiq Telegram kanallardan xabarlarni o'qib AI analizga berish.
Agar 'telethon' o'rnatilmagan bo'lsa ham bot qulamaydi (xavfsiz fallback).
"""
import os
import re
import logging
from typing import Tuple, Optional

logger = logging.getLogger(__name__)

try:
    from telethon import TelegramClient
    from telethon.errors import SessionPasswordNeededError
    from telethon.tl.functions.messages import ImportChatInviteRequest, CheckChatInviteRequest
    TELETHON_AVAILABLE = True
except ImportError:
    TELETHON_AVAILABLE = False

SESSION_PATH = os.path.join("data", "mj_reader")
_ACTIVE_CLIENTS = {}


def secure_session_file(path_base=None) -> None:
    """Telethon sessiya fayli Telegram hisobiga to'liq kirish beradi (parolsiz).
    Faqat egasi o'qiy olsin: chmod 600. Windows da ruxsatlar ACL orqali (chmod ta'sirsiz)."""
    if os.name == "nt":
        return
    base = SESSION_PATH if path_base is None else path_base
    for suffix in (".session", ".session-journal"):
        path = base + suffix
        try:
            if os.path.exists(path):
                os.chmod(path, 0o600)
        except OSError as e:
            logger.warning(f"Sessiya fayli ruxsatini o'zgartirib bo'lmadi: {type(e).__name__}")


def get_tg_api_credentials() -> Tuple[Optional[int], str]:
    """'.env' yoki muhitdan TG_API_ID va TG_API_HASH ni o'qish."""
    api_id_raw = os.getenv("TG_API_ID", "").strip()
    api_hash = os.getenv("TG_API_HASH", "").strip()

    if (not api_id_raw or not api_hash) and os.path.exists(".env"):
        try:
            with open(".env", "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("TG_API_ID=") and not api_id_raw:
                        api_id_raw = line.split("=", 1)[1].strip().strip('"').strip("'")
                    elif line.startswith("TG_API_HASH=") and not api_hash:
                        api_hash = line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass

    try:
        api_id = int(api_id_raw) if api_id_raw else None
    except ValueError:
        api_id = None
    return api_id, api_hash


def save_tg_api_to_env(api_id: str, api_hash: str, env_path: str = ".env") -> bool:
    """TG_API_ID va TG_API_HASH ni .env faylga saqlash (boshqa kalitlarni buzmasdan)."""
    api_id = str(api_id).strip()
    api_hash = str(api_hash).strip()
    lines = []
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

    new_lines = []
    seen_id, seen_hash = False, False
    for line in lines:
        if line.strip().startswith("TG_API_ID="):
            new_lines.append(f"TG_API_ID={api_id}\n")
            seen_id = True
        elif line.strip().startswith("TG_API_HASH="):
            new_lines.append(f"TG_API_HASH={api_hash}\n")
            seen_hash = True
        else:
            new_lines.append(line)

    if not seen_id:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] += "\n"
        new_lines.append(f"TG_API_ID={api_id}\n")
    if not seen_hash:
        new_lines.append(f"TG_API_HASH={api_hash}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    os.environ["TG_API_ID"] = api_id
    os.environ["TG_API_HASH"] = api_hash
    return True


def has_session_file() -> bool:
    return os.path.exists(SESSION_PATH + ".session")


async def start_phone_login(uid: str, phone: str) -> Tuple[bool, str]:
    """Telefon raqamga Telegram tasdiqlash kodini yuborish."""
    if not TELETHON_AVAILABLE:
        return False, "❌ `telethon` o'rnatilmagan. Avval `pip install telethon` bajaring."
    api_id, api_hash = get_tg_api_credentials()
    if not api_id or not api_hash:
        return False, "❌ Avval `.env` ga `TG_API_ID` va `TG_API_HASH` ni saqlang."

    os.makedirs("data", exist_ok=True)
    client = TelegramClient(SESSION_PATH, api_id, api_hash)
    await client.connect()
    secure_session_file()
    if await client.is_user_authorized():
        await client.disconnect()
        return True, "ALREADY_AUTH"

    sent = await client.send_code_request(phone)
    _ACTIVE_CLIENTS[uid] = {"client": client, "phone": phone, "hash": sent.phone_code_hash}
    return True, "CODE_SENT"


async def finish_phone_login(uid: str, code: str = "", password: str = "") -> Tuple[bool, str]:
    """SMS/Telegram kod (va kerak bo'lsa 2FA parol) bilan kirishni yakunlash."""
    ctx = _ACTIVE_CLIENTS.get(uid)
    if not ctx:
        return False, "❌ Login sessiyasi topilmadi. Qaytadan boshlang."
    client: TelegramClient = ctx["client"]
    try:
        if password:
            await client.sign_in(password=password.strip())
        else:
            clean_code = re.sub(r"\D", "", code)
            await client.sign_in(phone=ctx["phone"], code=clean_code, phone_code_hash=ctx["hash"])
        await client.disconnect()
        secure_session_file()
        _ACTIVE_CLIENTS.pop(uid, None)
        return True, "✅ Telegram o'quvchi sessiyasi muvaffaqiyatli ulandi!"
    except SessionPasswordNeededError:
        return False, "NEED_2FA"
    except Exception as e:
        return False, f"❌ Kirishda xato: {e}"


async def fetch_channel_messages(channel_ref: str, limit: int = 50) -> Tuple[bool, str]:
    """
    Yopiq yoki ochiq kanaldan oxirgi N ta xabarni o'qish.
    channel_ref: @username, https://t.me/..., https://t.me/+..., -100... yoki kanal nomi.
    """
    if not TELETHON_AVAILABLE:
        return False, "❌ `telethon` kutubxonasi o'rnatilmagan."
    api_id, api_hash = get_tg_api_credentials()
    if not api_id or not api_hash:
        return False, "❌ `TG_API_ID` va `TG_API_HASH` sozlanmagan. Avval `.env` ni sozlang."

    limit = max(5, min(int(limit), 100))
    os.makedirs("data", exist_ok=True)
    client = TelegramClient(SESSION_PATH, api_id, api_hash)
    try:
        await client.connect()
        secure_session_file()
        if not await client.is_user_authorized():
            return False, "NEED_LOGIN"

        ref = channel_ref.strip()
        entity = None

        # 1. Raqamli ID (-100...)
        if re.fullmatch(r"-?\d+", ref):
            entity = await client.get_entity(int(ref))
        # 2. Yopiq taklif havolasi (https://t.me/+HASH yoki joinchat/HASH)
        elif "+" in ref or "joinchat/" in ref:
            invite_hash = ref.split("+")[-1].split("joinchat/")[-1].strip("/")
            try:
                chk = await client(CheckChatInviteRequest(invite_hash))
                if hasattr(chk, "chat"):
                    entity = chk.chat
                else:
                    upd = await client(ImportChatInviteRequest(invite_hash))
                    entity = upd.chats[0]
            except Exception:
                entity = await client.get_entity(ref)
        # 3. @username yoki t.me/username
        elif ref.startswith("@") or "t.me/" in ref:
            entity = await client.get_entity(ref)
        # 4. Kanal nomi bo'yicha dialoglardan qidirish
        else:
            ref_low = ref.lower()
            async for dlg in client.iter_dialogs(limit=100):
                if ref_low in (dlg.name or "").lower():
                    entity = dlg.entity
                    break
            if entity is None:
                entity = await client.get_entity(ref)

        title = getattr(entity, "title", None) or getattr(entity, "username", str(ref))
        msgs = []
        async for m in client.iter_messages(entity, limit=limit):
            txt = (m.message or "").strip()
            if not txt:
                continue
            dt = m.date.strftime("%Y-%m-%d %H:%M") if m.date else ""
            msgs.append(f"[{dt}] {txt[:500]}")

        if not msgs:
            return False, f"⚠️ <b>{title}</b> kanalida matnli xabarlar topilmadi."

        msgs.reverse()  # Eski -> Yangi tartibda
        joined = "\n".join(msgs)
        return True, f"KANAL: {title} (oxirgi {len(msgs)} ta post)\n\n{joined[:12000]}"
    except Exception as e:
        logger.error(f"Telethon fetch error: {e}")
        return False, f"❌ Kanalni o'qishda xato: {e}"
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass