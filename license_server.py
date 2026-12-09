import os
import uuid
import secrets
import hmac
import hashlib
import sqlite3
import requests
from datetime import datetime, timedelta
from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
import uvicorn

DB_PATH = os.getenv("LICENSE_DB_PATH", "logs/license_server.db")
ADMIN_SECRET = os.getenv("MJ_ADMIN_SECRET", "MJ_ADMIN_2026_SECRET")
UPLOAD_DIR = "payments"

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = FastAPI(title="MJ_TRADING Remote License & Subscription API")



def generate_secure_license_key(machine_id: str = "", plan_name: str = "1 Oy") -> str:
    """Trenddagi HMAC-SHA256 imzoli, buzib bo'lmaydigan litsenziya kaliti: MJ-XXXX-XXXX-CCCC."""
    p1 = secrets.token_hex(2).upper()
    p2 = secrets.token_hex(2).upper()
    payload = f"{p1}-{p2}:{plan_name}".encode("utf-8")
    sig = hmac.new(ADMIN_SECRET.encode("utf-8"), payload, hashlib.sha256).hexdigest()[:4].upper()
    return f"MJ-{p1}-{p2}-{sig}"


def verify_key_signature(license_key: str, plan_name: str) -> bool:
    """Kalitning HMAC-SHA256 nazorat summasini tekshirish."""
    parts = (license_key or "").strip().upper().split("-")
    if len(parts) != 4 or parts[0] != "MJ":
        return False
    payload = f"{parts[1]}-{parts[2]}:{plan_name}".encode("utf-8")
    expected = hmac.new(ADMIN_SECRET.encode("utf-8"), payload, hashlib.sha256).hexdigest()[:4].upper()
    return hmac.compare_digest(parts[3], expected)

def get_conn():
    return sqlite3.connect(DB_PATH, timeout=20)


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS server_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS licenses (
            license_key TEXT PRIMARY KEY,
            owner_name TEXT,
            machine_id TEXT DEFAULT '',
            plan_name TEXT DEFAULT '1 Oy',
            plan_days INTEGER DEFAULT 30,
            status TEXT DEFAULT 'ACTIVE',
            expires_at TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_name TEXT,
            machine_id TEXT,
            plan_name TEXT,
            screenshot_path TEXT,
            status TEXT DEFAULT 'PENDING',
            assigned_key TEXT DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    defaults = {
        "public_server_url": "https://tadbiko.uz",
        "price_1m": "15",
        "price_3m": "40",
        "price_1y": "120",
        "price_lifetime": "250",
        "card_number": "8600 0000 0000 0000",
        "card_owner": "MADAMINJON J.",
        "admin_username": "@Madaminjon01",
        "admin_email": "Madaminjonjorayev09@gmail.com",
        "admin_chat_id": "",
        "tg_bot_token": "",
        "bot_url": "https://t.me/Madaminjon01",
    }
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS tg_users (
            machine_id TEXT PRIMARY KEY,
            tg_chat_id TEXT,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    for k, v in defaults.items():
        cur.execute("INSERT OR IGNORE INTO server_settings (key, value) VALUES (?, ?)", (k, v))
    conn.execute("DELETE FROM payments WHERE status = 'REJECTED'")
    conn.execute("DELETE FROM licenses WHERE status = 'REVOKED'")
    conn.commit()
    conn.close()


init_db()


def _get_settings() -> dict:
    conn = get_conn()
    rows = conn.execute("SELECT key, value FROM server_settings").fetchall()
    conn.close()
    return {k: v for k, v in rows}


def _verify_admin(secret: str):
    if secret != ADMIN_SECRET:
        raise HTTPException(status_code=403, detail="Admin kaliti noto'g'ri")


def _send_tg_notify(text: str, photo_path: str = None):
    st = _get_settings()
    token = st.get("tg_bot_token", "").strip()
    chat_id = st.get("admin_chat_id", "").strip()
    if not (token and chat_id):
        return
    try:
        if photo_path and os.path.exists(photo_path):
            with open(photo_path, "rb") as f:
                requests.post(
                    f"https://api.telegram.org/bot{token}/sendPhoto",
                    data={"chat_id": chat_id, "caption": text, "parse_mode": "HTML"},
                    files={"photo": f},
                    timeout=15,
                )
        else:
            requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
                timeout=10,
            )
    except Exception:
        pass


def _save_tg_user(machine_id: str, tg_chat_id: str):
    if not (machine_id and tg_chat_id):
        return
    try:
        conn = get_conn()
        conn.execute(
            "INSERT OR REPLACE INTO tg_users (machine_id, tg_chat_id, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
            (machine_id, str(tg_chat_id)),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def _notify_client_tg(machine_id: str, text: str):
    st = _get_settings()
    token = st.get("tg_bot_token", "").strip()
    if not token:
        return
    target = None
    try:
        conn = get_conn()
        row = conn.execute("SELECT tg_chat_id FROM tg_users WHERE machine_id = ?", (machine_id,)).fetchone()
        conn.close()
        if row:
            target = row[0]
    except Exception:
        pass
    if not target and machine_id.startswith("TG-") and machine_id[3:].isdigit():
        target = machine_id[3:]
    if target:
        try:
            requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": target, "text": text, "parse_mode": "HTML"},
                timeout=10,
            )
        except Exception:
            pass


class VerifyReq(BaseModel):
    license_key: str
    machine_id: str = ""


class CreateKeyReq(BaseModel):
    owner_name: str
    plan_name: str
    plan_days: int
    machine_id: str = ""


class StatusReq(BaseModel):
    license_key: str
    status: str


class LicenseDeleteReq(BaseModel):
    license_key: str


class SettingsReq(BaseModel):
    settings: dict


class PaymentActionReq(BaseModel):
    payment_id: int


@app.get("/api/config")
def public_config():
    """Mijoz ilovasi uchun ochiq sozlamalar (bot tokeni yashirin qoladi)."""
    st = _get_settings()
    return {
        "public_server_url": st.get("public_server_url", ""),
        "price_1m": st.get("price_1m", "15"),
        "price_3m": st.get("price_3m", "40"),
        "price_1y": st.get("price_1y", "120"),
        "price_lifetime": st.get("price_lifetime", "250"),
        "card_number": st.get("card_number", ""),
        "card_owner": st.get("card_owner", ""),
        "admin_username": st.get("admin_username", "@Madaminjon01"),
        "admin_email": st.get("admin_email", "Madaminjonjorayev09@gmail.com"),
        "bot_url": st.get("bot_url", "https://t.me/Madaminjon01"),
    }


@app.post("/api/verify")
def verify_license(req: VerifyReq):
    conn = get_conn()
    row = conn.execute(
        "SELECT owner_name, machine_id, plan_name, status, expires_at FROM licenses WHERE license_key = ?",
        (req.license_key.strip(),),
    ).fetchone()
    if not row:
        conn.close()
        return {"valid": False, "reason": "Kalit topilmadi"}
    owner, saved_mid, plan_name, status, exp = row
    if status != "ACTIVE":
        conn.close()
        return {"valid": False, "reason": f"Holat: {status}"}
    if exp != "LIFETIME" and exp < datetime.now().strftime("%Y-%m-%d"):
        conn.close()
        return {"valid": False, "reason": f"Muddati tugagan ({exp})"}
    if saved_mid and req.machine_id and saved_mid != req.machine_id:
        conn.close()
        return {"valid": False, "reason": "Kalit boshqa qurilmaga bog'langan"}
    if not saved_mid and req.machine_id:
        conn.execute(
            "UPDATE licenses SET machine_id = ? WHERE license_key = ?",
            (req.machine_id, req.license_key.strip()),
        )
        conn.commit()
    conn.close()
    return {"ok": True, "valid": True, "owner": owner, "plan": plan_name, "plan_name": plan_name, "expires_at": exp}


@app.post("/api/activate")
def activate_license_endpoint(req: VerifyReq):
    """Mijoz ilovasi uchun /api/activate endpointi."""
    res = verify_license(req)
    if not res.get("valid"):
        raise HTTPException(status_code=400, detail=res.get("reason", "Kalit yaroqsiz"))
    return res


@app.post("/api/upload_receipt")
@app.post("/api/payment")
async def upload_payment(
    client_name: str = Form(...),
    machine_id: str = Form(""),
    plan_name: str = Form("1 Oy"),
    file: UploadFile = File(...),
):
    fname = f"pay_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}_{os.path.basename(file.filename)}"
    dest = os.path.join(UPLOAD_DIR, fname)
    content = await file.read()
    with open(dest, "wb") as f:
        f.write(content)

    conn = get_conn()
    conn.execute(
        "INSERT INTO payments (client_name, machine_id, plan_name, screenshot_path, status) VALUES (?, ?, ?, ?, 'PENDING')",
        (client_name, machine_id, plan_name, dest),
    )
    conn.commit()
    conn.close()

    _send_tg_notify(
        f"💳 <b>YANGI TO'LOV SKRINSHOTI</b>\n"
        f"👤 Mijoz: <b>{client_name}</b>\n"
        f"📦 Tarif: <b>{plan_name}</b>\n"
        f"💻 Qurilma ID: <code>{machine_id}</code>\n"
        f"ℹ️ Tasdiqlash uchun MJ_TRADING Admin Panelni oching.",
        photo_path=dest,
    )
    return {"ok": True, "message": "To'lov yuborildi"}


@app.get("/admin/settings")
def admin_get_settings(x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    return _get_settings()


@app.post("/admin/settings")
def admin_save_settings(req: SettingsReq, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    for k, v in req.settings.items():
        conn.execute("INSERT OR REPLACE INTO server_settings (key, value) VALUES (?, ?)", (k, str(v)))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/admin/licenses")
def admin_list_licenses(x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    rows = conn.execute(
        "SELECT license_key, owner_name, machine_id, plan_name, plan_days, status, expires_at FROM licenses WHERE status != 'REVOKED' ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return {"licenses": rows}


@app.post("/admin/licenses/create")
def admin_create_license(req: CreateKeyReq, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    key = generate_secure_license_key(req.machine_id, req.plan_name)
    exp = "LIFETIME" if req.plan_days >= 36500 else (datetime.now() + timedelta(days=req.plan_days)).strftime("%Y-%m-%d")
    conn = get_conn()
    conn.execute(
        "INSERT INTO licenses (license_key, owner_name, machine_id, plan_name, plan_days, status, expires_at) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?)",
        (key, req.owner_name, req.machine_id, req.plan_name, req.plan_days, exp),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "license_key": key, "expires_at": exp}


@app.post("/admin/licenses/status")
def admin_set_status(req: StatusReq, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    st_up = (req.status or "").strip().upper()
    conn = get_conn()
    if st_up in ("REVOKED", "DELETED", "DELETE"):
        conn.execute("DELETE FROM licenses WHERE license_key = ?", (req.license_key,))
    else:
        conn.execute("UPDATE licenses SET status = ? WHERE license_key = ?", (st_up, req.license_key))
    conn.commit()
    conn.close()
    return {"ok": True, "deleted": st_up in ("REVOKED", "DELETED", "DELETE")}


@app.post("/admin/licenses/delete")
def admin_delete_license(req: LicenseDeleteReq, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    conn.execute("DELETE FROM licenses WHERE license_key = ?", (req.license_key,))
    conn.commit()
    conn.close()
    return {"ok": True, "deleted": req.license_key}


@app.post("/admin/licenses/clear")
def admin_clear_licenses(x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    conn.execute("DELETE FROM licenses")
    conn.commit()
    conn.close()
    return {"ok": True, "cleared": "licenses"}


@app.get("/admin/payments")
def admin_list_payments(x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, client_name, machine_id, plan_name, screenshot_path, status, assigned_key FROM payments WHERE status != 'REJECTED' ORDER BY id DESC"
    ).fetchall()
    conn.close()
    return {"payments": rows}


@app.get("/admin/payments/image/{payment_id}")
def admin_payment_image(payment_id: int, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    row = conn.execute("SELECT screenshot_path FROM payments WHERE id = ?", (payment_id,)).fetchone()
    conn.close()
    if not row or not os.path.exists(row[0]):
        raise HTTPException(status_code=404, detail="Rasm topilmadi")
    return FileResponse(row[0])


@app.post("/admin/payments/approve")
def admin_approve_payment(req: PaymentActionReq, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    row = conn.execute(
        "SELECT client_name, machine_id, plan_name, status, assigned_key FROM payments WHERE id = ?", (req.payment_id,)
    ).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="To'lov topilmadi")
    client_name, machine_id, plan_name, cur_st, cur_key = row
    if cur_st == "APPROVED" and cur_key:
        conn.close()
        return {"ok": True, "license_key": cur_key, "expires_at": "ACTIVE"}
    days_map = {"1 Oy": 30, "3 Oy": 90, "1 Yil": 365, "Umrbod": 36500}
    days = days_map.get(plan_name, 30)
    exp = "LIFETIME" if days >= 36500 else (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
    key = generate_secure_license_key(machine_id, plan_name)

    conn.execute(
        "INSERT INTO licenses (license_key, owner_name, machine_id, plan_name, plan_days, status, expires_at) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?)",
        (key, client_name, machine_id, plan_name, days, exp),
    )
    conn.execute("UPDATE payments SET status = 'APPROVED', assigned_key = ? WHERE id = ?", (key, req.payment_id))
    conn.commit()
    conn.close()
    _send_tg_notify(
        f"✅ <b>To'lov tasdiqlandi!</b>\nMijoz: <b>{client_name}</b> ({plan_name})\nKalit: <code>{key}</code>"
    )
    _notify_client_tg(
        machine_id,
        f"🎉 <b>Obunangiz tasdiqlandi!</b>\n📦 Tarif: <b>{plan_name}</b>\n🔑 Kalit: <code>{key}</code>\n📅 Muddat: <b>{exp}</b>"
    )
    return {"ok": True, "license_key": key, "expires_at": exp}


@app.post("/admin/payments/reject")
def admin_reject_payment(req: PaymentActionReq, x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    row = conn.execute("SELECT screenshot_path FROM payments WHERE id = ?", (req.payment_id,)).fetchone()
    if row and row[0] and os.path.exists(row[0]):
        try:
            os.remove(row[0])
        except Exception:
            pass
    conn.execute("DELETE FROM payments WHERE id = ? OR status = 'REJECTED'", (req.payment_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.post("/admin/payments/clear")
def admin_clear_payments(x_admin_secret: str = Header("")):
    _verify_admin(x_admin_secret)
    conn = get_conn()
    rows = conn.execute("SELECT screenshot_path FROM payments").fetchall()
    for r in rows:
        if r and r[0] and os.path.exists(r[0]):
            try:
                os.remove(r[0])
            except Exception:
                pass
    conn.execute("DELETE FROM payments")
    conn.commit()
    conn.close()
    return {"ok": True, "cleared": "payments"}


import time
import threading


def _read_main_bot_token() -> str:
    tok = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if tok:
        return tok
    if os.path.exists(".env"):
        try:
            with open(".env", "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip().startswith("TELEGRAM_BOT_TOKEN="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


def _tg_obuna_poller():
    offset = 0
    user_selected_plan = {}
    user_machine_id = {}
    user_wait_receipt = set()

    def _plan_kb(st):
        adm_u = (st.get("admin_username") or "@Madaminjon01").strip().replace("https://t.me/", "").replace("http://t.me/", "").lstrip("@").split()[0] if (st.get("admin_username") or "").strip() else "Madaminjon01"
        return {"inline_keyboard": [
            [{"text": f"💎 1 Oylik obuna — {st.get('price_1m')}", "callback_data": "sub_plan:1 Oy"}],
            [{"text": f"🔷 3 Oylik obuna — {st.get('price_3m')}", "callback_data": "sub_plan:3 Oy"}],
            [{"text": f"🔥 1 Yillik obuna — {st.get('price_1y')}", "callback_data": "sub_plan:1 Yil"}],
            [{"text": f"👑 VIP Umrbod — {st.get('price_lifetime')}", "callback_data": "sub_plan:Umrbod"}],
            [{"text": "📸 To'lov qildim (Chek yuborish)", "callback_data": "sub_send_receipt"}],
            [{"text": "👤 Admin bilan bog'lanish", "url": f"https://t.me/{adm_u}"}],
        ]}

    def _send_tariffs_msg(base, uid, st, mid_val):
        txt = (
            f"✅ <b>Qurilma ID qabul qilindi:</b> <code>{mid_val}</code>\n\n"
            f"<b>Obuna tariflari:</b>\n"
            f"💎 1 Oylik: <b>{st.get('price_1m')}</b>\n"
            f"🔷 3 Oylik: <b>{st.get('price_3m')}</b>\n"
            f"🔥 1 Yillik: <b>{st.get('price_1y')}</b>\n"
            f"👑 VIP Umrbod: <b>{st.get('price_lifetime')}</b>\n\n"
            f"💳 <b>To'lov uchun karta:</b>\n"
            f"<code>{st.get('card_number')}</code>\n"
            f"👤 <b>Egasi:</b> {st.get('card_owner')}\n\n"
            f"<i>👇 Quyidagi tugmalardan tarifni tanlang yoki to'lov chekini (skrinshot / chek raqamini) shu yerga yuboring:</i>"
        )
        _r = requests.post(f"{base}/sendMessage", json={
            "chat_id": uid, "text": txt, "parse_mode": "HTML",
            "reply_markup": __import__("json").dumps(_plan_kb(st))
        }, timeout=10)
        if _r.status_code != 200:
            print(f"[OBUNA BOT] sendMessage xatosi ({_r.status_code}): {_r.text}", flush=True)

    while True:
        try:
            st = _get_settings()
            token = st.get("tg_bot_token", "").strip()
            main_tok = _read_main_bot_token()
            if not token or token == main_tok:
                time.sleep(5)
                continue

            base = f"https://api.telegram.org/bot{token}"
            r = requests.get(f"{base}/getUpdates", params={"offset": offset + 1, "timeout": 20}, timeout=25)
            if r.status_code != 200:
                time.sleep(5)
                continue

            for upd in r.json().get("result", []):
                offset = upd["update_id"]
                cb = upd.get("callback_query")
                if cb:
                    cid = str(cb["from"]["id"])
                    data = cb.get("data", "")
                    requests.post(f"{base}/answerCallbackQuery", json={"callback_query_id": cb["id"]}, timeout=5)
                    admin_cid = st.get("admin_chat_id", "").strip()

                    if data.startswith("sub_plan:"):
                        chosen = data.split(":", 1)[1]
                        user_selected_plan[cid] = chosen
                        user_wait_receipt.add(cid)
                        requests.post(f"{base}/sendMessage", json={
                            "chat_id": cid, "parse_mode": "HTML",
                            "text": (
                                f"✅ Tanlangan tarif: <b>{chosen}</b>\n"
                                f"💳 Karta: <code>{st.get('card_number')}</code> ({st.get('card_owner')})\n\n"
                                f"📸 Endi to'lov cheki (skrinshot rasm yoki chek raqami) ni shu chatga yuboring:"
                            )
                        }, timeout=10)
                    elif data == "sub_send_receipt":
                        user_wait_receipt.add(cid)
                        requests.post(f"{base}/sendMessage", json={
                            "chat_id": cid, "parse_mode": "HTML",
                            "text": "📸 To'lov cheki skrinshotini (rasm) yoki chek raqamini shu yerga yuboring:"
                        }, timeout=10)
                    elif cid == admin_cid and data.startswith("pay_ok:"):
                        pid = int(data.split(":", 1)[1])
                        conn = get_conn()
                        row = conn.execute("SELECT client_name, machine_id, plan_name, status, assigned_key FROM payments WHERE id = ?", (pid,)).fetchone()
                        if row:
                            cname, mid, pname, p_st, p_key = row
                            if p_st == "APPROVED" and p_key:
                                conn.close()
                                continue
                            days_map = {"1 Oy": 30, "3 Oy": 90, "1 Yil": 365, "Umrbod": 36500}
                            days = days_map.get(pname, 30)
                            exp = "LIFETIME" if days >= 36500 else (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
                            key = generate_secure_license_key(mid, pname)
                            conn.execute(
                                "INSERT INTO licenses (license_key, owner_name, machine_id, plan_name, plan_days, status, expires_at) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?)",
                                (key, cname, mid, pname, days, exp),
                            )
                            conn.execute("UPDATE payments SET status = 'APPROVED', assigned_key = ? WHERE id = ?", (key, pid))
                            conn.commit()
                            requests.post(f"{base}/sendMessage", json={
                                "chat_id": cid, "parse_mode": "HTML",
                                "text": f"✅ Tasdiqlandi!\nMijoz: <b>{cname}</b> ({pname})\nKalit: <code>{key}</code>"
                            }, timeout=10)
                            # Mijozning TG chatiga ham yuborish (agar saqlangan bo'lsa)
                            tg_target = user_machine_id.get(f"tg_{mid}") or (mid if mid.isdigit() else None)
                            if tg_target:
                                requests.post(f"{base}/sendMessage", json={
                                    "chat_id": tg_target, "parse_mode": "HTML",
                                    "text": f"🎉 <b>Obunangiz tasdiqlandi!</b>\n📦 Tarif: <b>{pname}</b>\n🔑 Kalit: <code>{key}</code>\n📅 Muddat: <b>{exp}</b>"
                                }, timeout=10)
                        conn.close()
                    elif cid == admin_cid and data.startswith("pay_no:"):
                        pid = int(data.split(":", 1)[1])
                        conn = get_conn()
                        prow = conn.execute("SELECT screenshot_path, machine_id FROM payments WHERE id = ?", (pid,)).fetchone()
                        if prow and prow[0] and os.path.exists(prow[0]):
                            try:
                                os.remove(prow[0])
                            except Exception:
                                pass
                        conn.execute("DELETE FROM payments WHERE id = ? OR status = 'REJECTED'", (pid,))
                        conn.commit()
                        conn.close()
                        if prow and prow[1]:
                            _notify_client_tg(prow[1], f"❌ To'lov #{pid} rad etildi. Iltimos, chekni tekshirib qayta yuboring.")
                        requests.post(f"{base}/sendMessage", json={"chat_id": cid, "text": f"❌ To'lov #{pid} rad etildi va o'chirildi."}, timeout=10)
                    continue

                msg = upd.get("message")
                if not msg:
                    continue
                uid = str(msg["from"]["id"])
                uname = msg["from"].get("username")
                cname = f"@{uname}" if uname else msg["from"].get("first_name", "Mijoz")
                txt = (msg.get("text") or "").strip()

                if txt.startswith("/start"):
                    parts = txt.split(maxsplit=1)
                    if len(parts) > 1 and parts[1].strip().upper().startswith("MJ-"):
                        mid_val = parts[1].strip().upper()
                    else:
                        mid_val = f"TG-{uid}"
                    user_machine_id[uid] = mid_val
                    user_machine_id[f"tg_{mid_val}"] = uid
                    _save_tg_user(mid_val, uid)
                    _send_tariffs_msg(base, uid, st, mid_val)

                elif txt.upper().startswith("MJ-") and len(txt) <= 24:
                    mid_val = txt.upper()
                    user_machine_id[uid] = mid_val
                    user_machine_id[f"tg_{mid_val}"] = uid
                    _save_tg_user(mid_val, uid)
                    _send_tariffs_msg(base, uid, st, mid_val)

                elif msg.get("photo"):
                    fid = msg["photo"][-1]["file_id"]
                    gf = requests.get(f"{base}/getFile", params={"file_id": fid}, timeout=10).json()
                    fpath = gf.get("result", {}).get("file_path", "")
                    if fpath:
                        img_bytes = requests.get(f"https://api.telegram.org/file/bot{token}/{fpath}", timeout=15).content
                        fname = f"pay_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
                        dest = os.path.join(UPLOAD_DIR, fname)
                        with open(dest, "wb") as f:
                            f.write(img_bytes)
                        mid_val = user_machine_id.get(uid, f"TG-{uid}")
                        user_machine_id[f"tg_{mid_val}"] = uid
                        _save_tg_user(mid_val, uid)
                        chosen_plan = user_selected_plan.get(uid, "1 Oy")
                        conn = get_conn()
                        cur = conn.cursor()
                        cur.execute(
                            "INSERT INTO payments (client_name, machine_id, plan_name, screenshot_path, status) VALUES (?, ?, ?, ?, 'PENDING')",
                            (cname, mid_val, chosen_plan, dest),
                        )
                        pid = cur.lastrowid
                        conn.commit()
                        conn.close()
                        user_wait_receipt.discard(uid)
                        requests.post(f"{base}/sendMessage", json={
                            "chat_id": uid, "parse_mode": "HTML",
                            "text": f"✅ Chek qabul qilindi! (Tarif: <b>{chosen_plan}</b>)\nAdmin tasdiqlagach kalit shu yerga yuboriladi."
                        }, timeout=10)
                        admin_cid = st.get("admin_chat_id", "").strip()
                        if admin_cid:
                            kb = {"inline_keyboard": [[
                                {"text": f"✅ Tasdiqlash ({chosen_plan})", "callback_data": f"pay_ok:{pid}"},
                                {"text": "❌ Rad etish", "callback_data": f"pay_no:{pid}"}
                            ]]}
                            with open(dest, "rb") as pf:
                                requests.post(
                                    f"{base}/sendPhoto",
                                    data={
                                        "chat_id": admin_cid,
                                        "caption": f"💳 <b>Yangi to'lov #{pid}</b>\n👤 {cname}\n💻 Qurilma: <code>{mid_val}</code>\n📦 Tarif: <b>{chosen_plan}</b>",
                                        "parse_mode": "HTML",
                                        "reply_markup": __import__("json").dumps(kb),
                                    },
                                    files={"photo": pf},
                                    timeout=15,
                                )

                elif uid in user_wait_receipt and txt:
                    mid_val = user_machine_id.get(uid, f"TG-{uid}")
                    user_machine_id[f"tg_{mid_val}"] = uid
                    _save_tg_user(mid_val, uid)
                    chosen_plan = user_selected_plan.get(uid, "1 Oy")
                    conn = get_conn()
                    cur = conn.cursor()
                    cur.execute(
                        "INSERT INTO payments (client_name, machine_id, plan_name, screenshot_path, status) VALUES (?, ?, ?, ?, 'PENDING')",
                        (cname, mid_val, chosen_plan, f"CHEK_TEXT:{txt}"),
                    )
                    pid = cur.lastrowid
                    conn.commit()
                    conn.close()
                    user_wait_receipt.discard(uid)
                    requests.post(f"{base}/sendMessage", json={
                        "chat_id": uid,
                        "text": "✅ Chek raqami qabul qilindi! Admin tasdiqlashini kuting."
                    }, timeout=10)
                    admin_cid = st.get("admin_chat_id", "").strip()
                    if admin_cid:
                        kb = {"inline_keyboard": [[
                            {"text": f"✅ Tasdiqlash ({chosen_plan})", "callback_data": f"pay_ok:{pid}"},
                            {"text": "❌ Rad etish", "callback_data": f"pay_no:{pid}"}
                        ]]}
                        requests.post(f"{base}/sendMessage", json={
                            "chat_id": admin_cid, "parse_mode": "HTML",
                            "text": f"💳 <b>Yangi to'lov #{pid} (Matn/Chek)</b>\n👤 {cname}\n💻 Qurilma: <code>{mid_val}</code>\n📦 Tarif: <b>{chosen_plan}</b>\n🧾 Chek: <code>{txt}</code>",
                            "reply_markup": __import__("json").dumps(kb),
                        }, timeout=10)
        except Exception:
            time.sleep(5)


@app.on_event("startup")
def _start_obuna_poller():
    threading.Thread(target=_tg_obuna_poller, daemon=True).start()


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8090)