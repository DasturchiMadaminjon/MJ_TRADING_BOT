# 🧬 OBUNA VA LITSENZIYA TIZIMI — SUN'IY INTELLEKT UCHUN GENETIK KOD (MASTER PROMPT)

Quyidagi tayyor **Master Prompt** ni istalgan sun'iy intellektga (Gemini, Claude, ChatGPT, Cursor) berib, faqat `[LOYIHA_NOMI]` va `[PREFIKS]` ni almashtirish orqali xuddi shu **Obuna + Litsenziya + Telegram Bot + Desktop & Android Mobil (Kivy APK)** tizimini noldan qurdirishingiz mumkin.

## 📋 NUSXALAB BERILADIGAN PROMPT (AI UCHUN GENETIK KOD)

```text
Sen professional Python Full-Stack (FastAPI + SQLite + Tkinter + Kivy/Buildozer + Telegram Bot API) dasturchisan.
Mening yangi "[LOYIHA_NOMI]" dasturim uchun tayyor, xatosiz va himoyalangan "Obuna va Litsenziya Tizimi"ni (Subscription & Licensing Engine) quyidagi aniq arxitektura ("genetik kod") asosida yaratib ber:

### 1. TIZIM TARKIBI (5 TA ASOSIY MODUL + BUILDOZER SPEC)
1. `license_server.py` — FastAPI (port 8090) + SQLite (`logs/license_server.db`) + ichki Telegram Obuna Boti polleri (alohida daemon thread).
2. `mj_trading_admin.py` — Desktop Tkinter Admin Paneli (dark theme `#0F172A`, `#1E293B`, `#10B981`).
3. `mj_trading_client.py` — Desktop Tkinter Mijoz Ilovasi (Machine ID bog'lash, obuna tekshirish, shaxsiy kalitlarni `.env` ga saqlash).
4. `mj_admin_mobile.py` — Android Kivy Mobil Admin Paneli (Desktop adminning to'liq kloni: chek rasmini ko'rish, tasdiqlash/rad etish, yangi kalit yaratish, bekor qilish/o'chirish, sozlamalar).
5. `mj_client_mobile.py` — Android Kivy Mobil Mijoz Ilovasi (Qurilma ID, aktivatsiya, botga o'tish, tarif tanlab chek yuklash, shaxsiy kalitlar).
6. `buildozer_client_spec.txt` va `buildozer_admin_spec.txt` — Android `.apk` yig'ish uchun Buildozer konfiguratsiyalari (`android.*` kalitlari `[app]` bo'limida, `android.accept_sdk_license = True`).

### 2. MA'LUMOTLAR BAZASI (`logs/license_server.db` — SQLite)
- `licenses`: `license_key` (PK, format: `[PREFIKS]-XXXX-XXXX-CCCC`), `owner_name`, `machine_id`, `plan_name` (`1 Oy`, `3 Oy`, `1 Yil`, `Umrbod`), `plan_days`, `status` (`ACTIVE`, `BLOCKED`), `expires_at` (`YYYY-MM-DD` yoki `LIFETIME`), `created_at`.
  *Qoida*: `REVOKED` / o'chirilgan kalitlar bazada saqlanmaydi — `DELETE FROM licenses` bilan butunlay o'chiriladi.
- `payments`: `id` (PK), `client_name`, `machine_id`, `plan_name`, `screenshot_path`, `status` (`PENDING`, `APPROVED`), `assigned_key`, `created_at`.
  *Qoida*: Rad etilgan (`REJECTED`) to'lovlar bazadan ham, diskdagi `payments/` skrinshot fayli bilan birga butunlay o'chiriladi.
- `server_settings`: `key` (PK), `value` — `price_1m`, `price_3m`, `price_1y`, `price_lifetime`, `card_number`, `card_owner`, `admin_username`, `admin_email`, `admin_chat_id`, `tg_bot_token`, `bot_url`, `public_server_url`.
- `tg_users`: `machine_id` (PK), `tg_chat_id`, `updated_at` — mijoz qaysi paneldan tasdiqlansa ham Telegram orqali kalitni yetkazish uchun.

### 3. QURILMA ID VA HMAC-SHA256 KALIT GENERATSIYASI
- Qurilma ID: `[PREFIKS]-` + 10 ta katta hex belgi (masalan: `MJ-14C29C7824`).
- Litsenziya kaliti: `generate_secure_license_key(machine_id, plan_name)` — `secrets.token_hex(2)` (2 ta 4-belgili blok) + `HMAC-SHA256(ADMIN_SECRET, f"{p1}-{p2}:{plan_name}")[:4]` nazorat imzosi: `[PREFIKS]-XXXX-XXXX-CCCC`.
- Har bir `license_key` faqat bitta `machine_id` ga bog'lansin (`verify` paytida bo'sh bo'lsa biriktirilsin, boshqa qurilmadan kelganda rad etilsin).

### 4. FASTAPI ENDPOINTLAR (`license_server.py`)
- Ochiq API:
  - `GET /api/config` — tariflar, karta, `bot_url`, `admin_username`, `admin_email`, `public_server_url`.
  - `POST /api/verify` va `POST /api/activate` (`license_key`, `machine_id`) — tekshiradi, `machine_id` ga bog'laydi, muddatni qaytaradi.
  - `POST /api/upload_receipt` va `POST /api/payment` (multipart: `client_name`, `machine_id`, `plan_name`, `file`) — chek rasmini `payments/` ga saqlaydi, `payments` ga yozadi va adminga Telegram bildirishnoma yuboradi.
- Admin API (`X-Admin-Secret` header himoyasi bilan):
  - `GET /admin/settings` va `POST /admin/settings` (`{"settings": {...}}`)
  - `GET /admin/payments`, `GET /admin/payments/image/{payment_id}`, `POST /admin/payments/approve` (`{"payment_id": int}`), `POST /admin/payments/reject` (`{"payment_id": int}` — to'lov va rasmni o'chiradi)
  - `GET /admin/licenses`, `POST /admin/licenses/create`, `POST /admin/licenses/status` (`REVOKED` bo'lsa o'chiradi, `BLOCKED`/`ACTIVE` bo'lsa yangilaydi), `POST /admin/licenses/delete` (`{"license_key": str}` — butunlay o'chiradi).

### 5. TELEGRAM OBUNA BOTI (`license_server.py` ichida `getUpdates` poller)
- Obuna boti tokeni (`tg_bot_token`) asosiy bot tokenidan (`TELEGRAM_BOT_TOKEN`) alohida bo'lishi shart.
- `/start <MACHINE_ID>` kelganda `tg_users` ga saqlaydi, tariflar + karta + **6 ta inline tugma** (`1 Oy`, `3 Oy`, `1 Yil`, `Umrbod`, `Chek yuborish`, `Admin bilan bog'lanish`) chiqaradi.
- Chek rasmi yoki matn kelganda adminga `✅ Tasdiqlash` (`pay_ok:{pid}`) va `❌ Rad etish` (`pay_no:{pid}`) tugmalari bilan yuboradi.
- Tasdiqlanganda (Telegramdan ham, Admin ilovadan ham) mijozga `tg_users` orqali tayyor kalit yuboriladi; rad etilganda to'lov va skrinshot o'chiriladi.

### 6. MAJBURIY TEXNIK HIMOYA QOIDALARI
1. `normalize_server_url()`: `0.0.0.0` ni `127.0.0.1` ga o'girsin (`WinError 10049` oldini olish), IP/localhost uchun `http://`, domen uchun `https://` qo'shsin.
2. `normalize_bot_url()` va `admin_username`: `https://t.me/` va `@` prefikslarini tozalasin (`BUTTON_URL_INVALID` xatosi chiqmasligi uchun).
3. Kivy ilovalarida barcha UI o'qish/saqlash asosiy oqimda bajarilsin, tarmoq so'rovlari esa `threading.Thread` ichida ishlasin; `Clock.schedule_once` da lambda o'zgaruvchilari (`_err=err_msg`) majburiy bog'lansin.
4. Windows'da `tadbiko.uz` ulanmasa avtomatik `http://127.0.0.1:8090` fallback va `ensure_local_license_server()` ishlasin.
```