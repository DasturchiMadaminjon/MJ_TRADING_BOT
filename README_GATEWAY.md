# AI Gateway v2.5.1

MT5 robotlari (MultiPairPro, Gemini SMC Titan V22.5, SOLUSD) signalini AI orqali baholaydigan FastAPI server.

## Ishga tushirish
    start_gateway.bat            (yoki)   python ai_gateway.py
Tekshirish: http://127.0.0.1:8000/health  (modellar, eskirgan model, takroriy .env kalitlari, Claude CLI holati)

## Testlar (internet va kalit kerak emas)
    python -m pytest -q
    python check_providers.py            # haqiqiy provayderlarni jonli sinash (kalit kerak)
    python check_providers.py claude_cli # faqat kalitsiz Claude CLI vaqtini o'lchash
`pytest.ini` eski ochilgan papkalarni (`gateway_v*`) va `.venv` ni yig'ishdan chiqarib tashlaydi ("import file mismatch" xatosi chiqmasligi uchun).
Linux/macOS dagi soxta-CLI jarayon testlari Windows da o'tkazib yuboriladi (skip); Windows buyruqlari sof funksiyalar bilan sinaladi.

## Kalitsiz Claude CLI (claude_cli)
- Oldin terminalda bir marta `claude` ni ishga tushirib hisobingizga kiring (OAuth).
- Gateway CLI ni `ANTHROPIC_API_KEY`siz, asinxron jarayon sifatida ishga tushiradi (server qotmaydi).
- Vaqt tugasa YOKI tashqi byudjet bekor qilsa jarayon daraxti to'xtatiladi (Windows: `taskkill /T /F`).
- CLI sekin ishga tushadi: `python check_providers.py claude_cli` da `[SEKIN]` chiqsa, uni `PROVIDER_PRIORITY` oxiriga qo'ying.

## MT5 ulanish sinovi (signal kutmasdan): GatewayTest.mq5
1. `GatewayTest.mq5` ni `MQL5\Scripts` ga qo'ying (MT5: File > Open Data Folder), MetaEditor da **F7**.
2. MT5: Tools > Options > Expert Advisors > "Allow WebRequest for listed URL" ga `http://127.0.0.1:8000` ni qo'shing.
3. Gateway ishlab turgan holda skriptni grafikka tashlang (Navigator > Scripts). Natija: Experts jurnali, `[GWTEST]` qatorlari.
4. Qadamlar: `/health` (gateway + AI provayderlar + Telegram), `/evaluate` (robot formatidagi so'rov, AI chaqiriladi),
   `/trade-event`, `/test-telegram`. Telegramga 3 ta xabar boradi; ikkitasida `TEST-` belgisi bor. Savdo ochilmaydi.
5. Xato kodlari jurnalda tushuntiriladi: 4014 = WebRequest ruxsati yo'q, 5201 = gateway ishlamayapti, 5202 = vaqt tugadi.
Shartnoma testi: `pytest test_gateway_script.py -v` (skript shu papkada bo'lsa; JSON shablonlari fayldan o'qiladi).
Strategy Tester da `WebRequest` ishlamaydi: sinov faqat jonli/demo grafikda.

## Ilova ko'rinishida ishga tushirish (exe yoki IDE)

**A) Bitta `.exe` (PyInstaller).** Papkada (`D:\Treiding`) `build_exe.bat` ni ikki marta bosing yoki:

```
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --name ai_gateway --collect-submodules uvicorn ai_gateway.py
```

- Natija `dist\ai_gateway.exe` (bat uni shu papkaga ko'chiradi). Ishga tushirish: ikki marta bosing yoki `.\ai_gateway.exe`. Log oynasi ochiq turadi.
- `.env` va `trade_ai_logs.jsonl` **exe turgan papkada** bo'ladi. `.env` ni dist ichiga nusxalamang: faqat exe ni `.env` yoniga qo'ying.
- `ai_gateway.py` o'zgarsa, exe avtomatik yangilanmaydi: `build_exe.bat` ni qayta ishga tushiring (avval ishlayotgan gateway'ni yoping).
- Birinchi ishga tushish bir necha soniya olishi mumkin (bitta fayl vaqtinchalik papkaga ochiladi). Antivirus/SmartScreen imzosiz exe ga ogohlantirish bersa, papkani istisnoga qo'shing yoki `--onefile` o'rniga `--onedir` ishlating (tezroq ochiladi, ogohlantirish kamroq).
- Port 8000 band bo'lsa: `Get-NetTCPConnection -LocalPort 8000 -State Listen` bilan egasini toping va to'xtating.

**B) IDE.** VS Code: `Ctrl+Shift+P` -> *Python: Select Interpreter* -> `.venv\Scripts\python.exe`, `ai_gateway.py` ni oching va **F5** (yoki terminalda `.venv\Scripts\python ai_gateway.py`). PyCharm: *Settings -> Python Interpreter -> Add -> Existing* -> `.venv\Scripts\python.exe`, keyin `ai_gateway.py` ustida o'ng tugma -> *Run*.

## Arxitektura (qisqa)
`/evaluate` -> rule_guard (qat'iy qoidalar, AI chaqirilmaydi) -> provayderlar zanjiri (umumiy byudjet `AI_TOTAL_BUDGET_SEC` < robot kutish vaqti) -> `build_decision` -> log + Telegram (fonda).
Provayderlar: groq, claude_cli, gemini, openrouter, claude (`PROVIDER_CALLERS`). Xato bergan provayder 15 s (429 da 60 s) chetlab o'tiladi.

## O'zgarishlar
| Versiya | O'zgarish |
|---------|-----------|
| 2.5.1+ | `.exe` yig'ish: `build_exe.bat`, `resolve_base_dir()` (exe da `.env` va log exe papkasida), `test_gateway_frozen.py` |
| 2.5.1+ | `GatewayTest.mq5` (MT5 ulanish sinovi) va `test_gateway_script.py` qo'shildi (gateway kodi o'zgarmadi) |
| 2.5.1 | claude_cli: bekor qilishda va Windows `.cmd` o'ramida jarayon daraxti tozalanadi; `.env` takroriy kalitlari ogohlantiriladi (/health, log); `telegram_check_endpoint` qayta nomlandi (pytest `test_` deb yig'masin); byudjet ogohlantirishi CLI bilan yashirilmaydi |
| 2.5.0 | claude_cli (kalitsiz OAuth) provayderi |
| 2.4.x | model nomlari, SL oralig'i, eskirgan model ogohlantirishi |
