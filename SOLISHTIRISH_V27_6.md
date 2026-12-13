# Titan v27.6 (`titan_full_v27.6_mukammal.zip`) va mening D4 daraxtim: taqqoslash hisoboti (2026-12-13)

Asos: v27.6 zipining 79 fayli bilan mening yakuniy daraxtim (`titan_full_v27.2_kitob_D` + `titan_full_v27.2_D4_update.zip`) fayl-ma-fayl va AST (funksiya/klass/marshrut/kalit) bo'yicha solishtirildi. Talabingiz: v27.6 dagi hamma funksiya mening daraxtimda bo'lsin. Natija: **hamma funksiya, klass va marshrut bor** (pastdagi 1-4 jadvallar); faqat ichki nom `calculate_quality` (analogi `_quality`) va ikki holat kaliti (`shadow_summary`, `kill_switch`; analogi `shadow_stats`, `risk`) boshqacha nomda, 6 fayl esa ataylab ko'chirilmadi (sababi 3-jadvalda).

## 1. Umumiy natija

| Ko'rsatkich | Soni | Izoh |
|---|---|---|
| v27.6 dagi fayllar | 79 | |
| Mening daraxtimda bayt-bayt bir xil | 48 | 29 test, 19 manba/sozlama fayli |
| Ikkalasida bor, mazmuni farq qiladi | 25 | v27.6 dagi narsa mening nusxamda ham bor (ko'chirilgan yoki analog); farq = mening qo'shimchalarim (2-jadval) |
| Faqat v27.6 da bor, ko'chirilmadi | 6 | `YO_RIQNOMA.md` va `bilim_bazasi/*` (3-jadval) |
| Faqat mening daraxtimda bor | 35 | D2, D3, D4 fayllari va kitob_D dagi modullar |
| v27.6 da bor, mendagi yo'q funksiya/klass/marshrut (AST) | 1 | ichki nested `generate_signal.calculate_quality`; analogi `GeminiIndicator._quality` |
| D4 da qo'shilgan yangi funksiya/klass/metod | 29 | to'liq ro'yxat: `D4_FUNKSIYALAR.md` |

## 2. Fayl-ma-fayl taqqoslash

### 2.1 Bayt-bayt bir xil fayllar

| Guruh | Fayllar |
|---|---|
| Manba va sozlama (19) | `config/settings_wave_c_snippet.yaml`, `core/genetic_optimizer.py`, `core/watcher.py`, `scripts/check_install.py`, `utils/exchange.py`, `utils/install_check.py`, `utils/ocr_fallback.py`, `utils/optimizer_guard.py`, `utils/persistence.py`, `utils/position_sizer.py`, `utils/rag_engine.py`, `utils/robot_manager.py`, `utils/signal_gate.py`, `utils/spread_guard.py`, `utils/telegram_text.py`, `utils/tg_channel_reader.py`, `utils/timeframes.py`, `utils/webhook_guard.py`, `utils/webhook_queue.py` |
| Testlar (29) | `tests/test_ai_verdict.py`, `tests/test_bot_pipeline.py`, `tests/test_dashboard_security.py`, `tests/test_database_integrity.py`, `tests/test_exchange_cache.py`, `tests/test_genetic_guard.py`, `tests/test_indicator_pivots.py`, `tests/test_install_check.py`, `tests/test_mt5_risk_guards.py`, `tests/test_mtf_timeframes.py`, `tests/test_ocr_fallback.py`, `tests/test_outcome_hilo.py`, `tests/test_persistence_atomic.py`, `tests/test_position_sizer.py`, `tests/test_position_sizer_risk.py`, `tests/test_price_alert_cross.py`, `tests/test_rag_ocr_integration.py`, `tests/test_rag_search_fast.py`, `tests/test_risk_guard.py`, `tests/test_robot_manager_safety.py`, `tests/test_scan_parallel.py`, `tests/test_signal_gate.py`, `tests/test_smc_books_compliance.py`, `tests/test_spread_guard.py`, `tests/test_telegram_send.py`, `tests/test_telegram_text.py`, `tests/test_tg_session_perms.py`, `tests/test_webhook_guard.py`, `tests/test_webhook_queue.py` |

### 2.2 Mazmuni farq qiladigan fayllar (25 ta)

Belgilar: **D4** = bu to'lqinda v27.6 dan ko'chirildi; **bor** = avvaldan bor edi; **analog** = nomi/joyi boshqa, vazifasi bir xil; **ustun** = mening versiyam v27.6 dagining ustiga qo'shimcha qiladi.

| Fayl | v27.6 dagi o'zgarish | Mening daraxtimda | Holat |
|---|---|---|---|
| `utils/telegram.py` | `check_duplicates=True`, `mt5_max_pos:`, `mt5_wk_dd:`, `mt5_tot_dd:` callbacklari, Risk Status, `_sync_kill_switch_alert` | `check_duplicates` D2 dan bor. Uchala callback, `📆 Haftalik Limit` / `🛡 Umumiy DD` tugmalari (6/10/15/0 va 10/12/20/0), `pct_limit_keyboard`, Risk Status (kunlik/haftalik/umumiy + kill-switch), `_sync_kill_switch_alert` qo'shildi. Ustiga: ikki hisob, CRLF saqlangan | **D4** + ustun |
| `utils/risk_guard.py` | `weekly_loss_check()`, `total_drawdown_check()` | Ikkalasi v27.6 imzosida (`(ok, qolgan/dd, matn)`); NaN/matn rad. Mening D2 mantiqim `*_status` nomiga ko'chdi (shartnoma o'zgarishi, PATCH_NOTES da) | **D4** |
| `utils/risk_settings.py` | `max_pos`, `weekly_dd`, `total_dd` kalitlari | `weekly_dd`, `total_dd` D2 dan bor; `max_pos` taxallusi `max_pos_per_symbol` ga yo'naltiriladi (`get_all`/`render` da asl nom ko'rinadi). Ustiga: `kill_reset` (v27.6 da yo'q) | **D4** + ustun |
| `utils/mt5_client.py` | `check_weekly_drawdown()`, `check_total_drawdown()`, `_notify_kill_switch()` | Ikkala tekshiruv D2 dan bor (`open_trade` ichida). `set_kill_switch_notifier`, `_emit_alert`, `_notify_kill_switch` (bir davr uchun bir marta, `mt5_ks_alert_<tur>`) qo'shildi; yuborilmasa navbat zaxirasi. Ustiga: instrument limiti, haftalik byudjet, 2 hisob | **D4** + ustun |
| `utils/shadow_journal.py` | JSONL: `record_signal`, `compute_r_multiple`, `summarize_journal`, `export_weekly_csv`, `load_entries`, `update_entry_outcome`, `summarize_group`, `_normalize_verdict`, `_rewrite_entries` | 9 funksiya yangi `utils/shadow_jsonl.py` da; `utils.shadow_journal` shularni qayta eksport qiladi (`from utils.shadow_journal import record_signal` ishlaydi). Asosiy jurnal SQLite (`ShadowJournal`) | **D4** (boshqa faylda) |
| `scripts/weekly_report.py` | `main()`: JSONL, `--journal`, `--csv` | `--journal` (JSONL, R-birlikda ALL/APPROVE/REJECT) va `--csv` (= `--out`) qo'shildi; chiqish matni v27.6 bilan bir xil. Ustiga: SQLite rejimi, `--days` | **D4** + ustun |
| `scripts/risk_guard_settings.py` | (hujjat qatorlari) | Hujjat qatorlari: `max_pos` (D4), shuningdek `weekly_dd`, `total_dd`, `max_pos_per_symbol`, `kill_reset` namunalari (v27.6 da bu 5 qator yo'q) | **D4** + ustun |
| `bot.py` | `_update_symbol_dashboard()`, `_sanitize_sym()`, `_review_signal`, `_handle_ai` (`req.get('chat_id')`) | `_sanitize_sym`, `_update_symbol_dashboard`, `_write_analysis_state`, `_store_ai_result`, `_handle_ai` (ixtiyoriy `chat_id`, standart `XAU/USD`/`technical`) qo'shildi. `_review_signal` avvaldan bor. v27.6 `bot.py` `import` bo'lmaydi (`current_session` yo'q); mendagisi bo'ladi | **D4** + ustun |
| `utils/dashboard.py` | `/api/symbols_data`, `/api/chart/<sym_key>` | `/api/chart/<sym_key>` (login, kalit tekshiruvi, 400/404/401) va `ai_verdict` qo'shildi; `/api/symbols_data` avvaldan bor. Ustiga: himoyalangan statik, `request_ai` tekshiruvi | **D4** + ustun |
| `templates/index.html` | `/api/symbols_data`, chart URL | Mening oynam (D2) to'liqroq. Brauzer regexi (`CHART_URL_RE`) `/api/chart/...` ni ham qabul qiladi. v27.6 `/api/symbols_data` da `shadow_summary` (JSONL jurnalidan; ishlab chiqarishda jurnal bo'sh) va `kill_switch` (v27.6 boti uni hech qachon yozmaydi) kalitlari bor; mening bot SQLite jurnalidan `shadow_stats` va MT5 holatidan `risk` ni yozadi: analog, ikkala kalit nomi ko'chirilmadi | **bor** + analog |
| `utils/chart_store.py` | (v27.6 da yo'q) | Mening D2 modulim; `is_chart_url` endi ikki manzilni qabul qiladi | **D4** (mening faylim) |
| `core/indicator.py` | `calculate_quality` (ichki), `draw_chart_bytes`, `mplfinance` importi | `calculate_quality` o'rniga `_quality` (analog). `mplfinance` ixtiyoriy: bo'lmasa `draw_chart_bytes` bo'sh bayt. Ustiga: `_targets`, `_asian_flags`, `_session_bonus` (D3), kitob_D strategiyalari | **analog** + **D4** |
| `utils/psychology_guard.py` | `check_trading_psychology` | Imzo va natija bir xil: 5000 tasodifiy kirishda `ok` bayrog'i va matn mos (faqat `maks:` son formati qisqartirilgan). Ustiga: zarar seriyasi 12 soatda tozalanadi, FOMO ATR da, `off/warn/block` | **bor** (D3) + ustun |
| `utils/smc_fibo_patterns.py` | `detect_engulfing`, `detect_order_blocks`, `calc_fibo_engulfing_levels` | 400 tasodifiy sham jadvali va 2000 tasodifiy daraja kirishida natijalar aynan bir xil; mendagisi NaN/bo'sh kirishda xato bermaydi | **bor** (D3) |
| `utils/smc_sessions.py` | `get_session_info`, `detect_asian_sweep` | `get_session_info` (400 tasodifiy vaqt) va `detect_asian_sweep` (400 jadval) natijalari aynan bir xil. Ustiga: `current_session` (v27.6 `bot.py` uni import qiladi, lekin modulda yo'q), `detect_asian_range_sweep` | **bor** (D3) + ustun |
| `utils/outcome.py` | — | Ustiga: `resolve_exit` (soya jurnali natijasi uchun) | **ustun** |
| `utils/news.py` | `blocking_events` | Ustiga: `news.min_impact: high|medium` | **ustun** |
| `utils/ai_engine.py` | `get_analysis`, `evaluate_trade_signal` | Ustiga: `rag_query` (kitob qidiruvi qisqa so'rov bilan), `book_context` | **ustun** |
| `utils/database.py` | `mt5_trades` (ticket kalit) | Mendagisi (login, ticket) kalitli, eski bazani bir tranzaksiyada ko'chiradi (ikki hisob) | **ustun** |
| `tests/test_word_plan_compliance.py` | `TestWordPlanCompliance` (5 test) | Oxiriga 1:1 qo'shildi (faqat `test_dashboard_api_and_auth` `os.environ` ni vaqtincha o'rnatadi); D2 sinflari `WeeklyLossStatusTests`/`TotalDrawdownStatusTests` ga o'tkazildi | **D4** |
| `tests/test_mt5_spread_check.py`, `tests/test_risk_settings.py`, `tests/test_news_blocking.py` | — | Mening versiyam D2/D3 xatti-harakatiga (instrument limiti, haftalik/umumiy limit, `news.min_impact`) moslangan | **ustun** |
| `ARCHITECTURE.md`, `PATCH_NOTES.md`, `O_RNATISH.md` | v27.6 hujjatlari | Mening hujjatlarim D2-D4 tarixini o'z ichiga oladi | **ustun** |

## 3. Ataylab ko'chirilmaganlar va sababi

| v27.6 elementi | Qaror | Sabab |
|---|---|---|
| `YO_RIQNOMA.md` | Ko'chirilmadi | Mening `YORIQNOMA.md` (11-bo'lim D4) bor va u haqiqiy xatti-harakatga mos |
| `bilim_bazasi/*` (4 txt + `KATALOG.md`) | Ko'chirilmadi | Avvalgi KB zipidagi bilan ayniy; kitoblar faqat shaxsiy bot uchun (KATALOG.md: tarqatmang) |
| `bot.py` ning `from utils.smc_sessions import current_session` | Tuzatildi (D3) | v27.6 da shu funksiya yo'q: `import bot` ImportError. Mendagi modulda bor |
| `generate_signal(loss_streak=...)` | E'tiborga olinmaydi | Psixologiya darvozasi `bot._psychology_gate` da; indikatorda bloklasa zarar seriyasi hech qachon tozalanmay qolishi mumkin. v27.6 ning psixologiya testi baribir o'tadi |
| JSONL jurnalning ishlab chiqarishga ulanishi | Ulanmadi | v27.6 da natija hech qachon yechilmaydi (`update_entry_outcome` faqat testda). Bot SQLite jurnalini yuritadi va natijani o'zi yechadi; JSONL modul moslik uchun bor |
| Bot `chart_url` ni `/api/chart/<kalit>?t=` ko'rinishida yozishi | Ko'chirilmadi (ikkalasi qabul qilinadi) | Mening bot `/static/charts/<nom>.png?v=` yozadi (u ham faqat login bilan). `/api/chart` marshruti mavjud va ikkala URL shakli tekshiruvdan o'tadi |
| `bot_state["shadow_summary"]` (JSONL jurnalidan) va `bot_state["kill_switch"]` kalitlari, `/api/symbols_data` javobida | Ko'chirilmadi (analog bor) | `shadow_summary` ishlab chiqarishda bo'sh JSONL jurnalidan to'ldiriladi, `kill_switch` ni v27.6 boti hech qachon yozmaydi. Mening bot SQLite jurnalidan `shadow_stats` va MT5 holatidan `risk` ni yozadi, oyna shularni ko'rsatadi |

## 4. Funksiya-ma-funksiya (v27.6 da qo'shilgan elementlar)

| # | Element | v27.6 fayli | Mendagi holat |
|---|---|---|---|
| 1 | `GeminiBot._sanitize_sym` | bot.py | D4: qo'shildi (`EUR/USD` -> `EUR_USD`, bo'sh -> `UNKNOWN`) |
| 2 | `GeminiBot._update_symbol_dashboard` | bot.py | D4: qo'shildi (sinxron, xato signalni to'xtatmaydi, eski AI sababini saqlaydi) |
| 3 | `GeminiBot._handle_ai` (`chat_id` ixtiyoriy, standartlar, karta yangilash) | bot.py | D4: qo'shildi (+ `_store_ai_result`, `_write_analysis_state`) |
| 4 | `GeminiBot._review_signal` | bot.py | Bor |
| 5 | marshrut `/api/chart/<sym_key>` | utils/dashboard.py | D4: qo'shildi (`get_chart`) |
| 6 | `/api/symbols_data` + `ai_verdict` | utils/dashboard.py | Marshrut bor; D4: `ai_verdict` oq ro'yxati qo'shildi |
| 7 | `MT5Client.set_kill_switch_notifier` | utils/mt5_client.py | D4: qo'shildi |
| 8 | `MT5Client._notify_kill_switch` | utils/mt5_client.py | D4: qo'shildi (+ `_emit_alert`) |
| 9 | `MT5Client.check_weekly_drawdown`, `check_total_drawdown` | utils/mt5_client.py | Bor (D2) |
| 10 | `TelegramNotifier._sync_kill_switch_alert` | utils/telegram.py | D4: qo'shildi |
| 11 | `mt5_max_pos:`, `mt5_wk_dd:`, `mt5_tot_dd:` callbacklari | utils/telegram.py | D4: qo'shildi |
| 12 | Risk Status yangilanishi | utils/telegram.py | D4: qo'shildi |
| 13 | `weekly_loss_check`, `total_drawdown_check` | utils/risk_guard.py | D4: v27.6 imzosida; eski mantiq `*_status` |
| 14 | `max_pos` | utils/risk_settings.py | D4: taxallus; `weekly_dd`, `total_dd` bor (D2) |
| 15 | `record_signal`, `compute_r_multiple`, `summarize_journal`, `export_weekly_csv`, `load_entries`, `update_entry_outcome`, `summarize_group`, `_normalize_verdict`, `_rewrite_entries` | utils/shadow_journal.py | D4: `utils/shadow_jsonl.py` da, `shadow_journal` dan qayta eksport |
| 16 | `weekly_report.main` (`--journal`, `--csv`) | scripts/weekly_report.py | D4: qo'shildi |
| 17 | `mplfinance` ixtiyoriy importi | core/indicator.py | D4: qo'shildi |
| 18 | `calculate_quality` (ichki) | core/indicator.py | Analog: `GeminiIndicator._quality` |
| 19 | `TestWordPlanCompliance` (5 test) | tests/test_word_plan_compliance.py | D4: qo'shildi |
| 20 | `TestSMCBooksCompliance` (5 test) | tests/test_smc_books_compliance.py | D4: fayl o'zgarishsiz ko'chirildi |
| 21 | `check_trading_psychology`, `detect_engulfing`, `detect_order_blocks`, `calc_fibo_engulfing_levels`, `get_session_info`, `detect_asian_sweep` | utils/* | Bor (D3); natijalar v27.6 bilan solishtirildi: 0 farq |

## 5. v27.6 nuqsonlari (mening daraxtimga o'tkazilmadi)

| # | Nuqson | Oqibat | Mendagi holat |
|---|---|---|---|
| 1 | `bot.py` mavjud bo'lmagan `current_session` ni import qiladi | `import bot` ImportError: bot ishga tushmaydi | Funksiya `utils/smc_sessions.py` da bor; `import bot` ishlaydi |
| 2 | `/api/request_ai` kirishi tekshirilmaydi | Ixtiyoriy tur/simvol navbatga tushadi | Tur regexi va simvol ro'yxati tekshiruvi (400) |
| 3 | Haftalik/umumiy tekshiruvda NaN jimgina o'tadi | Noto'g'ri ma'lumotda limit ishlamaydi | NaN/matn: rad etiladi (xavfsiz tomonga) |
| 4 | Kill-switch xabari event loop tashqarisida yo'qoladi | Ogohlantirish kelmaydi | Loop yo'q bo'lsa `False`: xabar navbatda qoladi va keyin yuboriladi |
| 5 | JSONL jurnal natijasi hech qachon yechilmaydi | R-statistika bo'sh qoladi | Ishlab chiqarish jurnali SQLite: natija avtomatik yechiladi |

## 6. Tekshiruv natijalari

| Tekshiruv | Natija |
|---|---|
| `pytest tests/` (mening daraxtim + sizning fayllaringiz o'rnida stublar) | 1510 o'tdi, 2 skip (`requirements.txt` sizniki, mening daraxtimda yo'q), 0 xato (D3 da 1227 edi). Sizning `test_ai_key_rotation_tdd.py`, `test_ai_switching.py` va to'g'ri `requirements.txt` qo'shilganda 1533 o'tdi |
| `python -m unittest discover -s tests -t .` | 603 test, OK |
| v27.6 ning O'Z test fayllari (`test_word_plan_compliance.py`, `test_smc_books_compliance.py`) mening daraxtimda | 10/10 o'tdi |
| Shu fayllar v27.6 ning o'z daraxtida (boshlang'ich holat) | `bot.py` `current_session` ImportError: yig'ishda xato (v27.6 nuqsoni) |
| Dastlabki (RED) holat: v27.6 testlari D3 daraxtimda | 5 tadan 5 tasi yiqildi (shadow jurnal, `mt5_max_pos:`, imzolar, `max_pos`, `/api/chart`) — D4 ularni yashil qildi |
| D4 test fayli `tests/test_d4_v276_port.py` | 97 test, hammasi o'tdi (+ D4.1 tuzatishi: `tests/test_d4_1_session_tag.py`, 9 test) |
| Mutatsiya tekshiruvi (12 ta ataylab buzilish) | 12/12 ni testlar ushladi |
| Differensial tekshiruv (v27.6 vs mening funksiyalarim, tasodifiy kirish) | Fibo/Engulfing/OB 400 jadval, daraja 2000, sessiya 400, Osiyo sweep 400, psixologiya 5000: 0 haqiqiy farq |
| `black -l 88` + `flake8` (yangi fayllar) | toza |
| CRLF yaxlitligi (`telegram.py` 2978 CRLF, `mt5_client.py` 1506 CRLF + 1 eski yolg'iz CR, `database.py` tegilmagan) | saqlangan |
| Maxfiy kalit / xavfli chaqiruv skani | topilmadi |

## 7. Tavsiya va xulosa

1. **O'rnating:** D4 kumulyativ zip v27.6 dagi hamma funksiyani qamrab oladi va mening daraxtimdagi qo'shimchalarni (D2 limitlar, D3 psixologiya/Fibo, ikki hisob) saqlaydi. v27.6 zipining o'zini loyihaga qo'ymang: `bot.py` `import` bo'lmaydi va D2-D3 funksiyalari yo'qoladi.
2. **Tekshirib ko'ring:** Telegram -> MT5 menyusida ikki yangi tugma va Risk Status; dashboardda «Analiz so'rash» natijasi kartaga tushishi.
3. **Shartnoma o'zgarishi:** `risk_guard.weekly_loss_check`/`total_drawdown_check` endi v27.6 imzosida. O'z kodingiz eski imzo bilan chaqirsa `weekly_loss_status`/`total_drawdown_status` ga o'tkazing (ichki chaqiruvchilar faqat `mt5_client.py` va testlar edi).
4. **Cheklov:** tekshiruvlar sizning o'z fayllaringiz (`core/manager.py`, `utils/analytics.py`, `config/settings.yaml`, `.env` va b.) o'rnida stublar bilan o'tdi; jonli MT5 va Telegram bilan sinov o'tkazilmadi. Birinchi ishga tushirishda `scripts/check_install.py` ni yurgizing va demo hisobda kill-switch xabarini sinab ko'ring.
5. **Commit:** hech narsa commit qilinmadi; tavsiya etilgan xabarlar `PATCH_NOTES.md` boshida.
