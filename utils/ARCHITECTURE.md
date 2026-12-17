# TITAN V27.2 SMC — Tizim Arxitekturasi 🦾

## 1. Umumiy Arxitektura
Titan V27.2 modulli va asinxron arxitekturaga ega bo'lib, Python 3.9+ va `asyncio` kutubxonasiga asoslangan. Tizim AWS EC2 muhitida 24/7 avtonom ishlashga mo'ljallangan.

## 2. Asosiy Modullar
- **`bot.py`**: Markaziy boshqaruvchi. Skanerlash sikli, Telegram interfeysi va boshqa modullarni bog'laydi.
- **`core/indicator.py`**: Matematik mantiq. OHLCV ma'lumotlarini tahlil qilib, SMC signallarini (BOS, FVG, OB) generatsiya qiladi.
- **`utils/ai_engine.py`**: Vision va Validation. Gemini API orqali signallarni vizual tahlil qiladi va tasdiqlaydi.
- **`utils/exchange.py`**: Ma'lumotlar manbasi. `yfinance` orqali bloklanmagan holda ma'lumotlarni asinxron yuklaydi.
- **`core/manager.py`**: Bitimlarni boshqarish. Risk management, position sizing va natijalarni nazorat qilish.
- **`utils/spread_guard.py`**: Spread tekshiruvi (sof funksiyalar). Forex/oltin — pip, kripto/indeks — SL masofasining ulushi. `MT5Client.check_spread_ex()` shuni chaqiradi.
- **`utils/position_sizer.py`**: Signal xabaridagi "Position Sizing" qatori. Lot pastga yaxlitlanadi, minimal lot sig'masa `below_min`.
- **`utils/telegram_text.py`**: Telegram HTML matnini teglarni buzmasdan bo'lish (xabar 4000, rasm sarlavhasi 1024 UTF-16 birlik).
- **`utils/webhook_guard.py`**: `/webhook` kirishini tekshirish (sof funksiyalar): maxfiy so'z (`secret_matches`, doimiy vaqtli taqqoslash), signal tekshiruvi (`validate_signal`: simvol ro'yxatda, yo'nalish, narx tomonlari), eskirganlik (`is_stale`).
- **`utils/webhook_queue.py`**: Dashboard (Flask oqimi) va bot o'rtasidagi webhook navbati. Bitta qulf va atomik yozuv; `drain()` o'qib bo'shatadi.
- **`utils/signal_gate.py`**: (simvol, yo'nalish) bo'yicha takror to'xtatish oynasi: bir xil setup AI ga va Telegramga qayta-qayta yuborilmaydi.
- **`utils/optimizer_guard.py`**: Genetik optimizator taklifini xavfsiz qo'llash (`decide_min_quality`) va YAML da faqat bitta kalitni atomik yangilash.
- **`utils/timeframes.py`**: Vaqt oynalari (sof funksiyalar). `resolve_htf(base, mtf_cfg)`: skaner oynasidan QAT'IY yuqori oyna (1h -> 4h) yoki `mtf.higher_tf`. `Watcher.htf_timeframe()` va `bot.py` shuni ishlatadi.
- **`utils/outcome.py`**: Virtual signal natijasi (sof funksiyalar). `bars_since`, `bars_needed`, `evaluate_outcome`: signal vaqtidan keyingi shamlarning high/low i; bir shamda SL va TP1 ikkalasi tegsa `LOSS (SL)`.
- **Yahoo yuklash (`utils/exchange.py::_fetch_sync`)**: butun bot bo'yicha bir vaqtda <= 2 ta Yahoo so'rovi (`YAHOO_MAX_CONCURRENT`), 4 urinish va o'sib boruvchi pauza (1/3/6 s + tasodifiy qo'shimcha, qulfdan tashqarida). Yahoo cheklaganda tasodifiy tickerlar "no price data found" bilan yiqilardi; oxirgi sabab warning logida ko'rinadi. Monitor narx ololmasa signal PENDING qoladi va `[MONITOR] ... narx olinmadi` yoziladi.
- **`utils/signal_reconcile.py`**: MT5 deal tarixidan signal natijasi (sof funksiyalar). `build_closed_positions`, `match_signal` (symbol + yo'nalish + vaqt oynasi + kirish narxi yaqinligi, bitta pozitsiya bitta signalga), `classify` (`WIN/LOSS/BE (MT5)` + haqiqiy yopilish narxidan R), `estimate_server_offset` (broker server vaqti), `result_icon`.
- **`utils/risk_guard.py`**: MT5 qo'shimcha risk to'siqlari (sof funksiyalar): `day_budget_check` (kunlik byudjet), `total_risk_check` + `open_risk_total` (umumiy ochiq risk), `parse_pct`. `MT5Client.open_trade` chaqiradi.
- **`utils/risk_settings.py`** va **`scripts/risk_guard_settings.py`**: risk sozlamalarini tekshirib ko'rish/o'zgartirish (`daily_dd`, `max_risk`, `open_risk`, `precheck`).
- **`utils/install_check.py`** va **`scripts/check_install.py`**: o'rnatishni tekshirish (yetishmayotgan fayl -> qaysi zip, eski versiya belgisi, `import bot` xatosi, paketlar, `.env` kalit NOMLARI, `watchdog.py`). Hech narsani o'zgartirmaydi, qiymatlarni chop etmaydi.


## 3.1 AI Provayder Arxitekturasi (Sprint 14)
Tizim ikkita AI provayderini qo'llab-quvvatlaydi:
- **Gemini** (default) — GEMINI_API_KEYS orqali
- **Claude** (ixtiyoriy) — CLAUDE_API_KEY orqali

Fail-safe kafolati: Claude xatoga uchrasa yoki kalit yo'q bo'lsa — Gemini avtomatik ishga tushadi.

| O'zgaruvchi | Majburiy | Tavsif |
|-------------|----------|--------|
| GEMINI_API_KEYS | Ha | Vergul bilan ajratilgan Gemini kalitlar |
| CLAUDE_API_KEY | Yo'q | Anthropic Claude kaliti (ixtiyoriy) |

## 3. Asinxron Butunlik (Async Integrity) ⚡
Tizimning barcha CPU-intensive va I/O amallari blocking bo'lmasligi shart:
- Tarmoq so'rovlari (`yfinance`) alohida `run_in_executor` poolda bajariladi.
- Grafik chizish (`matplotlib`) event loopni bloklamasligi uchun fonda ishlaydi.
- Har bir modul `tests/test_async_integrity_tdd.py` orqali tekshiriladi.

## 4. TDD (Test-Driven Development) — Xavfsizlik Kamari 🛡
Har bir yangi funksiya quyidagi qatlamlar orqali o'tadi:
1. **Unit Tests**: Alohida funksiyalarni tekshirish.
2. **Integration Tests**: Modullararo aloqani tekshirish.
3. **Async Integrity Tests**: Asinxron butunlikni tasdiqlash.

## 5. Xatoliklarga chidamlilik (Resilience)
- **Watchdog**: Bot to'xtab qolsa, uni 30 soniya ichida qayta ishga tushiradi.
- **Deduplication**: Bir xil signallar 30 daqiqa ichida qayta yuborilishi bloklanadi.
- **Smart Chunking**: Telegram'ning 4000 belgilik limiti uchun aqlli (abzaslar bo'yicha) bo'laklash tizimi. Ochiq teg bo'lak oxirida yopilib, keyingisida qayta ochiladi (`utils/telegram_text.split_html`).
- **Rasm sarlavhasi**: 1024 dan oshsa, sig'magan qismi alohida xabar bo'lib yuboriladi (`split_caption`); klaviatura rasmda qoladi.
- **Yuborish fallback'lari**: 400 "can't parse entities" — oddiy matn bilan qayta yuboriladi; 429 — `retry_after` kutiladi; 502/503/504 — qayta urinish.
- **HTML Sanitization**: AI javoblaridagi maxsus belgilarni (&, <, >) Telegram HTML parseri uchun avtomatik escape qilish.
- **AI Fail-Safe Fallback**: Claude xatoga uchrasa, Gemini ga avtomatik o'tish (Sprint 14).
- **AI Self-Healing**: AI javobi chala qolsa (missing [TAMOM]), uni avtomatik aniqlash va qayta generatsiya qilish.

## 6. Logging va Monitoring 🪵
- Barcha amallar `logs/` papkasida qayd etiladi.
- Har bir signal uchun unique Hash yaratilib, loglarda kuzatib boriladi.

## 7. Muhim Qoidalar (Invariants) 🔐
- XAU/USD narx ma'lumotlari har doim `GC=F` (Yahoo Finance Gold Futures) tickeridan yuklanadi, chunki `XAUUSD=X` spot delist bo'lgan.
- Foydalanuvchi umumiy chatda biron instrumentni (masalan: XAU/USD, BTC/USDT) so'rasa, bot dinamik ravishda buni aniqlab real-time narxlarni AI promptiga kiritishi shart.
- Har qanday so'rov `auth_manager.py` orqali `access_mode` tekshiruvidan o'tishi shart.
- Spread BTC/ETH/SOL kabi kripto va indekslar uchun **pip bilan o'lchanmaydi**: MT5 `spread` point'da keladi, kriptoda 1 point = $0.01 (4000 point = $40). Ular `mt5_max_spread_sl_pct` (standart 10%) bilan SL masofasiga nisbatan baholanadi; forex/oltin `mt5_max_spread_pips` (standart 3.5).
- Hajm hech qachon rejalashtirilgan riskdan oshmaydi: `position_sizer` ham, `lot_sizing` ham lotni PASTGA yaxlitlaydi. Minimal lot sig'masa lot "ko'tarilmaydi" — signalda ogohlantirish chiqadi.
- Bot tokeni log va konsolga chiqmaydi (`TelegramNotifier._redact`): Bot API URL'i token'ni o'z ichiga oladi.
- `/webhook` faqat `WEBHOOK_SECRET` (muhit o'zgaruvchisi) bilan ishlaydi; o'rnatilmagan bo'lsa 503. Navbatdagi yozuv `validate_signal` dan o'tadi, 300 soniyadan eski bo'lsa tashlanadi, PANIC rejimida navbatga tegilmaydi.
- Dashboard paroli faqat `DASHBOARD_PASSWORD` (yoki `web.password`) dan olinadi; eski `gemini2024` rad etiladi. Sessiya kaliti `DASHBOARD_SECRET_KEY` yoki tasodifiy.
- Yangilik bloki holatsiz: `NewsWatcher.blocking_events(symbol)` oyna ichida har chaqiruvda qaytaradi va AI chaqirilishidan OLDIN tekshiriladi. `check_upcoming_news()` esa faqat bir martalik ogohlantirish uchun.
- Signal tartibi: yangilik bloki -> `SignalGate` -> AI. AI xatosi ("❌ ...") rad etish emas: darvoza ochiladi, signal keyingi skanerda qayta tekshiriladi.
- AI hukmi `parse_verdict()` bilan o'qiladi (eng birinchi belgi hal qiladi); "RAD ETILDI ... TASDIQLANDI" va "NOT APPROVED" rad etiladi.
- Natija nomlari (`WIN`, `WIN (TP1)`, `LOSS (SL)`) `DatabaseManager._result_class` orqali bir xil o'qiladi; WIN ning R qiymati signalning haqiqiy TP1/SL masofasidan olinadi. Natija faqat PENDING signalga yoziladi.
- Genetik optimizator sozlamani jim o'zgartirmaydi: sukut bo'yicha faqat taklif (`smc.genetic_autoapply: false`).
- Robot jarayonlari bot sirlarini (token, parol, API kalit) meros qilmaydi; to'xtatishda PID buyruq qatori robot fayliga mos kelmasa jarayon o'ldirilmaydi.
- Holat fayllari (`bot_state.json`, `extras_state.json`) vaqtinchalik fayl orqali atomik yoziladi.
- Pivot (fractal) `swing_len` sham keyin tasdiqlanadi va keyin o'zgarmaydi (qayta chizilmaydi). Pivot topilmasa daraja `None`: BOS/sweep berilmaydi (hech qachon `0` bilan solishtirilmaydi).
- Yuqori oyna (MTF) skaner oynasidan qat'iy yuqori bo'lishi shart (`timeframes.AUTO_HTF`); `mtf.enabled: false` bo'lsa yuklanmaydi.
- Skanerlash parallel (`scan.concurrency`), har simvol o'z `try/except` ida: bitta simvol xatosi siklni to'xtatmaydi.
- Virtual signal natijasi signal vaqtidan keyingi 15m shamlarning high/low i bo'yicha; bir shamda ikkala daraja tegsa natija `LOSS (SL)` (konservativ).
- Signal natijasi MT5 dagi HAQIQIY yopilgan bitimdan ustun: `GeminiBot._reconcile_signals_with_mt5` har monitor siklida (virtual tekshiruvdan oldin) PENDING signalni mos MT5 pozitsiyasi bilan yopadi. SL qo'lda o'zgartirilgan bitimda ham natija haqiqiy yopilish narxidan (R) olinadi. Bir MT5 pozitsiya (`signals.mt5_ticket`) faqat bitta signalga bog'lanadi; mos bitim topilmasa yoki MT5 ulanmagan bo'lsa virtual monitor ishlayveradi.
- Price alert darajani KESIB o'tilganda (1m high/low) yoki 0.1% yaqinlikda ishlaydi va bir marta xabar beradi; holat (`_alert_state`) alert o'chirilganda tozalanadi.
- MT5 `open_trade` tartibi: ulanish -> kunlik zarar limiti -> spread -> bitta savdo riski -> ($SL / min masofa) YAKUNIY SL bo'yicha risk qayta -> kunlik byudjet (`mt5_daily_dd_precheck`) -> umumiy ochiq risk (`mt5_max_open_risk_pct`, standart 6%) -> `order_send`. Pozitsiyalarni o'qib bo'lmasa savdo bloklanadi (xavfsiz tomonga). Hamma limitda `0` = o'chiq (`mt5_daily_dd_pct` va `mt5_max_risk_pct` dan tashqari: ular `> 0`).

## 8. O'zgarishlar Tarixi
| Sprint 13 | User Management & Access Control | Foydalanuvchilar ro'yxatga olish, whitelist/blacklist, dinamik admin havola va qo'shimcha matn sozlamalari |
| 2026-07-17 | Sprint 14 | Dinamik AI Provayder: Gemini/Claude almashish, fail-safe fallback, Telegram tugmasi |
| Sana | O'zgarish | Muallif |
|------|-----------|---------|
| 2026-05-26 | Umumiy chat fallbackda XAU/USD va boshqa instrumentlar uchun dinamik simbol aniqlash qo'shildi. bot.py dagi 'elif sig:' indent bugi to'g'irlandi. | Antigravity AI |
| 2026-06-04 | Gemini AI takroriy javoblar berishi (unbracketed TAMOM) bartaraf etildi va testlar yangilandi. | Antigravity AI |
| 2026-06-04 | Google Search grounding (internet qidiruvi) AI Engine ga qo'shildi hamda Fundamental tahlil promptidagi query xatosi to'g'irlandi. | Antigravity AI |
| 2026-06-05 | General chat va mentor_qa prompts shartlari optimizatsiya qilindi (OHLC jadvali yo'q bo'lganda DIQQAT ko'rsatmasi yuborilmaydi). | Antigravity AI |
| 2026-12-10 | Xavfsizlik va ishonchlilik to'lqini: `/webhook` autentifikatsiyasi va tekshiruvi, dashboard paroli/sessiya kaliti env dan, yangilik bloki (avval hech qachon ishlamagan) endi instrument bo'yicha va AI dan oldin, `SignalGate` bilan takror to'xtatish, AI hukmini aniq o'qish (`parse_verdict`), RAG qidiruvi alohida oqimda va tez, birja keshi va ixtiyoriy yopilgan-sham rejimi, bazada natija/R qiymati va ulanish oqishi tuzatildi, atomik holat yozuvi, robot jarayonlarini xavfsiz boshqarish, Telegram sessiya fayli `chmod 600`, genetik optimizator faqat taklif beradi. | Claude |
| 2026-12-10 | RAG: skanerlangan PDF lar uchun OCR zaxirasi (`utils/ocr_fallback.py`), `_OCR.txt` keshi, indekslashda takrorlarni oldini olish, `build_index` OCR ni alohida oqimda bajaradi. | Claude |
| 2026-12-10 | Kripto signallari "Spread juda katta: 4000 pip" bilan bloklanardi: spread endi instrument turiga qarab baholanadi (`spread_guard`, yangi sozlama `mt5_max_spread_sl_pct`). Position Sizing lotni pastga yaxlitlaydi (BTC 0.004, 0.001 emas). Telegram: teg-xavfsiz bo'lish, sarlavha qoldig'i alohida xabar, parse-entities/429 fallback, tokenni yashirish, `time` import xatosi (`from datetime import time`) tuzatildi. | Claude |
| 2026-12-10 | C to'lqini: pivot kechikishi (2n -> n) va "pivot yo'q = BOS" xatosi, haqiqiy MTF (1h -> 4h), parallel skaner, monitor high/low, alert kesishuvi, MT5 `$SL` risk qayta tekshiruvi + kunlik byudjet + umumiy ochiq risk, `scripts/risk_guard_settings.py`. 143 yangi test. | Claude |
| 2026-12-17 | Signal natijasi MT5 dan: qo'lda o'zgartirilgan SL bilan yopilgan bitim endi PENDING qolmaydi (`utils/signal_reconcile.py`, `signals.mt5_ticket`), statistika oynasida kutilayotgan signallar soni, "Bugungi signallar" belgilari `WIN (TP1)/LOSS (SL)` uchun ham to'g'ri. | Claude |
| 2026-12-17 | MT5 tarix oynasi: `history_window_end()` — barcha `history_deals_get` chaqiruvlarida `date_to` hozirdan 1 kun keyin (broker server soati UTC dan oldinda; kunlik/haftalik zarar chegarasi va statistika oxirgi ~2 soatdagi yopilgan bitimni ko'rmasdi). `get_deals_summary_by_magic` va `close_positions_by_magic` da ulanmagan MT5 tekshiruvi (tuple har doim "haqiqiy" edi). | Claude |
| 2026-12-17 | Yahoo so'rovlariga umumiy cheklov (<= 2 bir vaqtda), sabrli qayta urinish (1/3/6 s) va aniq xato sababi logda; monitorda "narx olinmadi" ogohlantirishi. | Claude |
| 2026-12-10 | O'rnatishni tekshirish: `scripts/check_install.py`. C to'lqini `utils/spread_guard.py` ga tayanadi (u faqat `titan_signal_fix.zip` da): shu zip o'rnatilmasa bot `ImportError` bilan ishga tushmaydi. Skript yetishmayotgan/eski fayllarni zip nomi bilan ko'rsatadi. | Claude |

---
*Titan V27.2 - Barqarorlik, Professionalizm va Yuqori Sifat uchun yaratilgan.*

---

## 9. RAG (Bilim Bazasi) Tizimi 📚

### Arxitektura:
| Komponent | Fayl | Vazifa |
|---|---|---|
| Bilim fayllari | `bilim_bazasi/` | PDF, TXT, DOCX, XLSX kitoblar |
| Vektorli indeks | `vector_db/index.json` | Matn bo'laklari + embedding vektorlari |
| Indeks qurilishi | `build_vectors.py` | `python3 build_vectors.py` buyruq bilan yangilanadi |
| Qidiruv motori | `utils/rag_engine.py` | Cosine similarity (keshli matritsa) orqali eng yaqin matnni topadi |
| OCR zaxirasi | `utils/ocr_fallback.py` | Rasm-PDF sahifalarini `pdftoppm` + `tesseract` bilan o'qiydi, natijani `<nom>_OCR.txt` ga keshlaydi |
| AI bilan bog'lanish | `utils/ai_engine.py → get_analysis()` | `rag_text` → `full_instruction` system prompt sifatida uzatiladi |

### Ishlash mantig'i:
```
Foydalanuvchi savol beradi
    → rag.search(query) → Kitob ichidan eng yaqin matn bo'laklari topiladi
    → full_instruction = persona + "\n\nKontekst: " + rag_text
    → Bu system_instruction sifatida Claude yoki Gemini'ga uzatiladi
    → AI kitob asosida javob beradi
```

### ⚠️ Muhim: Skanerlangan PDF (Scan PDF) muammosi
- `SMC (TRADING DARSLIKLAR).pdf`, `Simple-Trading-Book-2.pdf` va `FIBO_STRATEGY_TEXO_TRADE.pdf` **rasm-PDF** formatida — `pypdf` ulardan matn o'qiy olmaydi.
- **Yechim (avtomatik):** sahifalarning kamida 30% i matnsiz bo'lsa, `rag_engine` OCR zaxirasini ishlatadi (`utils/ocr_fallback.py`). Natija PDF yonidagi `<nom>_OCR.txt` fayliga yoziladi va PDF ning SHA-1 i bilan bog'lanadi: PDF o'zgarmasa OCR qayta ishlamaydi, o'zgarsa kesh eskirgan hisoblanadi.
- **Indeksda** hujjat faqat PDF nomi bilan (`[Manba: kitob.pdf]`) kiradi: PDF yonidagi `_OCR.txt` alohida hujjat sifatida sanalmaydi va foydalanuvchiga ro'yxatda ko'rsatilmaydi. PDF o'chirilsa, `_OCR.txt` oddiy matn fayl sifatida indekslanadi.
- **Talab:** `tesseract` va `pdftoppm` (poppler). Linux: `apt install tesseract-ocr tesseract-ocr-eng poppler-utils`. Ular yo'q bo'lsa bot xato bermaydi, log'da ogohlantirish chiqadi. Tayyor `_OCR.txt` fayllarni PDF yoniga qo'ysangiz, OCR dasturlari umuman kerak emas.
- **Sozlash (muhit o'zgaruvchilari):** `RAG_OCR=0` (o'chirish), `RAG_OCR_LANGS=eng` (tesseract tillari; o'zbek lotini uchun `eng` aniqroq: turk modelida `q` ko'p `g` deb o'qiladi: "faqat" -> "fagat"), `RAG_OCR_DPI=200` (50-300; 110 da `%` va `q` ko'p xato).
- **Sifat:** OCR shovqinli sahifalarni (chizmalar) to'liq tozalay olmaydi. Muhim bo'limlar uchun `_OCR.txt` ni qo'lda tahrirlash mumkin; tahrir PDF o'zgarmaguncha saqlanadi.
- **Indeksni qayta qurish:** `build_index` OCR ni alohida oqimda bajaradi (bot to'xtab qolmaydi). Birinchi qurish uzoqroq davom etadi (344 sahifa ≈ 4-8 daqiqa, kompyuterga qarab), keyingilari tez.

### Bilim bazasini yangilash tartibi:
```bash
# 1. Yangi kitobni bilim_bazasi papkasiga ko'chiring
cp yangi_kitob.pdf ~/temp_master_zip/bilim_bazasi/

# 2. Indeksni qayta quring
cd ~/temp_master_zip
source venv/bin/activate
python3 build_vectors.py

# 3. Botni qayta ishga tushiring
pkill -f watchdog.py && sleep 2
screen -S titan_bot -d -m bash -c "source venv/bin/activate && python3 watchdog.py"
```

