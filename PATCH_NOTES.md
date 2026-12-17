# PATCH NOTES — Signal natijasi MT5 dan (2026-12-17)

**Muammo.** Virtual monitor (`utils/outcome.py`) faqat signalning ASL SL/TP1 darajasiga
qaraydi. SL yangilikdan keyin qo'lda o'zgartirilib, bitim MT5 da zarar bilan yopilsa, narx
asl SL ga tegmaydi — signal abadiy `PENDING`, statistika esa "natijalar kutilmoqda" deydi.
`process_breakeven_and_partial` ham yopilgan pozitsiyani faqat `mt5_trades` dan o'chirardi.

**Yechim.** Har monitor siklida (virtual tekshiruvdan oldin) bot MT5 deal tarixidan
yopilgan pozitsiyalarni oladi va PENDING signalga bog'laydi:

| Fayl | O'zgarish |
|------|-----------|
| `utils/signal_reconcile.py` (yangi) | Moslash va natijani aniqlash (sof funksiyalar). |
| `utils/database.py` | `signals.mt5_ticket` (migratsiya), `get_pending_signals_full`, `get_claimed_mt5_tickets`, `finalize_signal_from_mt5`, `get_stats()['pending']`. |
| `utils/mt5_client.py` | `get_closed_positions`, `get_server_utc_offset`. |
| `bot.py` | `_reconcile_signals_with_mt5` + `_monitor_loop` da chaqiruv. |
| `utils/telegram.py` | Statistikada kutilayotgan signallar; "Bugungi signallar" belgilari. |

Natija nomlari: `WIN (MT5)`, `LOSS (MT5)`, `BE (MT5)`; R — asl risk masofasiga nisbatan
haqiqiy yopilish narxidan. Yangi `.env` o'zgaruvchisi yoki kutubxona kerak emas.

**Qo'shimcha tuzatish (tarix oynasi).** MT5 deal vaqti broker server soatida (UTC dan
oldinda), shuning uchun `history_deals_get(..., now)` oxirgi ~2 soatdagi yopilgan bitimlarni
qirqib tashlardi. `utils/mt5_client.history_window_end()` hamma 5 chaqiruvda `date_to` ni
1 kun oldinga suradi: `check_daily_drawdown`, `check_weekly_drawdown`,
`get_deals_summary_by_magic`, `get_account_analytics`, `get_closed_positions`. Shuningdek
`get_deals_summary_by_magic` va `close_positions_by_magic` da `ensure_connected()` tuple'i
to'g'ri ochildi (ulanmagan MT5 da endi "ulanmagan" qaytadi).

**Yahoo ma'lumot uzilishlari.** Logda tasodifiy tickerlar (USDCHF, AUDUSD, GC=F ...) "possibly
delisted; no price data found" bilan yiqilardi, yakka so'rov esa ishlardi (yfinance 1.2.0 da
tekshirilgan). Sabab ehtimoli: skaner, monitor va alert tsikllarining bir vaqtdagi so'rovlari
va 0.5-1.5 s dan keyin darhol qayta urinish. `utils/exchange.py`: umumiy qulf (<= 2 so'rov),
4 urinish, pauza 1/3/6 s; hamma urinish bekor bo'lsa oxirgi sabab logga yoziladi. `bot.py`:
monitor narx ololmasa `[MONITOR] <symbol>: narx olinmadi` ogohlantirishi. Sabab Yahoo tomonida
cheklov ekanligi sandboxda sinab bo'lmaydi (Yahoo yopiq) — natijani konsolda kuzating.

**Cheklov.** Moslash: bir xil symbol + yo'nalish, signaldan keyin (<= 48 soat) ochilgan,
kirish narxi signal kirishidan <= 1.5 risk masofasida. MT5 deal vaqti — broker server
vaqti; u yangi tick bo'yicha aniqlanadi, aniqlanmasa kengroq oyna ishlatiladi.
MetaTrader5 haqiqiy terminalda sinalmagan (testlar soxta modul bilan).

---

# PATCH NOTES — Titan V27.2 SMC, xavfsizlik va ishonchlilik to'lqini (2026-12-10)

Bu to'plam avvalgi `titan_signal_fix.zip` ustiga qo'yiladi (fayllar o'z yo'li bilan
nusxalanadi). Hamma o'zgarish TDD bilan: avval test (qizil), keyin kod (yashil).

## 1. Ishga tushirishdan OLDIN (majburiy)

`.env` ga qo'shing (qiymatlarni o'zingiz o'ylab toping, kodga yozmang):

| O'zgaruvchi | Nima uchun |
|-------------|-----------|
| `WEBHOOK_SECRET` | `/webhook` uchun maxfiy so'z. O'rnatilmasa `/webhook` 503 qaytaradi (yopiq). |
| `DASHBOARD_PASSWORD` | Dashboard paroli (yoki `settings.yaml` da `web: {password: ...}`). Eski `gemini2024` rad etiladi; parol yo'q bo'lsa kirish o'chiq. |
| `DASHBOARD_SECRET_KEY` | Ixtiyoriy. Berilmasa har ishga tushishda tasodifiy; qayta ishga tushganda sessiyalar tugaydi. |
| `DASHBOARD_HTTPS=1` | Ixtiyoriy. Cookie ga `Secure` qo'shadi (HTTPS ortida ishlasangiz). |
| `ROBOT_ENV_PASSTHROUGH` | Ixtiyoriy. Robotga berilishi KERAK bo'lgan nomlar (vergul bilan). Sukut: hech qanday sir berilmaydi. |

TradingView alert JSON ga `"secret": "<WEBHOOK_SECRET>"` qo'shing (yoki
`X-Webhook-Secret` sarlavhasi). `symbol` `settings.yaml` dagi `symbols` ro'yxatidan
bo'lishi shart (masalan `XAU/USD`).

## 2. Nima o'zgardi

| Fayl | O'zgarish |
|------|-----------|
| `utils/dashboard.py` | Qayta yozildi: `/webhook` autentifikatsiyasi, parol/kalit env dan, urinishlar cheklovi (5 xato / 5 daqiqa -> 429), 16 KB so'rov chegarasi, cookie bayroqlari, holatni fayldan qayta yozmaslik. |
| `utils/webhook_guard.py` (yangi) | Maxfiy so'z, signal tekshiruvi, eskirganlik. |
| `utils/webhook_queue.py` (yangi) | Navbat: bitta qulf, atomik yozuv. |
| `utils/news.py` | `blocking_events(symbol)` (holatsiz, instrument bo'yicha), `fetch_news` 10 s timeout + 10 daqiqa kesh + xatoda eski ma'lumot. |
| `utils/signal_gate.py` (yangi) | Bir xil (simvol, yo'nalish) setup oyna ichida qayta yuborilmaydi. |
| `utils/ai_engine.py` | `parse_verdict()`; RAG qidiruvi alohida oqimda; `None` matni promptga tushmaydi. |
| `utils/rag_engine.py` | Vektorlashtirilgan qidiruv (keshli matritsa), `search` har doim matn qaytaradi. |
| `utils/exchange.py` | 60 s kesh (`exchange.cache_ttl_sec`, 0 = o'chiq), bir xil so'rovlarni birlashtirish, `closed_only`, `get_running_loop`. `PERIOD_DAYS` va `_fetch_sync` imzosi o'zgarmadi. |
| `utils/database.py` | `mark_signal_result` faqat PENDING ni belgilaydi (ikki marta yozilmaydi), R haqiqiy TP1/SL dan; `update_signal_result` realized_pnl yozadi; `get_period_pnl` `WIN (TP1)`/`LOSS (SL)` ni ham sanaydi; ulanish xatoda ham yopiladi; `DatabaseManager("x.db")` ishlaydi. |
| `utils/persistence.py` | Atomik yozuv (vaqtinchalik fayl + `os.replace`). |
| `utils/robot_manager.py` | To'xtatishda PID buyruq qatori tekshiriladi; robotga sirlar berilmaydi; log fayli yopiladi. |
| `utils/tg_channel_reader.py` | `.session` fayli `chmod 600` (Windows da ACL ga tayaning). |
| `core/genetic_optimizer.py` | `fitness` `WIN (TP1)`/`LOSS (SL)` ni tushunadi, SKIP/PENDING ni yo'qotish sanamaydi. Mantiq (WIN -> +tp_mult, LOSS -> -1) o'zgarmadi. |
| `utils/optimizer_guard.py` (yangi) | Taklifni xavfsiz qo'llash va YAML da faqat bitta kalitni yangilash. |
| `bot.py` | `_handle_webhook_batch` / `_process_webhook_item`, `_review_signal` (yangilik -> darvoza -> AI), `_apply_evolution`. Skaner tsikli shularni chaqiradi. |
| `tests/test_position_sizer.py` | `test_minimum_lot_enforced` yangi shartnomaga o'tkazildi (pastga qarang). |
| `ARCHITECTURE.md` | Yangi modullar, qoidalar, tarix. |

## 3. Xulq-atvor o'zgarishlari (bilib qo'ying)

1. **Yangilik bloki birinchi marta ishlaydi.** Avval u "bir martalik ogohlantirish"
   metodiga tayanardi va hech qachon bloklamasdi. Endi instrumentga tegishli valyuta
   (EUR/USD -> EUR, USD) bo'yicha High yangilikdan 30 daqiqa oldin va 15 daqiqa keyin
   signal to'xtatiladi. Sozlash: `news: {block_signals, block_before_min, block_after_min}`.
2. **Takror signallar kamayadi.** Bir xil (simvol, yo'nalish) setup taymfreym oynasi
   ichida (1h -> 60 daqiqa) bir marta ko'rib chiqiladi. `smc.signal_cooldown_min` bilan o'zgartiring
   (0 = o'chiq). AI rad etsa ham xabar bir marta chiqadi.
3. **AI xatosi "rad etish" emas.** "AI RAD ETDI" xabari faqat haqiqiy rad uchun; AI ishlamasa
   (kalitlar band va h.k.) darvoza ochiladi, 30 daqiqada bir marta ogohlantirish keladi.
4. **Yopilmagan sham.** `smc.closed_candle_only: true` qilsangiz skaner faqat yopilgan shamlar bilan
   ishlaydi (sukut: o'chiq, avvalgi xatti-harakat).
5. **Genetik optimizator** hozir ham ishlamaydi (`get_stats` da `history` kaliti yo'q). Men
   uni yoqmadim: fitness funksiyasi tarafkash, tarix kam. Kelajakda yoqilsa ham `smc.genetic_autoapply: false`
   bo'lsa faqat taklif beradi; yoqilsa qadam <= 3 punkt, pastki chegara 60, kamida 30 yozuv.
6. **Webhook** signali endi `settings.yaml` dagi simvolga, to'g'ri tomonli SL/TP ga ega bo'lishi va 300 s dan
   eski bo'lmasligi shart; PANIC rejimida navbat o'qilmaydi.
7. Robotlar endi `TELEGRAM_BOT_TOKEN`, `*_API_KEY`, `*PASSWORD*` kabi o'zgaruvchilarni meros qilmaydi.
   Robotingiz ularga tayansa, `ROBOT_ENV_PASSTHROUGH=NOM1,NOM2` bering.

## 4. Test to'qnashuvi (bitta)

`tests/test_position_sizer.py::test_minimum_lot_enforced` eski shartnomada "juda kichik risk ->
lot = min_lot" deb kutardi (rejadagi riskdan oshib ketadi). Bu sizning yangi
`test_lot_sizing::test_below_min_lot_means_no_trade_not_min_lot` va
`test_mt5_client_guard::test_calculate_lot_floors_and_rejects_below_min` testlariga zid edi.
Test yangi shartnomaga o'tkazildi: minimal lot sig'masa `lot_size == 0.0`, `below_min is True`.

## 5. Tekshiruv natijasi (sandbox)

- To'liq to'plam (A + B): 690 o'tdi, 6 ta yiqildi. Yiqilganlar mening o'zgarishimga bog'liq emas:
  `test_dashboard_full` (`templates/index.html` yo'q), `test_docx_convert` (`D:\resume\...`),
  `test_file_reading_tdd` (modul yo'q), `test_fundamental_symbol_detection` x2 (mening stubim),
  `test_symbol_accuracy_tdd` (yfinance tarmog'i bloklangan). Ular sizning mashinangizda alohida tekshirilsin.
- Yangi testlar eski kodda yiqiladi (baza 9, genetik 7, robot 5, atomik yozuv 2, RAG 2, sessiya 3,
  dashboard 18/20, RAG+OCR 6/10), yangisida o'tadi.
- Yangi fayllar `black --line-length 88` va `flake8` dan o'tdi. Mavjud fayllar butunlay qayta formatlanmadi,
  CRLF/LF ularning asl holatida saqlandi.
- Sandboxda `utils/price_fetcher`, `chart_generator`, `web_search`, `analytics`, `tradingview`,
  `sms`, `websocket_client`, `mt5_signal` modullari ko'rinmadi: ularga tegishli testlar va kod tekshirilmadi.

## 6. Keyingi to'lqin

Bu bo'limdagi ishlarning ko'pi **C to'lqinida bajarildi** (10-bo'limga qarang): `mt5_client` da $ bo'yicha
risk tekshiruvi, kunlik DD ni oldindan hisoblash, umumiy ochiq risk, narx alert kesishuvi, parallel
skanerlash, `monitor_loop` da sham high/low. Hali QILINMAGANI: signal-tarix va MT5 yopilgan bitimlar
CSV si bilan haqiqiy statistika (10.6-bo'lim).

## 7. Taklif etilgan commit xabarlari

```
fix(webhook): maxfiy so'z, signal tekshiruvi, eskirgan signallarni tashlash
fix(dashboard): parol va sessiya kaliti env dan, urinishlar cheklovi
fix(news): instrument bo'yicha holatsiz yangilik bloki, timeout va kesh
feat(signal): SignalGate bilan takror signallarni to'xtatish
fix(ai): parse_verdict, RAG qidiruvi alohida oqimda va tez
perf(exchange): qisqa kesh, bir xil so'rovlarni birlashtirish, closed_only
fix(db): natijani faqat PENDING ga yozish, haqiqiy R, ulanish oqishi
fix(persistence): atomik yozuv
fix(robots): PID tekshiruvi, sirsiz muhit
fix(tg-reader): sessiya fayli chmod 600
refactor(optimizer): faqat taklif, xavfsiz qo'llash
test(position-sizer): min lot shartnomasi yangilandi
docs(arch): ARCHITECTURE.md va PATCH_NOTES.md yangilandi
feat(rag): skanerlangan PDF lar uchun OCR zaxirasi va _OCR.txt keshi
fix(rag): build_index matn chiqarishni alohida oqimda bajaradi
fix(indicator): pivot n sham keyin tasdiqlanadi (2n emas), pivot yo'q bo'lsa BOS/sweep yo'q
feat(mtf): skaner oynasidan yuqori oyna (1h -> 4h), mtf.higher_tf bilan almashtiriladi
perf(scan): simvollar parallel skanerlanadi (scan.concurrency), xato izolyatsiyasi
fix(monitor): signal natijasi sham high/low bo'yicha, bir shamda ikkalasi tegsa LOSS
fix(alerts): narx alert daraja kesib o'tilganda ishlaydi (1m high/low), bir marta
feat(mt5-risk): $-SL qayta tekshiruvi, kunlik byudjet oldindan, umumiy ochiq risk limiti
feat(tools): scripts/risk_guard_settings.py risk sozlamalarini ko'rish/o'zgartirish
test(wave-c): 143 yangi test; test_mt5_spread_check soxta MT5 ga positions_get qo'shildi
docs(arch): ARCHITECTURE.md va PATCH_NOTES.md C to'lqini bilan yangilandi
```

## 8. Eslatma

`utils/telegram.py` ichidagi yordam matnida haqiqiy MT5 login raqami misol sifatida yozilgan.
Kodni git/zip orqali ulashsangiz, uni `12345678` kabi soxta raqamga almashtiring.

## 9. B to'lqini: bilim bazasi uchun OCR zaxirasi

SMC darsligi (344 sahifa), Simple Trading Book (62) va Fibo/TEXO (5) rasm-PDF edi: bot ulardan
matn ola olmasdi. Endi:

| Fayl | O'zgarish |
|------|-----------|
| `utils/ocr_fallback.py` (yangi) | Matnsiz sahifalarni `pdftoppm` + `tesseract` bilan o'qiydi, natijani `<nom>_OCR.txt` ga keshlaydi (PDF ning SHA-1 i bilan bog'langan). Argument ro'yxati, shell yo'q, til kodi tekshiriladi, bitta sahifa xatosi hammasini to'xtatmaydi. |
| `utils/rag_engine.py` | PDF avval keshdan o'qiladi; sahifalarning >= 30% i matnsiz bo'lsa OCR ishlaydi. Indeksda `x.pdf` va `x_OCR.txt` takror kirmaydi (manba: `x.pdf`). `build_index` matn chiqarishni alohida oqimda bajaradi. Ro'yxatda (`get_kb_stats`) kesh fayllari ko'rinmaydi. |
| `bilim_bazasi/*_OCR.txt` (3 ta tayyor) | Yuqoridagi 3 PDF uchun tayyor kesh (200 dpi, `eng`): SMC darslik 317 sahifa / 288 646 belgi, Simple-Trading-Book-2 54 sahifa, Fibo 2 sahifa. PDF lar bilan BIR PAPKAGA qo'ying: serverda tesseract kerak emas. |
| `tests/test_ocr_fallback.py`, `tests/test_rag_ocr_integration.py` | 38 test. |

**Tayyor keshni ishlatish:** `bilim_bazasi/` ga `SMC_TRADING_DARSLIKLAR_OCR.txt`,
`Simple-Trading-Book-2_OCR.txt`, `FIBO_STRATEGY_TEXO_TRADE_OCR.txt` ni PDF lar yoniga qo'ying
(PDF nomlari aynan shunday bo'lishi shart, fayllar o'zgarmagan bo'lsin: kesh SHA-1 bilan tekshiriladi), keyin
`python3 build_vectors.py` bilan indeksni qayta quring (Gemini embedding kvotasi sarflanadi).

**Muhit o'zgaruvchilari (ixtiyoriy):** `RAG_OCR=0` (OCR o'chiq; tayyor kesh baribir o'qiladi),
`RAG_OCR_LANGS=eng`, `RAG_OCR_DPI=200`.

**Cheklov:** OCR sifati o'rtacha. Darslikda o'zbekcha matn portugal/ispancha chizma yozuvlari bilan aralash,
tesseract da o'zbek (lotin) tili yo'q; sinovda `eng` + 200 dpi eng aniq chiqdi (`faqat`, `1,5%` to'g'ri; `eng+tur` va 110 dpi da `fagat`, `1,596` xatolari ko'p). Shovqinli qatorlar tozalanadi, lekin
xatosiz emas. Muhim bo'limlarni `_OCR.txt` da qo'lda tuzatsangiz, PDF o'zgarmaguncha saqlanadi.
Strategiya-5 hujjati hali bilim bazasida: uni olib tashlash sizning qaroringiz (hisobotga qarang).

## 10. C to'lqini: indikator, MTF, parallel skaner, monitor, alert, MT5 xavf himoyasi

**Qo'yish tartibi:** `titan_signal_fix.zip` -> `titan_wave_a.zip` -> `titan_wave_b.zip` -> **`titan_wave_c.zip`**
(har biri o'z yo'li bilan nusxalanadi). C to'lqini `bot.py`, `core/indicator.py`, `core/watcher.py`,
`utils/mt5_client.py` ni A to'lqinidagi holati USTIGA o'zgartiradi: bu fayllarni o'zingiz qo'lda tahrirlagan
bo'lsangiz, ustidan yozishdan oldin nusxa oling. `config/settings.yaml` ga TEGILMAGAN (7-bo'lim pastida namuna fayl).

### 10.1 Nima o'zgardi

| # | Muammo (sababi) | Yechim | Fayl |
|---|-----------------|--------|------|
| 1 | Pivot (fractal) `2*swing_len` sham kechikib tasdiqlanardi; pivot topilmasa daraja `0` deb olinib, "BOS/sweep" sharti yolg'on bajarilishi mumkin edi; eng yangi tasdiqlangan pivot hisobga olinmasdi | Pivot ekstremumdan `swing_len` sham keyin tasdiqlanadi (kelajak ma'lumoti ishlatilmaydi, keyinroq o'zgarmaydi); pivot yo'q bo'lsa BOS/sweep yo'q (`None`) | `core/indicator.py` |
| 2 | Skaner `1h`, "yuqori oyna" ham qattiq `1h` edi: MTF filtri 1h ni 1h bilan solishtirardi | `utils/timeframes.py`: 1h -> 4h (5m/15m -> 1h, 30m -> 4h, 4h -> 1d); `mtf.higher_tf` qo'lda bersa, o'sha | `utils/timeframes.py`, `core/watcher.py`, `bot.py` |
| 3 | 13 simvol ketma-ket skanerlanardi (sekin davr) | `scan.concurrency` (sukut 3) ta simvol parallel; har simvoldan keyin `scan.pause_sec` (sukut 10); bitta simvol xatosi boshqalarni to'xtatmaydi | `bot.py` |
| 4 | Virtual monitor 5 daqiqada bitta 15m YOPILISH narxini ko'rardi: SL/TP ga soya bilan tegish o'tkazib yuborilardi | Signal vaqtidan beri 15m shamlarning high/low i; birinchi tegish yutadi; BIR shamda ikkalasi tegsa konservativ `LOSS (SL)` | `utils/outcome.py`, `bot.py` |
| 5 | Price alert faqat narx darajaning 0.1% ichida bo'lganda ishlardi; narx faqat skaner siklida yangilanardi, gap/soya o'tkazib yuborilardi | Har 30 s da 1m shamlar high/low i bilan KESIB o'tish tekshiriladi (birinchi kuzatuvda narx qaysi tomonda ekani eslab qolinadi); 0.1% yaqinlik ham avvalgidek; bir marta xabar | `bot.py` |
| 6 | `$SL` yoqilganda risk tekshiruvi ASL SL bo'yicha o'tardi, keyin SL kengaytirilardi (limit aylanib o'tilardi) | YAKUNIY SL (`$SL` va brokerning minimal masofasi bilan) bo'yicha risk qayta tekshiriladi | `utils/mt5_client.py` |
| 7 | Kunlik zarar limiti faqat OSHIB bo'lgandan keyin to'xtatardi; bitta savdo limitdan oshirib yuborishi mumkin edi | Savdodan OLDIN: bugungi zarar + shu savdo SL ga yetsa limitdan oshsa, bloklanadi (`mt5_daily_dd_precheck`) | `utils/risk_guard.py`, `utils/mt5_client.py` |
| 8 | Ochiq pozitsiyalarning jami riski hech qayerda cheklanmasdi | Hamma ochiq pozitsiya SL ga yetganda yo'qotiladigan jami summa + yangi savdo <= `mt5_max_open_risk_pct` (breakeven/foydali SL = 0 risk; SL siz pozitsiya = bitta savdo limiti deb hisoblanadi; pozitsiyalarni o'qib bo'lmasa blok) | `utils/risk_guard.py`, `utils/mt5_client.py` |
| 9 | Risk sozlamalarini o'zgartirishning qulay yo'li yo'q edi | `python scripts/risk_guard_settings.py [nom qiymat]` (qiymat tekshiriladi; bot ishlab turganda ham kuchga kiradi) | `utils/risk_settings.py`, `scripts/risk_guard_settings.py` |

### 10.2 Xulq-atvor o'zgarishlari (bilib qo'ying)

| Nima | Qanday sezasiz | Qaytarish |
|------|----------------|-----------|
| Pivot 5 sham oldin tasdiqlanadi | Signallar soni va vaqti o'zgaradi (odatda ertaroq) | Kod tuzatish: A to'lqinidagi `core/indicator.py` ni qaytaring |
| MTF endi 4h trendi | Avval 1h=1h edi; filtr endi haqiqiy yuqori oynaga qaraydi, o'tgan/rad etilgan signallar to'plami o'zgaradi | `mtf.higher_tf: 1h` (eski) yoki `mtf.enabled: false` |
| Parallel skaner | Davr qisqaradi; birja/yfinance so'rovlari bir vaqtda 3 tagacha | `scan.concurrency: 1` |
| Monitor high/low | Statistikada yutuq ulushi pasayishi mumkin (avval soyalar sezilmasdi): bu aniqroq, yomonroq emas | Kod tuzatish (switch yo'q) |
| Price alert | Gap yoki soya bilan o'tgan darajalar endi ham xabar beradi | Kod tuzatish (switch yo'q) |
| MT5: `$SL` limiti, kunlik byudjet, ochiq risk | Savdo xabarida yangi rad sabablari: "Risk limiti ($-SL ...)", "Kunlik zarar byudjeti yetmaydi", "Umumiy ochiq risk ..." | `risk_guard_settings.py precheck 0` va `open_risk 0` |

**MT5 standart qiymatlari:** `mt5_daily_dd_pct = 3` (avvalgidek), `mt5_max_risk_pct = 3` (avvalgidek),
**yangi:** `mt5_daily_dd_precheck = 1`, `mt5_max_open_risk_pct = 6`. Misol: 2% riskli savdolar bilan 3 ta
ochiq savdodan keyin 4-si bloklanadi (breakeven ga o'tgan savdolar risk hisobiga kirmaydi). $70 hisobda
20 pip SL li 0.01 lot ($2.00) kunlik byudjetga ($2.10) zo'rg'a sig'adi: bugun $0.10 dan ko'p yo'qotilgan bo'lsa,
yangi savdo bloklanadi. Bu dastur xatosi emas, qoida shunday.

**MT5 tekshiruv tartibi (`open_trade`):** ulanish -> kunlik zarar limiti -> spread -> bitta savdo riski
-> ($SL/min masofadan keyin) risk qayta -> kunlik byudjet -> umumiy ochiq risk -> `order_send`.

### 10.3 Birinchi ishga tushirish (demo hisobda!)

1. Zipni oching, fayllarni loyiha papkasiga nusxalang (`config/settings_wave_c_snippet.yaml` o'qilmaydi, faqat namuna).
2. `python scripts/risk_guard_settings.py` bilan qiymatlarni ko'ring.
3. `python -m pytest tests -q` (6 ta muhitga bog'liq xato normal: 10.5-bo'lim).
4. Botni DEMO MT5 hisobda ishga tushiring; logda `[SCANNER]`, `[ALERT]`, `[MONITOR]` qatorlarini kuzating.
5. Bir necha kun natijani qo'lda tekshiring, keyingina real hisob haqida o'ylang.

### 10.4 Tekshiruv natijasi (sandbox)

| Tekshiruv | Natija |
|-----------|--------|
| Yangi testlar | 143 ta (pivot 12, MTF 17, parallel skaner 14, monitor 17, alert 10, risk_guard 30, MT5 risk 18, risk sozlamalari 25) |
| To'liq to'plam | 833 o'tdi, 6 muhit xatosi (10.5) |
| Mutatsiya | Yangi testlar eski (C dan oldingi) kodda yiqiladi: pivot 8/12, MTF 2, skaner 14/14, monitor 2, alert 10/10, MT5 risk 9/18; risk qatlamining 8 ta mutanti (SL qayta tekshiruv, byudjet, ochiq risk, fail-closed, SL siz pozitsiya, breakeven, ikkala chegara `==`) hammasi aniqlandi |
| Linter | Yangi fayllarda `black --line-length 88` va `flake8` toza. Mavjud fayllar qayta formatlanmadi (diff kichik qolsin) |
| Python 3.9 sintaksisi | `ast.parse(feature_version=(3, 9))` bilan 18 fayl o'tdi |
| Maxfiylik skani | zip ichida token, API kalit, parol, `.env`, `*.session`, `*.db`, MT5 login yo'q |

Bitta mavjud testga teginildi: `tests/test_mt5_spread_check.py` dagi soxta MT5 ga `positions_get()` qo'shildi
(yangi umumiy risk tekshiruvi uni chaqiradi; haqiqiy MT5 da bu funksiya doim bor).

### 10.5 Sandbox da o'tmaydigan 6 test (kod xatosi emas)

| Test | Sabab |
|------|-------|
| `test_dashboard_full` | `templates/index.html` yo'q (loyiha fayli yuklanmagan) |
| `test_docx_convert` | `D:\resume` yo'li faqat Windows kompyuteringizda bor |
| `test_file_reading_tdd` | `PyPDF2` moduli sandbox da o'rnatilmagan (sizda `pip install PyPDF2` bilan o'tadi) |
| `test_fundamental_symbol_detection` x2 | `utils/price_fetcher.py` yuklangan fayllar orasida yo'q edi: sandbox da vaqtinchalik stub (async) ishlatildi, test esa sinxron `str` kutadi. Zipga kiritilmagan; sizning haqiqiy modulingiz bilan o'tishi kerak |
| `test_symbol_accuracy_tdd` | yfinance tarmoq so'rovi: sandbox yahoo ni bloklaydi ("Oltin ma'lumotlarini olib bo'lmadi") |

### 10.6 Hali QILINMAGAN (sizning ma'lumot/qaroringiz kerak)

| Ish | Nima kerak |
|-----|------------|
| Haqiqiy statistika (win rate, R, DD) | Signal tarixi (`signals` jadvali CSV) va MT5 yopilgan bitimlar CSV si. Ularsiz foyda haqida da'vo qilib bo'lmaydi |
| Sifat balli (quality) arifmetikasi | BOS-buy premium zonada maksimal 80 ball oladi, `min_quality` 75: chegara juda tor. Strategiya qarori: tarixiy ma'lumotda sinab ko'rib belgilanadi |
| `min_rr` (ishlatilmaydigan atribut), `loss_streak` parametri | Strategiya qarori: kerak bo'lsa ulanadi, bo'lmasa olib tashlanadi |
| `settings.yaml` dagi o'lik kalitlar (`session`, `ob_strength`, `fibo_target_tp2`, `filters`...) | Qaysi biri kerakligini bilishingiz kerak; men o'zgartirmadim |
| Bilim bazasi: Strategiya-5 va huquqiy hujjatlar | Bazada qoldirish/olib tashlash sizning qaroringiz |
| Demo hisobda jonli sinov | Siz bajarasiz: yuqoridagi 10.3 |


## 11. "Bot ishlamadi": o'rnatishni tekshirish (to'liq paket)

**Topilgan xavf:** C to'lqinidagi `utils/mt5_client.py` `utils/spread_guard.py` ni import qiladi, bu fayl
FAQAT `titan_signal_fix.zip` da. Shu zip o'rnatilmagan bo'lsa (yoki `telegram.py`/`position_sizer.py`
eski qolsa) bot ishga tushmasdan `ImportError: cannot import name 'spread_guard'` bilan to'xtaydi;
`watchdog.py` uni qayta-qayta yoqadi, tashqaridan "bot ishlamadi" ko'rinadi. Sandboxda sinaldi:
eski fayllar + A + B + C (signal_fix siz) -> shu xato; signal_fix bilan -> bot yoqiladi.

**Tekshirish (loyiha papkasidan):**

```
.venv_311\Scripts\python.exe scripts\check_install.py
```

Chiqish: `XATO` (bot yurmaydi) va `OGOHLANTIRISH`, har biriga "Tuzatish" qatori. Chiqish kodi 1 = XATO bor.
Skript hech narsani o'zgartirmaydi; `.env` dagi faqat kalit NOMLARI tekshiriladi, qiymatlar chop etilmaydi.

**To'liq paket:** `titan_full_v27.2.zip` signal_fix + A + B + C ning oxirgi fayllarini bitta joyda beradi:
tartib muhim emas. Loyihangizning asosiy fayllari (`core/manager.py`, `utils/analytics.py`,
`utils/chart_generator.py`, `utils/lot_sizing.py`, `utils/mt5_stats.py`, `utils/price_fetcher.py`,
`utils/web_search.py`, `watchdog.py`, `config/settings.yaml`, `.env`) paketda YO'Q: ularga tegilmaydi.

**Taklif etilgan commit:** `feat(install): scripts/check_install.py — yetishmayotgan/eski fayl va import xatosini aniqlash`

**Ogohlantirish:** bu dastur-texnik tuzatishlar, moliyaviy maslahat yoki foyda kafolati emas. Xulq-atvor
o'zgarishlari (pivot, MTF) signal sifatini yaxshilashi ham, o'zgartirishi ham mumkin: faqat sinov va
tarixiy ma'lumot ko'rsatadi.
