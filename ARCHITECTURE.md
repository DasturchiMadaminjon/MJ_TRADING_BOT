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
- **`utils/launcher_path.py`**: Mijoz ilovasi (`mj_trading_client.py`) "Botni ishga tushirish" tugmasi uchun ishga tushirgich (`bot.bat`, `bot_bat.bat`, `bot_start.bat`) qidiruvi: ilova papkasi va joriy papka, 2 daraja yuqoriga; topilmasa qidirilgan papkalar ro'yxati ko'rsatiladi.
- **`utils/admin_errors.py`**: Admin panel (`mj_trading_admin.py`) uchun HTTP xatolarini tushunarli xabarga aylantiradi (`explain_http_error`). Portlar: litsenziya serveri `license_server.py` — **8090** (FastAPI, `/admin/*`), botning dashboardi — **8080** (Flask, `/admin/*` YO'Q). Panelning «Server / Domen» maydoni 8090 (yoki ommaviy domen) bo'lishi kerak.
- **Yahoo yuklash (`utils/exchange.py::_fetch_sync`)**: butun bot bo'yicha bir vaqtda <= 2 ta Yahoo so'rovi (`YAHOO_MAX_CONCURRENT`), 4 urinish va o'sib boruvchi pauza (1/3/6 s + tasodifiy qo'shimcha, qulfdan tashqarida). Yahoo cheklaganda tasodifiy tickerlar "no price data found" bilan yiqilardi; oxirgi sabab warning logida ko'rinadi. Monitor narx ololmasa signal PENDING qoladi va `[MONITOR] ... narx olinmadi` yoziladi. Soatlik (1h/4h) so'rov davri kerakli shamlar soniga moslanadi (`period_for`: 30/90/180/365/730 kun, yetmasa `next_period` bilan kattalashadi; `PERIOD_DAYS` yuqori chegara), so'rov timeout'i `YAHOO_TIMEOUT_SEC` = 20 s: 730d so'rovi sekin tarmoqda 10 s'dan oshib "no price data found" berardi.
- **`utils/signal_reconcile.py`**: MT5 deal tarixidan signal natijasi (sof funksiyalar). `build_closed_positions`, `match_signal` (symbol + yo'nalish + vaqt oynasi + kirish narxi yaqinligi, bitta pozitsiya bitta signalga), `classify` (`WIN/LOSS/BE (MT5)` + haqiqiy yopilish narxidan R), `estimate_server_offset` (broker server vaqti), `result_icon`.
- **`utils/risk_guard.py`**: MT5 qo'shimcha risk to'siqlari (sof funksiyalar): `day_budget_check` (kunlik byudjet), `total_risk_check` + `open_risk_total` (umumiy ochiq risk), `parse_pct`. `MT5Client.open_trade` chaqiradi.
- **`utils/risk_settings.py`** va **`scripts/risk_guard_settings.py`**: risk sozlamalarini tekshirib ko'rish/o'zgartirish (`daily_dd`, `max_risk`, `open_risk`, `precheck`).
- **`utils/requirements_sync.py`** va **`scripts/update_requirements.py`** (D4.3): loyiha importlarini skanerlab `requirements.txt` ni o'rnatilgan versiyalar (`paket==versiya`) bilan to'ldiradi. Sof funksiyalar: `scan_project`, `third_party_modules`, `resolve_pins`, `merge_requirements`; muhit `Environment` orqali beriladi (testda almashtiriladi). Standart rejim yozmaydi; `--write` `.bak` qoldiradi; `--exclude PAKET` paketga tegmaslik (D4.4).
- **`utils/install_check.py`** va **`scripts/check_install.py`**: o'rnatishni tekshirish (yetishmayotgan fayl -> qaysi zip, eski versiya belgisi, `import bot` xatosi, paketlar, `.env` kalit NOMLARI, `watchdog.py`). Hech narsani o'zgartirmaydi, qiymatlarni chop etmaydi.
- **`utils/sessions.py`** (D to'lqini): sessiya/killzone (sof funksiyalar). `classify_session`, `session_verdict(symbol, now_utc, cfg)` -> (ruxsat, zona, izoh), `killzone_age_minutes`. Sozlama: `session.*`. UZT: London 10-14, NY 17-20; Osiyo, "soxta tushlik", killzone tashqarisi.
- **`core/smc_tools.py`** (D): `pivot_flags`, `market_structure`, `choch_flags`, `find_order_block`, `fib_price`, `pullback_setup`, `fibo_engulfing_setup`. `core/indicator.py` shularni chaqiradi.
- **`core/patterns.py`** (D): sham shakllari (engulfing, hammer, shooting star, doji, morning/evening star, uch askar/qarg'a), `detect_patterns`.
- **`utils/discipline.py`** (D): `daily_lock_verdict` (kunlik SL limiti), `open_exposures`, `correlation_verdict` (valyuta ekspozitsiyasi bo'yicha). Sozlama: `risk.max_daily_losses`, `risk.correlation_*`.
- **`utils/checklist.py`** (D): killzone eslatmasi (`due_reminder`, `pre_session_text`) va AI uchun kitob qoidalari matni (`ai_book_context`).
- **`utils/risk_policy.py`** (D): risk ogohlantirishi va ixtiyoriy qat'iy chegara (`risk.max_risk_pct`). Qiymatni jim o'zgartirmaydi.
- **`utils/journal.py`** va **`scripts/export_journal.py`** (D): signal tarixini CSV ga chiqarish (sessiya, natija, R, bo'sh "Izoh" ustuni). `DatabaseManager.get_signal_journal(days)`.
- **`utils/kb_check.py`** va **`scripts/kb_tekshiruv.py`** (D): bilim bazasida kitob talablari kalit so'zlari bormi (faqat matn qidiruvi; indeks `build_vectors.py` da).

- **`utils/shadow_journal.py`** (D2): soya jurnal (`data/shadow_journal.db`, SQLite, parametrli so'rovlar). `ShadowJournal.record_signal/record_fill/settle/close_signal/report`; sof `compute_r`, `compute_stats` (kutilma, PF, max DD, ketma-ket zarar, slippage), `dashboard_summary`, `write_report_csv`. Natija `utils/outcome.resolve_exit` orqali.
- **`scripts/weekly_report.py`** (D2): haftalik hisobot, `data/weekly_report.csv` (CSV formula-in'ektsiyadan himoyalangan).
- **`utils/chart_store.py`** (D2): `save_chart` (PNG tekshiruvi, atomik yozuv), `sanitize_symbol` (yo'l bosib o'tishdan himoya), `build_smc_summary`. Fayl: `static/charts/<simvol>.png`.
- **`utils/risk_guard.py`** (D2 qo'shimcha): `weekly_loss_status` (yopiq + suzuvchi P&L) va `total_drawdown_status` (yangi pik bilan); D4 gacha `*_check` deb nomlangan. `MT5Client` ularni `open_trade` da kunlik tekshiruvdan keyin chaqiradi.

- **`utils/psychology_guard.py`** (D3, v27.5 dan): psixologiya himoyasi (sof funksiyalar). `check_trading_psychology` (v27.5 bilan bir xil imzo), `loss_streak_from_rows` (zarar seriyasi `streak_window_hours` bilan cheklangan), `daily_trade_count`, `chasing_atr` (FOMO: narx Fibo zonasidan necha ATR), `psychology_settings` (`risk.psychology` ni tekshiradi), `psychology_verdict` -> `off|ok|warn|block`. `bot._psychology_gate` chaqiradi.
- **`utils/smc_fibo_patterns.py`** (D3, v27.5 dan): `detect_engulfing`, `detect_order_blocks`, `calc_fibo_engulfing_levels` (0.382-0.786 zona, TP 1.272/1.618). `GeminiIndicator._targets` va `bot._chase_distance` ishlatadi.
- **`utils/smc_sessions.py`** (D3, v27.5 dan): `get_session_info` (UTC: London 07-10, NY 12-15, Osiyo 00-05, NY Lunch 16-18), `current_session` (v27.5 bot.py import qilgan, lekin modulda yo'q edi), `detect_asian_sweep` (oxirgi 20 sham, moslik uchun), `detect_asian_range_sweep` (haqiqiy 00-05 UTC oyna). `GeminiIndicator._asian_flags/_session_bonus` ishlatadi. DIQQAT: `utils/sessions.py` (sizning UZT killzone filtringiz) bilan London oynasi mos emas: ular alohida maqsadlar uchun.
- **`utils/profit_probability.py`** va **`scripts/profit_probability.py`** (D3): foyda ehtimoli (sof funksiyalar + CLI). `breakeven_win_rate`, `expectancy_r`, `wilson_interval`, `prob_profit` (aniq binomial), `bootstrap_summary`, `simulate_equity` (Monte-Karlo, drawdown limitiga yetish ehtimoli), `assess`, `scenario_table`. Ma'lumot manbai: `ShadowJournal.closed_r_values`.
- **`utils/backtest_r.py`** va **`scripts/backtest_r.py`** (D4.14): R-asosli backtest. `resolve_trade` (SL birinchi, timeout = mark-to-market), `make_trade`/`Trade.r_net` (xarajat bps -> R), `collect_trades` (bitta savdo, HTF faqat yopilgan sham), `split_chronological`, `summarize` (`profit_probability.assess`), `verdict`, `build_report`. Tarmoq/Telegram yo'q; CLI `yahoo|ccxt|csv`.
- **`utils/genetic_code.py`** va **`scripts/genetic_index.py`** (GENETIK KOD): `GENETIK_KOD.md` dagi `<!-- AUTO:... -->` bloklarini koddan chiqaradi (modullar/imzolar, jadvallar, tugmalar, callback'lar, `.env`/`settings.yaml`/baza kalitlari, testlar). Sof funksiyalar (`describe_module`, `extract_*`, `render_all`, `apply_blocks`, `stale_blocks`); `ast` orqali o'qiydi, kodni import qilmaydi. `python scripts/genetic_index.py` -- eskirgan bloklarni ko'rsatadi, `--write` yangilaydi. `tests/test_genetic_code.py` kod o'zgarib, fayl yangilanmasa qizaradi; `.env.example` ham shu testda tekshiriladi.
- **`utils/admin_errors.py`**: Admin panel (`mj_trading_admin.py`) HTTP xatolarini tushunarli o'zbekcha xabarga aylantiradi (`explain_http_error`; xom HTML ko'rsatilmaydi). Portlar: litsenziya serveri `license_server.py` -- **8090** (`/admin/*`), botning dashboardi -- 8080 (`/admin/*` YO'Q). Tkinter'siz, testlanadi.
- **`utils/launcher_path.py`**: Mijoz ilovasi (`mj_trading_client.py`) "Botni ishga tushirish" uchun ishga tushirgich qidiruvi: `bot.bat`, `bot_bat.bat`, `bot_start.bat`; ilova papkasi va joriy papka, 2 daraja yuqoriga. `tests/test_gui_wiring.py` GUI fayllar bu yordamchilarni haqiqatan chaqirishini `ast` bilan tekshiradi (tkinter kerak emas).
- **`GENETIK_KOD.md`**: dasturni noldan qayta yozish uchun asosiy hujjat (qo'lda yozilgan algoritmlar/qoidalar + avtomatik ro'yxatlar). Algoritmlar bo'limi (§7) qo'lda yoziladi va kod bilan solishtirilmaydi -- uni o'zgartirganda qo'lda yangilang.
- **`core/indicator.py`** (D3): `_targets(direction, price, risk, mults, low, high, counter)` -> TP1/2/3 (`smc.tp_mode: rr|fibo`), `_asian_flags` (`smc.asian_sweep`), `_session_bonus` (`smc.session_bonus`). Uchalasi sukut o'chiq.
- **`utils/risk_guard.py`** (D3 qo'shimcha): `week_budget_check(week_pnl, base, limit_pct, new_risk)` — `day_budget_check` ning haftalik ko'zgusi; `MT5Client.open_trade` kunlik byudjetdan keyin chaqiradi.

- **`utils/risk_guard.py`** (D4, v27.6 shartnomasi): `weekly_loss_check(week_pnl_usd, week_base, limit_pct, new_risk_usd=0.0) -> (ok, qolgan_usd, matn)` va `total_drawdown_check(peak, current, limit) -> (ok, dd_pct, matn)`. NaN/matn/baza <= 0: rad (xavfsiz tomonga); limit <= 0: tekshiruv o'chiq. `open_trade` ularni chaqirmaydi (u `*_status` va `week_budget_check` ni ishlatadi); ular v27.6 bilan mos tashqi chaqiruvchilar uchun.
- **`utils/shadow_jsonl.py`** (D4, v27.6 dan): JSONL soya jurnali, SQLite jurnalining yonida (ishlab chiqarish jurnali SQLite). `record_signal`, `load_entries` (buzuq qatorlarni o'tkazadi), `update_entry_outcome`, `compute_r_multiple`, `summarize_group/summarize_journal` (ALL/APPROVE/REJECT), `export_weekly_csv` (formula-neytral), atomik qayta yozuv (`os.replace`), oqimlar qulfi. `utils.shadow_journal` shularni qayta eksport qiladi.
- **`utils/mt5_client.py`** (D4): `set_kill_switch_notifier(fn)`, `_emit_alert(text)` (bildirgich `False` qaytarsa, xato bersa yoki yo'q bo'lsa matn `_alerts` navbatiga tushadi; `None` = yetkazildi), `_notify_kill_switch(tur, matn)` (kalit `mt5_ks_alert_<tur>`: davr bo'yicha bir marta). `TelegramNotifier._sync_kill_switch_alert` shu bildirgich (event loop yo'q bo'lsa `False`).
- **`utils/telegram.py`** (D4): MT5 menyusida `mt5_wk_dd:` / `mt5_tot_dd:` / `mt5_max_pos:` callbacklari (faqat admin; qiymat `risk_settings.set_value` dan o'tadi), `pct_limit_keyboard`, Risk Status da kunlik/haftalik/umumiy qatorlar.
- **`utils/dashboard.py`** (D4): `/api/chart/<sym_key>` (login; kalit `[A-Za-z0-9_-]{1,40}` va `sanitize_symbol(kalit) == kalit`, aks holda 400; `Cache-Control: private, max-age=60`), `_public_symbol` da `ai_verdict` oq ro'yxati.
- **`bot.py`** (D4): `_sanitize_sym`, `_update_symbol_dashboard` (sinxron karta yangilash), `_write_analysis_state` (karta yozuvchisi, `_publish_analysis` ham ishlatadi), `_store_ai_result` (faqat `technical/scalping/fundamental`, faqat kuzatuvdagi simvol, "❌" saqlanmaydi), `_handle_ai` (`chat_id` ixtiyoriy).
- **`scripts/weekly_report.py`** (D4): `--journal` (JSONL, R-birlikda hisobot) va `--csv` (`--out` sinonimi).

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
- Signal tartibi (D to'lqini): yangilik bloki -> kitob darvozalari (`bot._book_gates`: sessiya -> kunlik SL limiti -> korrelyatsiya) -> `SignalGate` -> AI. `/webhook` yo'li ham `_book_gates` dan o'tadi (AI dan oldin).
- Ochiq pozitsiyalar o'qilmasa (DB/MT5 xatosi) korrelyatsiya tekshiruvi bo'sh ro'yxat bilan o'tadi (signal bloklanmaydi). Darvozada kutilmagan xato bo'lsa shu simvol shu skanerda o'tkazib yuboriladi, sikl to'xtamaydi. Bloklash sabablari `[SESSION]`, `[DISCIPLINE]`, `[CORRELATION]` loglarida. Sessiya filtri `session.enabled: true` bo'lmasa hech narsani bloklamaydi.
- Kunlik SL hisobi UTC kun bo'yicha (`db.get_today_signals()`); `risk.max_daily_losses: 0` = o'chiq. Xabar kuniga bir marta.
- MT5 `open_trade` SL siz (yo'q, <= 0, NaN, matn) savdo ochmaydi (`Stop-Loss majburiy`), `open_trade_all_accounts` ham.
- Sweep yo'nalishi: yuqoridagi likvidlik olinsa SELL, pastdagi olinsa BUY. BOS faqat yangi sindirishda (`smc.bos_fresh_only`). Qarshi trend (HTF) faqat CHoCH + qisqa maqsad bilan (`smc.htf_alignment: block`).
- `tp.tp1_mult/tp2_mult/tp3_mult` sozlamadan o'qiladi (sukut 1.5/2.5/4.0). Pullback va Fibo+Engulfing strategiyalari sukut bo'yicha O'CHIQ (`smc.signal_mode`).
- `mt5_max_risk_pct` (MT5, bazada) kichik depozit uchun 3% da qoldirilgan; `trend.risk_perc` uchun qat'iy chegara faqat `risk.max_risk_pct` bilan.
- MT5 `open_trade` tartibi (D2): ... -> kunlik zarar -> HAFTALIK zarar -> UMUMIY drawdown -> spread -> risk. Umumiy drawdown kill-switch LATCH: qulf bazada (`mt5_kill_switch_<login>`) saqlanadi va faqat `python scripts/risk_guard_settings.py kill_reset` bilan ochiladi. Ogohlantirish adminga bir marta (kunlik/umumiy: kuniga, haftalik: haftasiga).
- Instrument limiti `mt5_max_pos_per_symbol` (0 = cheklovsiz, 0..20): Telegram 1-click `check_duplicates=True` bilan chaqiradi.
- Soya jurnal savdo oqimiga ta'sir qilmaydi: yozuv xatosi ushlanadi va loglanadi; AI xatosi jurnalga yozilmaydi. R = yo'nalish·(chiqish-kirish)/|kirish-SL|; OPEN/EXPIRED statistikaga kirmaydi.
- Dashboard: statik fayllar faqat login bilan (`/static/...` 401), grafik URL faqat `/static/charts/<nom>.png(?v=<son>)` yoki `/api/chart/<nom>(?t=<son>)` shaklida qabul qilinadi (`<nom>` = `[A-Za-z0-9_-]{1,40}`; server `chart_store.is_chart_url`, brauzer `CHART_URL_RE`); AI matni faqat `textContent` bilan chiqariladi (innerHTML yo'q); PANIC ikki bosqichli tasdiq.
- TP-split: `mt5_tp_split` (standart ON) bo'lsa signal TP1/TP2/TP3 leglariga bo'linadi (`split_volume_for_targets`: hajm lot qadami birligida teng bo'linadi, qoldiq birinchi leglarga, min lotdan kichik leglar tashlanadi, bitta leg qolsa TP2 ishlatiladi). `$-SL` butun hajm bo'yicha hisoblanadi (`dollar_basis_vol`), `$-TP` split leglarda e'tiborga olinmaydi. Faqat TP2/TP3 leglari `mt5_trades` ga `no_partial=1` bilan yoziladi: TP1 da faqat SL -> kirish (50% yopilmaydi), BE o'tmasa har siklda qayta uriniladi. `positions_get()` None qaytarsa kuzatuv o'chirilmaydi.
- `mt5_trades` kaliti (login, ticket): ticket raqami broker serveriga xos, shuning uchun ikki hisobda bir xil bo'lishi mumkin. `add_mt5_trade(login=None)` faol hisob raqamini (`mt5_login`) yozadi; `get_active_mt5_trades(login)` shu hisob + noma'lum (0) qatorlarni qaytaradi. `process_breakeven_and_partial` faqat ULANGAN hisob bitimlarini ko'radi va boshqa hisob qatorlarini o'chirmaydi. Eski jadval birinchi ishga tushishda bitta tranzaksiyada ko'chiriladi (`DatabaseManager._migrate_mt5_trades_login`).
- Signal tartibi (D3): yangilik -> kitob darvozalari -> PSIXOLOGIYA darvozasi (`bot._psychology_gate`: zarar seriyasi, kunlik signal soni, FOMO; `risk.psychology.mode` off|warn|block, sukut warn) -> `SignalGate` -> AI. Webhook yo'li ham shu darvozadan o'tadi (FOMO siz: shamlar yo'q). Baza xatosi savdoni to'smaydi.
- Zarar seriyasi (psixologiya) `streak_window_hours` (12) dan keyin o'zi nollanadi va signal vaqti bo'yicha hisoblanadi; menejerning `loss_streak` hisoblagichi (faqat g'alaba bilan nollanadi) indikatorda bloklash uchun ISHLATILMAYDI: aks holda doimiy qulf bo'lardi.
- MT5 `open_trade` (D3): ... -> kunlik byudjet -> HAFTALIK byudjet (`week_budget_check`, `mt5_weekly_dd_pct`; `mt5_daily_dd_precheck 0` ikkalasini o'chiradi) -> umumiy ochiq risk.
- `smc.tp_mode: fibo` faqat TP1 >= 1R va TP2 <= `fibo_tp_max_rr` (6) R bo'lganda Fibo maqsadlarini beradi; aks holda va trendga qarshi savdoda RR maqsadlar. Sukut `rr`: TP ifodalari o'zgarishsiz.
- Foyda ehtimoli hisobi faqat berilgan R natijalariga tayanadi; 30 tadan kam yopilgan signalda daraja "yetarli emas". Bu prognoz yoki kafolat emas.
- Kill-switch ogohlantirishi YO'QOLMAYDI (D4): bildirgich yetkazmasa navbat zaxirasi; bir davr (kun/hafta) uchun bir marta (`mt5_ks_alert_<tur>`). Soxta "yetkazildi" faqat `None` qaytganda (v27.6 kelishuvi).
- `/api/chart/<kalit>` faqat login bilan; kalit fayl nomiga TO'LIQ mos kelishi shart (nuqta, `..`, 40 belgidan uzun nom va Windows zaxira nomlari CON/NUL... 400). «Analiz so'rash» natijasi karta sababini faqat tahlil turlari (`technical/scalping/fundamental`) va kuzatuvdagi simvol uchun almashtiradi: chat/mentor javobi kartani bosmaydi.
- `risk_guard.weekly_loss_check` / `total_drawdown_check` (v27.6 shartnomasi) va `*_status` (D2 mantiqi) ikki xil narsa: birinchisi sof hisob (pnl, baza, limit), ikkinchisi hisob holati (yopiq + suzuvchi, yangi pik). `open_trade` faqat `*_status` va `week_budget_check` ni ishlatadi.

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
| 2026-12-17 | Yahoo soatlik so'rovi kerakli shamlarga moslandi (30-730 kun), timeout 20 s: 730d so'rovi sekin tarmoqda timeout berardi. | Claude |
| 2026-12-17 | TP-split tiklandi (zip bilan lokal fayllar ustiga yozilganda yo'qolgan): `MT5Client.open_trade_split_all_accounts`/`split_volume_for_targets`, `open_trade(dollar_basis_vol)`, `mt5_trades.no_partial` (avtomatik migratsiya), `process_breakeven_and_partial` mustahkamlandi; Telegram tugmalari `mt5_open_tp:<hash>:<1|2|3>` va `mt5_open_split:<hash>` (`tests/test_telegram_tp_buttons.py`). | Claude |
| 2026-12-17 | Admin panel: noto'g'ri portga (8080) ulanganda xom HTML o'rniga sababi va to'g'ri port (8090) aytiladi (`utils/admin_errors.py`). | Claude |
| 2026-12-17 | Mijoz ilovasi: "bot.bat topilmadi" — qidiruv ilova papkasidan va 3 ta nom bilan (`utils/launcher_path.py`), xatoda qidirilgan papkalar ko'rsatiladi. | Claude |
| 2026-12-10 | O'rnatishni tekshirish: `scripts/check_install.py`. C to'lqini `utils/spread_guard.py` ga tayanadi (u faqat `titan_signal_fix.zip` da): shu zip o'rnatilmasa bot `ImportError` bilan ishga tushmaydi. Skript yetishmayotgan/eski fayllarni zip nomi bilan ko'rsatadi. | Claude |
| 2026-12-11 | D to'lqini (kitob qoidalari): sessiya/killzone filtri, CHoCH, Order Block, HTF moslik, Pullback va Fibo+Engulfing strategiyalari (sukut o'chiq), sham shakllari, kunlik 2-SL to'xtatgichi, korrelyatsiya to'sig'i, MT5 da SL majburiy, killzone eslatmasi, AI ga kitob qoidalari, savdo jurnali (CSV), KB qamrov tekshiruvi. Tuzatishlar: sweep yo'nalishi teskari edi; BOS har shamda qayta berilardi; `tp2_mult/tp3_mult` e'tiborga olinmasdi. 279 yangi test (jami 819). Hisobot: `TALABLAR_HISOBOT.md`, yo'riqnoma: `YORIQNOMA.md`. | Claude |
| 2026-12-13 | D2 to'lqini: instrument limiti (1/2/3/cheksiz), haftalik zarar va umumiy drawdown kill-switch, soya jurnal va R-statistika (`weekly_report.py`), monitoring oynasi (`templates/index.html`, himoyalangan statik), `tests/test_word_plan_compliance.py`. | Claude |
| 2026-12-13 | Ikki hisobli avto-savdo: `mt5_trades` ga hisob raqami (kalit login+ticket, avtomatik migratsiya), monitor faqat ulangan hisob bitimlari bilan, `MT5Client.connected_login()`, `tests/test_multi_account_trades.py`. | Claude |
| 2026-12-13 | D3 to'lqini: v27.5 dan ko'chirilgan funksiyalar (psixologiya himoyasi, Fibo/Engulfing/OB yordamchilari, sessiya moduli + `current_session` tuzatildi, Osiyo sweep, Fibo TP rejimi, sessiya bonusi, haftalik byudjetni oldindan tekshirish), foyda ehtimoli moduli va CLI, `tests/test_d3_v275_port.py`. Hammasi sukut bo'yicha xavfsiz (faqat `risk.psychology.mode: warn` va haftalik oldindan tekshiruv yoniq). | Claude |
| 2026-12-13 | D4 to'lqini: v27.6 dan ko'chirilgan funksiyalar (kill-switch bildirgichi, Telegram Haftalik Limit/Umumiy DD tugmalari, `max_pos`, JSONL soya jurnali, `/api/chart/<sym_key>`, `_update_symbol_dashboard`, `weekly_report --journal/--csv`), `weekly_loss_check`/`total_drawdown_check` v27.6 imzosiga o'tdi (eski mantiq `*_status`), `mplfinance` ixtiyoriy, `tests/test_d4_v276_port.py`, `tests/test_smc_books_compliance.py`. Taqqoslash: `SOLISHTIRISH_V27_6.md`. | Claude |
| 2026-12-13 | D4.1: `bot._tag_reason` va `bot._book_context` sessiya nomini soat ichidagi `:` da kesmaydi (`split(': ', 1)`); `tests/test_d4_1_session_tag.py` | Claude |
| 2026-12-13 | D4.2: `bot._review_signal` NO_AI tarmog'ida ham grafik chiziladi (`_dashboard_chart`); eski "AI o'chiq: grafiksiz" qarori bekor | Claude |
| 2026-12-13 | D4.3: `utils/requirements_sync.py` + `scripts/update_requirements.py`: `requirements.txt` ni o'rnatilgan versiyalar bilan to'ldirish (reja/`--write`, `.bak`); `tests/test_requirements_sync.py` | Claude |
| 2026-12-13 | D4.4: `bot.py` dan ishlatilmaydigan ccxt/marshmallow bloki (va `sys` importi) olib tashlandi; `update_requirements.py --exclude`; `tests/test_bot_imports_clean.py` | Claude |
| 2026-12-13 | D4.5: `utils/telegram.py` dagi MT5 login misoli soxta raqamga almashtirildi (repo public); `tests/test_telegram_examples_fake.py` | Claude |
| 2026-12-13 | D4.6: dashboard grafigi ramkada kesilmaydi (`.chart-frame img` absolute); SOL/XRP/AVAX `pip_value_per_lot = pip_size` (hajm coin hisobida); `tests/test_dashboard_chart_frame.py`, `tests/test_position_sizer_crypto_units.py` | Claude |
| 2026-12-13 | D4.7: USD/JPY pip qiymati `1000 / kurs` (`position_sizer.pip_value_per_lot`); `tests/test_position_sizer_jpy.py` | Claude |
| 2026-12-13 | D4.8: `utils/ai_engine.py` ga `get_analysis(rag_query=)` va `evaluate_trade_signal` da `book_context` bloki + qisqa RAG so'rovi (ishchi fayl eski nusxa edi); `tests/test_ai_book_context.py` yashil | Claude |
| 2026-12-13 | D4.9: `tests/conftest.py` ga `MPLBACKEND=Agg` qaytarildi (Tk jarayonni o'chirmasin), DB izolyatsiya fixture saqlandi; `tests/test_conftest_isolation.py` | Claude |
| 2026-12-13 | D4.10: `ShadowJournal.__init__` ulanishni `closing()` bilan yopadi (Python 3.11+ da GC gacha ochiq qolib, Windows'da WinError 32 berardi); `tests/test_shadow_journal_closes_connections.py` | Claude |
| 2026-12-13 | D4.11: `tests/test_requirements_file_valid.py`: requirements.txt qatorlari parse bo'lishi va marker o'zgaruvchisi paket nomi bo'lmasligi shart (yolg'iz `sys_platform ==win32` qatori pip'ni yiqitgan edi) | Claude |
| 2026-12-13 | D4.12: `tests/test_telegram_multi_account.py`: soxta `FakeDB.add_mt5_trade` haqiqiy imzoga (`login=None`) moslandi; 1-Click testlari bitim faol hisob logini bilan yozilishini ham tekshiradi | Claude |
| 2026-12-14 | D4.13: `utils/position_sizer.py`: USD/CHF va USD/CAD ga `pip_value_quote` (kursga bog'liq pip qiymati, USD/JPY kabi); `tests/test_position_sizer_usd_quote.py` | Claude |
| 2026-12-14 | D4.14: `utils/backtest_r.py`, `scripts/backtest_r.py` (R-asosli backtest), `pytest.ini` (`asyncio_default_fixture_loop_scope`); `tests/test_backtest_r.py`, `tests/test_backtest_r_cli.py`, `tests/test_pytest_ini.py` | Claude |
| 2026-12-17 | GENETIK KOD: `GENETIK_KOD.md`, `utils/genetic_code.py`, `scripts/genetic_index.py`, `.env.example`; `tests/test_genetic_code.py` (24 test: generator birlik testlari + fayl koddan eskirmaganligi, sirsizligi, `.env.example` to'liqligi) | Claude |
| 2026-12-17 | Admin panel: noto'g'ri portga (8080) ulanganda xom HTML o'rniga sababi va to'g'ri port (8090) aytiladi (`utils/admin_errors.py`, `tests/test_admin_errors.py`). | Claude |
| 2026-12-17 | Mijoz ilovasi: "bot.bat topilmadi" -- qidiruv ilova papkasidan va 3 nom bilan (`utils/launcher_path.py`), xatoda qidirilgan papkalar ko'rsatiladi; `tests/test_launcher_path.py`, `tests/test_gui_wiring.py`. | Claude |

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

