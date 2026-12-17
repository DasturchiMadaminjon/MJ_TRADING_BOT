# MJ_TRADING_BOT (Titan V27.2 A+ MASTER ENGINE)

**MJ_TRADING_BOT** — Smart Money Concepts (SMC) tahlili, **Gemini + Claude** Dual AI tasdiqlashi, **MetaTrader 5** jonli savdo boshqaruvi, **yopiq Telegram kanal analizi** va **Obuna & Litsenziya ekotizimi**ni (Desktop + Android APK) birlashtirgan professional trading tizimi.

## Asosiy Imkoniyatlar
- **SMC & Avto-Savdo**: BOS, FVG, OrderBlock, Liquidity, 1-klik va avto-savdo (`Sifat` darajasi bilan sinxron), Auto-Breakeven va 50% Partial Close.
- **Dual AI + Real-Time Qidiruv**: Gemini va Claude AI provayderlari, fail-safe fallback, CBU.uz valyuta kurslari, ob-havo va DuckDuckGo real-time qidiruvi (`web_search.py`).
- **Yopiq Telegram Kanal Analizi**: `Telethon` orqali yopiq/ochiq kanallar va `result.json` tarixini tahlil qilish (`📡 Kanal Analizi`).
- **Robotlar Boshqaruvi (`MT5_EA` & `PYTHON`)**: Har bir robot uchun alohida `Magic Number`, 7 kunlik P&L hisoboti, pauza/faollashtirish va pozitsiyalarni yopish.
- **Obuna & Litsenziya Tizimi**:
  - `license_server.py` — FastAPI (port `8090`), SQLite (`logs/license_server.db`), HMAC-SHA256 kalitlar (`MJ-XXXX-XXXX-CCCC`) va ichki Telegram Obuna Boti.
  - Desktop ilovalar (`mj_trading_admin.py`, `mj_trading_client.py`) va Android Kivy mobil ilovalari (`mj_admin_mobile.py`, `mj_client_mobile.py`).

## Tezkor Ishga Tushirish (Windows)

1. **Kutubxonalarni o'rnatish**:
   ```powershell
   .\.venv_311\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. **Konfiguratsiya (`.env`)**:
   ```env
   TELEGRAM_BOT_TOKEN=...
   TELEGRAM_CHAT_ID=...
   GEMINI_API_KEYS=key1,key2
   CLAUDE_API_KEY=sk-ant-...
   ```

3. **Botni va Litsenziya Serverini ishga tushirish**:
   ```powershell
   .\bot.bat
   .\.venv_311\Scripts\python.exe license_server.py
   .\.venv_311\Scripts\python.exe mj_admin_mobile.py
   ```

## Testlarni Yurgizish
```powershell
.\.venv_311\Scripts\python.exe -m pytest tests/ -v
```

## Genetik kod (loyiha xaritasi)
`GENETIK_KOD.md` -- dasturni noldan qayta yozish uchun hujjat. Kodni o'zgartirgach:
```powershell
.\.venv_311\Scripts\python.exe scripts\genetic_index.py --write
```
`.env.example` ni `.env` ga nusxalab, qiymatlarni faqat shu yerga yozing.

## Xavfsizlik
`.env`, `*.db`, `*.session`, `payments/`, `mj_*_config.json` va maxfiy kalit fayllari `.gitignore` orqali himoyalangan va GitHub'ga yuklanmaydi.
