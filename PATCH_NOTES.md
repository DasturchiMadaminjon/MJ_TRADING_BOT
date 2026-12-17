# PATCH NOTES — Admin panel va mijoz ilovasi a434936 ga moslandi (2026-12-17)

**Nima.** Oldingi `titan_admin_panel` va `titan_mijoz_ilova` patchlari eski chiziq (f562afe) uchun tuzilgan edi.
`mj_trading_admin.py`, `mj_trading_client.py` a434936 da o'zgarmagani uchun o'zgartirishlar toza tushdi; yangi fayllar mustaqil.

- **Admin panel 404.** Panel botning dashboardiga (`http://127.0.0.1:8080`) ulangan edi: unda `/admin/*` yo'q. Litsenziya serveri
  (`license_server.py`) **8090** da. Panelda «Server / Domen» = `http://127.0.0.1:8090`. Endi 404/403/5xx da xom HTML emas,
  sababi aytiladi (`utils/admin_errors.py`).
- **Mijoz ilovasi "bot.bat topilmadi".** Ilova faqat joriy papkadagi `bot.bat` ni qidirardi; repoda `bot_bat.bat` / `bot_start.bat`.
  Endi qidiruv ilova papkasidan boshlanadi, 3 nom bilan, 2 daraja yuqoriga (`utils/launcher_path.py`); ishga tushirgich o'z papkasidan ishlaydi.
  Tezkor yechim (patchsiz): `bot_bat.bat` nusxasini `bot.bat` deb nomlab, ilova papkasiga qo'ying.
- **Yangi testlar:** `tests/test_admin_errors.py` (8), `tests/test_launcher_path.py` (8), `tests/test_gui_wiring.py` (5: GUI fayllar yordamchilarni
  chaqirishi, `ast` bilan, tkinter kerak emas).

**Halol chegara.** Tkinter oynalari sandboxda ochilmadi: tugmalar bosilishi va oynadagi matn ko'rinishi Windows'da sizning tekshiruvingizni kutadi.
EXE (`build_exe.bat`) qayta yig'ilishi kerak: `utils/` papkasi ildizda bo'lgani uchun PyInstaller yangi modullarni o'zi topadi.

**Xavfsizlik eslatmasi (o'zgarmadi).** `license_server.py` da standart admin kaliti kodda yozilgan (`MJ_ADMIN_SECRET` berilmasa ishlatiladi). `.env` ga o'z kalitingizni qo'ying.

**Tavsiya etilgan commitlar.** `fix(admin): explain HTTP errors and point to license server port 8090`;
`fix(client): locate launcher bat next to the app and in parent folders`.

# PATCH NOTES — GENETIK KOD fayli (2026-12-17)

**Maqsad.** Dasturni noldan qayta yozish mumkin bo'ladigan yagona hujjat: `GENETIK_KOD.md`.

**Tarkib.** 13 bo'lim: master protokol, maqsad, texnologiya va ishga tushirish, papka tuzilmasi, sozlamalar,
baza, signal hayot sikli (halqalar, darvozalar tartibi, xabar formati), algoritmlar (SMC, lot, risk, natija qoidasi,
reconcile), MT5 oqimi, Telegram, o'zgarmas qoidalar, TDD bilan qayta qurish tartibi (11 qadam), tekshirib bo'lmaydigan joylar.
Modullar/imzolar, jadvallar, tugmalar, callback'lar, `.env`/`settings.yaml`/baza kalitlari, testlar ro'yxati koddan
avtomatik chiqariladi (`<!-- AUTO:... -->`).

**Yangilash.** Kodni o'zgartirgach: `python scripts/genetic_index.py --write`. Aks holda
`tests/test_genetic_code.py::test_genetic_code_auto_blocks_match_the_code` qizaradi. Qo'lda yozilgan
bo'limlar (ayniqsa §7 algoritmlar) o'zgarsa, ularni qo'lda yangilang.

**Chegara (halol).** Fayl kod bilan SINXRON turishi test bilan kafolatlanadi, lekin "noldan yozsa aynan shu bot chiqadi"
deb test bilan isbotlab bo'lmaydi. Funksiya ichidagi mantiq (formulalar, chegaralar) §7 da qo'lda yozilgan.
Yangi `.env.example` faqat NOMLARNI beradi (qiymatsiz).

**Tavsiya etilgan commit.** `docs(genetic-code): add GENETIK_KOD.md with code-synced index and .env.example`

# PATCH NOTES — TP-split tiklash va lokal tarmoqqa moslash (2026-12-17)

**Nima bo'ldi.** GitHub `main` (f562afe) lokal tarixdan (017f939, 14-dekabr) FUNKSIONAL ESKI
chiziq. Oldingi zip/patchlar f562afe asosida qurilgan edi; ular lokal fayllar ustiga
ko'chirilganda `bot.py`, `utils/database.py`, `utils/mt5_client.py`, `utils/telegram.py`
yangi kodlarni (ko'p hisobli `login`, xavf ogohlantirishlari, psixologiya/kitob shlyuzlari,
dashboard) va commit qilinmagan TP-split kodini yo'qotdi (a434936 da 202 test qizil).

**Nima qilindi.**
- Fayllar 3-tomonlama birlashtirildi: asos f562afe, lokal 017f939, mening o'zgarishlarim;
  017f939 ga nisbatan faqat qo'shimchalar qoldi (reconcile, Yahoo, tarix oynasi).
- TP-split qayta yozildi (testlar va `core/manager.py` talabi asosida): `open_trade_split_all_accounts`,
  `split_volume_for_targets`, `open_trade(dollar_basis_vol)`, `mt5_trades.no_partial`,
  mustahkamlangan `process_breakeven_and_partial`; Telegram tugmalari `mt5_open_tp:` va `mt5_open_split:`.
- `tests/test_tp_split.py` mt5 modulini har sinfda mahkamlaydi (boshqa test avval import qilsa `mt5=None` bo'lardi).
- Bir TP oqimi testlari (`test_manager_risk_flow`, `test_multi_account_trades`) `mt5_tp_split=OFF` bilan.

**Natija.** To'liq test: 3 qizil (017f939 dagi bilan bir xil: docx, pdf, xauusd/spx) va 14 oldindan mavjud
xato (telegram_buttons, tarmoq/PDF); qolgani yashil (1967 o'tdi, 017f939 da 1834).

**Tiklab bo'lmaydigan.** Shu fayllardagi boshqa commit qilinmagan o'zgarishlar (masalan Sozlamalarda
`mt5_tp_split` tugmasi bo'lsa) dalil qolmagani uchun qayta yozilmadi. IDE "Local History/Timeline" ni tekshiring.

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

**Yahoo timeout (sabab aniqlandi).** `yf_diag.py` natijasi (foydalanuvchi mashinasi, yfinance 1.2.0):
1h uchun `730d` ~478 KB (17 ming qator) 10 s standart timeout'ga sig'may uzilgan
(`curl: (28) Operation timed out`), 730d: 1/3-2/3 muvaffaqiyat; 365d, 90d, 30d: 3/3. yfinance buni
"possibly delisted; no price data found" deb ko'rsatadi. `utils/exchange.py`: `period_for()` soatlik
(1h/4h) so'rovni kerakli shamlarga yetadigan eng kichik davr (30/90/180/365/730 kun) bilan
boshlaydi, sham yetmasa `next_period()` bilan kattalashtiradi; `YAHOO_TIMEOUT_SEC = 20`.
`PERIOD_DAYS` o'zgarmadi (u endi yuqori chegara). 15m va boshqa timeframe'lar avvalgidek.

**Admin panel 404.** Panel `http://127.0.0.1:8080` ga ulangan edi: bu botning dashboardi, unda
`/admin/*` yo'laklari yo'q. Litsenziya serveri (`license_server.py`) **8090** da ishlaydi. Panelda
«Server / Domen» = `http://127.0.0.1:8090`. Endi panel 404/403/5xx da xom HTML emas, sababini
aytadi (`utils/admin_errors.py`).

**Mijoz ilovasi: "bot.bat fayli topilmadi".** Ilova faqat joriy papkadagi `bot.bat` ni qidirardi;
repodagi fayl `bot_bat.bat` / `bot_start.bat`. Endi qidiruv ilova papkasidan boshlanadi,
3 nom bilan va 2 daraja yuqoriga (`utils/launcher_path.py`). Tezkor yechim (patchsiz):
`bot_bat.bat` nusxasini `bot.bat` deb nomlab, ilova turgan papkaga qo'ying.

**Cheklov.** Moslash: bir xil symbol + yo'nalish, signaldan keyin (<= 48 soat) ochilgan,
kirish narxi signal kirishidan <= 1.5 risk masofasida. MT5 deal vaqti — broker server
vaqti; u yangi tick bo'yicha aniqlanadi, aniqlanmasa kengroq oyna ishlatiladi.
MetaTrader5 haqiqiy terminalda sinalmagan (testlar soxta modul bilan).

---

---

# D4.14 — Halol R-asosli backtest va pytest.ini (2026-12-14)

| O'zgarish | Tafsilot |
|---|---|
| Maqsad | "Bot foyda keltirish ehtimoli" hozir o'lchanmagan: soya jurnalida yopilgan signal 0 ta (`profit_probability.py` -> "yetarli emas"). Eski `backtest_100_signals.py` faqat win-rate beradi, R, xarajat va barqarorlikni hisobga olmaydi. Yangi backtest botning O'Z indikatori bilan tarixiy ma'lumotdan R-natija, kutilma va ishonch oralig'ini chiqaradi |
| Yangi | `utils/backtest_r.py` (sof funksiyalar), `scripts/backtest_r.py` (CLI), `tests/test_backtest_r.py` (54), `tests/test_backtest_r_cli.py` (21) |
| Qoidalar | 1) SL va TP bir shamda ham tegilsa SL (soya jurnali `utils.outcome` bilan bir xil, tasodifiy yo'llarda solishtirib tekshirilgan). 2) TP = +RR, SL = -1R, timeout (50 sham) yopilish narxida mark-to-market R oladi, "g'alaba" sanalmaydi. 3) Bir vaqtda BITTA savdo (+ ixtiyoriy `--cooldown`): ketma-ket shamlarda bir xil setup qayta sanalmaydi. 4) Xarajat `--cost-bps` (aylana, standart 10) SL masofasiga bo'linib R ga o'tkaziladi: tor SL da xarajat R da katta. 5) HTF faqat YOPILGAN shamlardan (look-ahead yo'q). 6) Oyna aynan oxirgi 200 sham, kirish signal shamining yopilishida, natija KEYINGI shamlardan |
| Xulosa | Savdolar vaqt bo'yicha ikki yarimga bo'linadi. "USTUNLIK BELGISI BOR" faqat: n >= 30, umumiy sof kutilma > 0, ikkala yarim > 0 va bootstrap 95% oraliqning quyi chegarasi > 0 bo'lsa. Aks holda "YETARLI EMAS" / "USTUNLIK ISBOTLANMAGAN" / "BARQAROR EMAS" |
| Manbalar | `--source yahoo` (jonli bot qatlami, 15m uchun ~60 kun), `ccxt` (Binance ochiq ma'lumoti, kalit kerak emas), `csv` (`--csv-dir/EUR_USD.csv`). Sozlamadan faqat `symbols`, `timeframe`, `smc`, `mtf` o'qiladi; Telegram yo'q, `.env` o'qilmaydi, maxfiy qiymat chiqmaydi (testda tekshirilgan) |
| pytest.ini | `asyncio_default_fixture_loop_scope = function` (pytest-asyncio ogohlantirishini yopadi, kelajakdagi standart o'zgarishidan himoya). `tests/test_pytest_ini.py` (2): fayl va qiymat to'g'riligi. Sandboxda ogohlantirishning o'zi ko'rinmagan edi, sarlavhada `asyncio_default_fixture_loop_scope=function` chiqishi tasdiqlandi; yo'qolganini o'z mashinangizda tekshiring |
| Tekshiruv | Mutatsiya: 14 ta ataylab xato (SL/TP tartibi, timeout narxi, xarajat bo'linmasi, HTF yopilmagan sham, look-ahead oyna, bir vaqtda ko'p savdo, sifat filtri, signal vaqti, yarim/CI/namuna shartlari, saralash, sell darajasi, ochiq savdo) — 14 tasi ham testlar tomonidan ushlandi (3 tasi birinchi urinishda o'tib ketgan edi, uchta test qo'shildi). black/flake8/mypy --strict (yangi fayllarda) toza. Sandbox: pytest 1510 o'tdi + 2 skip (sizning fayllaringiz bilan 1533), unittest 603 OK |
| Cheklov | Bu O'TMISH baho: parametrlar shu davrda tanlangan bo'lsa natija ortiqcha yaxshi chiqadi, shuning uchun boshqa davrda tekshiring. Yahoo 15m ~60 kun = ~4000 sham: 30 ta savdoga yetmasligi mumkin (natija "yetarli emas" bo'ladi, bu halol javob). Sham ichidagi tartib noma'lum (SL birinchi), spred va slippage faqat `--cost-bps` orqali. HTF jonli botdagi kabi yuklanmaydi, bazaviy ma'lumotdan qayta yig'iladi (1h/4h/1D, UTC sutka chegarasi). Bu prognoz, moliyaviy maslahat va foyda kafolati emas |

Ishga tushirish (loyiha papkasidan, PowerShell):

```
.venv_311\Scripts\python.exe scripts\backtest_r.py --source yahoo --min-quality 75 --cost-bps 10 --seed 1
.venv_311\Scripts\python.exe scripts\backtest_r.py --source yahoo --symbols "EUR/USD,GBP/USD" --csv-out $env:TEMP\bt_trades.csv
.venv_311\Scripts\python.exe scripts\backtest_r.py --source ccxt --symbols "BTC/USDT,ETH/USDT" --since 2026-01-01 --max-bars 20000
```

Commit xabari: `feat(backtest): R-asosli backtest (xarajat, HTF yopilgan sham, ikki yarim barqarorlik) va pytest.ini`

---

# D4.13 TUZATISH — USD/CHF va USD/CAD pip qiymati kursga bog'landi (2026-12-14)

| O'zgarish | Tafsilot |
|---|---|
| Belgi | Hajm hisobida USD/CHF va USD/CAD uchun 1 lot 1 pip = `$10` qattiq yozilgan edi. Bu faqat kotirovkasi dollar bo'lgan juftliklarga (EUR/USD) to'g'ri |
| Sabab | USD/CHF va USD/CAD da 1 lot = 100 000 USD, 1 pip = 10 CHF yoki 10 CAD; dollarda bu `10 / kurs`. CHF 0.80 da $12.5, CAD 1.37 da ~$7.30. D4.7 da shu xato faqat USD/JPY uchun tuzatilgan edi |
| Oqibat (eski kod) | USD/CHF: hajm ~25% KATTA, haqiqiy risk rejadagidan oshardi ($20 rejaga $25). USD/CAD: hajm ~27% KICHIK, risk rejadagidan past ishlatilardi. Ikkalasida ham haqiqiy risk rejalashtirilganidan farq qiladi: drawdown va R-hisobotlar (foyda ehtimoli hisobi ham) noto'g'ri asosda chiqadi |
| Tuzatish | `utils/position_sizer.py`: ikki qatorga `pip_value_quote: 10.0` qo'shildi (mavjud `pip_value_per_lot(spec, entry)` shuni kursga bo'ladi). Jadvaldagi `pip_value_per_lot` faqat `entry <= 0` uchun taxminiy qiymat (12.5 / 7.3). Funksiya imzosi va boshqa instrumentlar o'zgarmadi |
| Testlar | `tests/test_position_sizer_usd_quote.py` (12, yangi): pip qiymati kursga ergashadi, hajm rejadagi riskdan oshmaydi (300+300 tasodifiy holat), eski o'zgarmas qiymat CHF da ortiqcha, CAD da kam risk berishi, SELL tomoni, `risk_at_min`. Eski `test_position_sizer_jpy.py` dagi "faqat USD/JPY dinamik" testi yangi shartga moslandi. Mutatsiya: CHF dan `pip_value_quote` olib tashlansa 7 ta, CAD da 10→20 qilinsa 4 ta test qiziydi |
| Cheklov | USD/JPY, USD/CHF, USD/CAD dan boshqa juftliklar (EUR/JPY, AUD/JPY va boshqa o'zaro kurslar) jadvalda YO'Q: `calculate_position` ularni jimgina EUR/USD deb oladi. Ularning pip qiymati uchun alohida valyuta kursi kerak, bu tuzatishga kirmadi (chaqiruvchi kodni ko'rmasdan belgi nomlarini o'zgartirmayman) |

Commit xabari: `fix(position-sizer): USD/CHF va USD/CAD pip qiymati kursga qarab hisoblanadigan qilindi`

---

# D4.12 TUZATISH — test_telegram_multi_account.py: FakeDB `login` kalit so'zini bilmasdi (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Belgi | To'liq `pytest tests` da 2 yiqilish: `test_one_click_tracks_only_active_account_trade`, `test_one_click_single_account_has_no_hint` — `TypeError: FakeDB.add_mt5_trade() got an unexpected keyword argument 'login'` |
| Sabab | Ishlab chiqarish kodi to'g'ri: `utils/telegram.py` 1-Click da `self.db.add_mt5_trade(..., login=res.get("login"))` chaqiradi, haqiqiy `DatabaseManager.add_mt5_trade(..., login=None)` ham shuni qabul qiladi. Test ichidagi soxta `FakeDB.add_mt5_trade(self, *args)` esa `login` ni bilmasdi (ko'p hisob qo'shilganda soxta sinf yangilanmay qolgan) |
| Tuzatish | Faqat test fayli (+5/−1 qator, CRLF saqlandi). `FakeDB.add_mt5_trade(self, *args, login=None)` haqiqiy imzo bilan bir xil, `self.logins` ro'yxatiga yozadi. Ishlab chiqarish kodiga tegilmadi |
| Kuchaytirish | Ikkala 1-Click testiga `assert n.db.logins == [1001]` qo'shildi: bitim aynan FAOL hisob logini bilan yozilishi tekshiriladi. Mutatsiya: `login=None` yoki `login=res.get("server")` qilinsa ikkala test qizaradi (avval bu xatoni hech narsa ushlamasdi) |
| Natija | `tests/test_telegram_multi_account.py` 6/6, `tests/test_multi_account_trades.py` bilan birga yashil. Sandbox: pytest 1421 (mening daraxtim) / 1444 (sizning AI fayllaringiz va to'g'ri `requirements.txt` bilan), unittest 591 OK |

Commit xabari: `test(multi-account): FakeDB.add_mt5_trade login qabul qiladigan va loginni tekshiradigan qilindi`

---

# D4.11 TUZATISH — requirements.txt qatorlarini tekshiruvchi test (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Belgi | `pip install -r requirements.txt` "No matching distribution found for sys_platform==win32" bilan yiqilardi. 43-qatorda yolg'iz `sys_platform ==win32` turardi (41-qatorda `pywin32==312`). Pip uni `sys_platform` nomli paket deb o'qiydi |
| Sabab | Qator `25d7758` commitida paydo bo'lgan, tarixda boshqa joyda yo'q. `scripts/update_requirements.py` uni yoza olmaydi: `--add` ga `sys_platform`, `sys_platform ==win32`, `pywin32 ; sys_platform == "win32"` berilsa ham "O'rnatilmagan (yozilmadi)" deydi va fayldagi tayyor qatorga tegmaydi. Demak qator qo'lda yoki boshqa vosita bilan yozilgan. Niyat `pywin32==312 ; sys_platform == "win32"` (pywin32 faqat Windows'da) bo'lgan |
| Tuzatish | `requirements.txt` sizning faylingiz: 43-qator o'chiriladi, 41-qator `pywin32==312 ; sys_platform == "win32"` bo'ladi (PowerShell buyrug'i yetkazma xabarida). Vositam bu markerni o'zgartirmay saqlaydi (`tests/test_requirements_sync.py` da tekshirilgan) |
| Testlar | `tests/test_requirements_file_valid.py` (2): har qator `packaging.Requirement` bilan parse bo'ladimi va talab nomi PEP 508 marker o'zgaruvchisi (`sys_platform`, `platform_system`, ...) emasmi. `requirements.txt` yo'q bo'lsa skip. BOM va UTF-16 (PowerShell 5.1 `>` yozuvi) o'qiladi. RED: sizning 43-qatoringiz bilan ikkalasi qizil. Mutatsiya: yolg'iz `sys_platform` qatori va `pywin32 ==` ushlandi |

Commit xabarlari:
- `fix(deps): requirements.txt dagi buzuq marker qatori tuzatildi`
- `test(requirements): requirements.txt qatorlari to'g'riligini tekshiruvchi test qo'shildi`

---

# D4.10 TUZATISH — Windows'da testlar "WinError 32" bilan yiqilardi: ShadowJournal ulanishni yopmasdi (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Belgi | To'liq `pytest tests` (Windows, Python 3.11, 1757 test) endi oxirigacha yetdi va 45 yiqilish ko'rsatdi: 43 tasi `PermissionError: [WinError 32]` (fayl band), 2 tasi `FakeDB.add_mt5_trade() got an unexpected keyword argument 'login'`. WinError 32: `test_word_plan_compliance.py` (39), `test_d4_v276_port.py` (2), `test_d3_v275_port.py` (1), `test_d4_1_session_tag.py` (1), ya'ni vaqtinchalik papkada `ShadowJournal` fayli bor testlar |
| Sabab | `ShadowJournal.__init__` ulanishni `with self._connect() as conn:` bilan ishlatardi. sqlite3 da `with` faqat commit qiladi, ulanishni yopmaydi. Python 3.11+ da `Connection` o'zining statement keshi (`functools.lru_cache`) bilan havola halqasi hosil qiladi, shuning uchun yopilmagan ulanish funksiya tugaganda emas, faqat keyingi GC da yopiladi. Linux ochiq faylni baribir o'chiradi, Windows `WinError 32` beradi. Natija GC vaqtiga bog'liq: shuning uchun ba'zi testlar yiqilgan, ba'zilari o'tgan |
| `utils/shadow_journal.py` | Bitta qator: `with closing(self._connect()) as conn, conn:` (commit saqlandi, ulanish yopiladi). Boshqa metodlar avvaldan `closing()` ishlatadi |
| Tekshiruv | Linux'da Windows holati taqlid qilindi: papka o'chirilayotganda ichida ochiq fayl bormi (`/proc/self/fd`). Tuzatishdan oldin 163 holat (`shadow.db`, `s.db`, `j.db`), keyin 0 |
| Testlar | `tests/test_shadow_journal_closes_connections.py` (3). RED: 2 qizil, sxema testi yashil. Mutatsiya: tuzatishni qaytarish ikkala qizilni qaytardi |
| Tegilmadi | `tests/test_telegram_multi_account.py` dagi 2 yiqilish: bu sizning fayl (mening daraxtimda yo'q), uning `FakeDB.add_mt5_trade` i `login=` ni qabul qilmaydi, `utils/telegram.py` esa ko'p hisobli rejimda `login=` bilan chaqiradi. Fayl ko'rilgach alohida tuzatiladi |

Commit xabari: `fix(shadow-journal): __init__ ulanishni yopadigan qilindi (Windows WinError 32)`

---

# D4.9 TUZATISH — conftest.py: grafik uchun Agg qaytarildi, testlar real bazaga tegmasin (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Holat | Ishchi `tests/conftest.py` commitlanmagan holda o'zgargan edi (sizning IDE agentingiz yoki o'zingiz): `os.environ.setdefault("MPLBACKEND", "Agg")` olib tashlangan, `_isolated_test_db` fixture qo'shilgan. HEAD dagi versiyada Agg qatori bor edi ("Grafik testlari Tk oynasiz (Agg) ishlashi uchun") |
| Xavf | Agg bo'lmasa Windows'da matplotlib Tk backendini tanlaydi. Grafik chizadigan testlar Tk obyektlarini yaratadi, keyin ularni boshqa oqimda (`asyncio.to_thread`) chiqindi yig'ish yo'q qilsa, Tcl `Tcl_AsyncDelete` bilan jarayonni xabarsiz tugatishi mumkin. Bu pytest'ning har safar boshqa testda izsiz to'xtashiga mos keladi, lekin hali TASDIQLANMAGAN taxmin: `$env:MPLBACKEND = "Agg"` bilan to'liq yurgizish uni tasdiqlaydi yoki rad etadi |
| `tests/conftest.py` | Sizning `_isolated_test_db` fixture o'zgarishsiz qoldi. Faqat `import os` va `os.environ.setdefault("MPLBACKEND", "Agg")` qaytarildi, oxiriga yangi qator qo'yildi (CRLF saqlandi). Fixture o'zi foydali: `DatabaseManager()` yo'lsiz yaratilsa `DB_PATH` ni o'qiydi, shuning uchun testlar ishlayotgan botning `logs/bot_data.db` ga tegmaydi |
| Testlar | Yangi `tests/test_conftest_isolation.py` (2): Agg o'rnatilganini va yo'lsiz `DatabaseManager()` test vaqtinchalik faylidan foydalanishini tekshiradi. RED: Agg testi `None == 'Agg'` bilan qizil edi. Mutatsiya: `DB_PATH` ni `logs/bot_data.db` ga ko'rsatish ikkinchi testni qizartirdi |

Commit xabari: `fix(tests): conftest.py ga MPLBACKEND=Agg qaytarildi va izolyatsiya testi qo'shildi`

---

# D4.8 TUZATISH — ai_engine.py: kitob konteksti va qisqa RAG so'rovi ishchi faylga qo'shildi (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Sabab | Ishchi `utils/ai_engine.py` eski nusxa bo'lib chiqdi: `book_context` va `rag_query` yo'q edi. `tests/test_ai_book_context.py` dagi 3 ta test shu sababli qizil edi (`KeyError: 'rag_query'`, `TypeError: get_analysis() got an unexpected keyword argument 'rag_query'`, promptda "KITOB QOIDALARI" yo'q) |
| Oqibati (tuzatishdan oldin) | Bot yiqilmagan, lekin kitob qoidalari (sessiya/killzone eslatmasi) AI promptiga kirmagan va RAG qidiruvi butun uzun prompt bilan ishlagan, ya'ni qidiruv sifati past edi. Jim ishlamaydigan funksiya |
| `utils/ai_engine.py` | Faqat 20 satr, 5 ta joy: (1) `get_analysis(..., rag_query: str = None)` parametri; (2) RAG qidiruvi `rag_query or prompt` bilan; (3) `evaluate_trade_signal` da `signal_data['book_context']` dan `book_block` va qisqa `rag_query` (`SYMBOL YO'NALISH SMC order block FVG ...`); (4) `book_block` promptda "VAZIFA:" dan oldin; (5) `get_analysis` chaqiruviga `rag_query=rag_query` |
| Tegilmadi | `_get_gemini_analysis`, `_get_claude_analysis`, `_rotate_key`, provayder tanlash va avto-fallback, `parse_verdict`, personalar. Sizning faylingiz asos qilib olindi, CRLF saqlandi |
| Testlar | Yangi test yozilmadi: `tests/test_ai_book_context.py` (4) kerakli xatti-harakatni avvaldan tekshiradi. RED: sizning faylingiz bilan 3 ta qizil, 1 ta o'tgan. GREEN: shu 4 ta + sizning `test_ai_key_rotation_tdd.py`, `test_ai_switching.py`, `test_ai_verdict.py` = 48/48. Mutatsiya: `rag_query or prompt` ni `prompt` ga qaytarish, `book_block` ni olib tashlash va `rag_query` ni uzatmaslik, uchalasi ham testni qizartirdi |

Commit xabari: `fix(ai-engine): kitob konteksti va rag_query ishchi faylga qo'shildi`

---

# D4.7 TUZATISH — USD/JPY pip qiymati kursga bog'landi (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Sabab | `utils/position_sizer.py` da USD/JPY uchun `pip_value_per_lot = 9.1` qattiq yozilgan edi (taxminan 110 kursiga mos). 1 lot = 100 000 USD, 1 pip = 0.01 JPY = 1000 JPY, dollarda bu `1000 / kurs`: kurs 157 da ~ $6.37, 161 da ~ $6.2 |
| Ta'siri | Yo'nalish: qattiq 9.1 lotni KAMROQ ko'rsatardi (~30% kichik), ya'ni xabardagi "Hajm" rejadagi riskning ~70% ini ishlatardi. Ortiqcha risk bo'lmagan. Bu faqat Telegramdagi "Position Sizing" qatori; MT5'ga yuboriladigan lot MT5 tick qiymatidan hisoblanadi va o'zgarmagan |
| `utils/position_sizer.py` | Yangi `pip_value_per_lot(spec, entry)`: jadvalda `pip_value_quote` bo'lsa (hozir faqat USD/JPY: 1000.0) qiymat `pip_value_quote / kurs`, aks holda eski qat'iy `pip_value_per_lot`. `calculate_position` (`risk_per_lot`, shu bilan `risk_at_min`) shuni ishlatadi. USD/JPY jadvalidagi qat'iy qiymat zaxira sifatida 6.4 ga yangilandi (kurs > 0 bo'lganda ishlatilmaydi) |
| Boshqa instrumentlar | O'zgarmadi: forex 10.0, oltin 1.0, kripto `pip_size` |
| Mavjud test | `tests/test_position_sizer_risk.py` dagi "risk hech qachon oshmaydi" tekshiruvi endi qat'iy jadval qiymati o'rniga `pip_value_per_lot(spec, entry)` dan foydalanadi (bu fayl CRLF, CRLF saqlandi) |
| Testlar | `tests/test_position_sizer_jpy.py` (7). Mutatsiya: 4 ta buzilish (9.1 ga qaytarish, `/` o'rniga `*`, statikka qaytarish, 1000 o'rniga 100) ham testlarni qizartirdi |

Ochiq masala (tegilmadi): USD/CHF va USD/CAD ham USD asosli juftlik, ularda ham pip qiymati qat'iy 10.0 (haqiqatda kotirovka valyutasidan kurs bo'yicha o'tadi). Xuddi shu mexanizm bilan (ikkalasiga `pip_value_quote: 10.0`, ya'ni 10 CHF yoki 10 CAD / kurs) tuzatiladi, lekin so'ralmagani uchun qo'shilmadi. Taxminiy ta'sir: USD/CHF (kurs ~0.80) da pip $12.5, USD/CAD (~1.40) da $7.1, jadvalda esa 10.0.

Commit xabari: `fix(position-sizer): USD/JPY pip qiymati kursga qarab hisoblanadigan qilindi`

---

# D4.6 TUZATISH — dashboard grafigi kesilmasin va kripto hajmi coin hisobida chiqsin (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Sabab 1 (grafik) | Grafik endi chiqardi, lekin faqat yuqori qismi ko'rinardi. `.chart-frame` balandligi `aspect-ratio` + `max-height: 58vh` bilan cheklangan, ichidagi rasm esa `height: 100%` ga qaramay tabiiy nisbatida (width 100%) cho'zilib, `overflow: hidden` uni pastdan kesardi |
| `templates/index.html` | `.chart-frame img` ga `position: absolute; inset: 0` qo'shildi: rasm ramkani to'liq to'ldiradi va `object-fit: contain` bilan sig'adi. Boshqa qoidalar o'zgarmadi |
| Tekshiruv (grafik) | Haqiqiy Chrome'da shablonning o'z CSS'i bilan 3 ekranda o'lchandi. Avval: 1905x914 da ramka 1392x530, rasm 1392x923 (kesilgan); 1366x768 da 958x445 / 958x635 (kesilgan). Keyin: uchala ekranda rasm ramkaga teng (1392x530, 958x445, 344x240) |
| Sabab 2 (hajm) | `utils/position_sizer.py` da SOL/XRP/AVAX uchun `pip_value_per_lot = 1.0` edi, modul qoidasi esa "kripto: 1 birlik = 1 coin". Natijada hajm 1 / pip_size marta kichik chiqardi: AVAX x100, SOL x100, XRP x10000. BTC/ETH (pip_size = 1) to'g'ri edi |
| `utils/position_sizer.py` | Uch qator: XRP `0.0001`, SOL `0.01`, AVAX `0.01` (= `pip_size`). Formula o'zgarmadi |
| Natija (AVAX misoli) | Balans 659.95, risk 2% ($13.2), kirish 5.866, SL 5.6826: oldin "Hajm: 0.7 AVAX", endi `71.9 AVAX`. Signaldagi "MT5 Real Lot: 7.19" avvaldan to'g'ri edi (7.19 lot x 10 = 71.9 AVAX), ya'ni xato faqat "Hajm" qatorida ko'rinardi, MT5'ga yuboriladigan lotga ta'sir qilmagan. XRP oldin soxta "minimal lotga sig'maydi, xavf ~ $500" ham ko'rsatardi |
| Testlar | `tests/test_dashboard_chart_frame.py` (2), `tests/test_position_sizer_crypto_units.py` (6). Ikkalasi ham tuzatishdan oldin qizil edi |

Spread bloki ("Spread juda katta: $0.087 = 38.09% ... limit: 10%") xato emas: himoya to'g'ri ishladi. Limit `mt5_max_spread_sl_pct` (standart 10%) orqali o'zgaradi. Bu o'zgartirishda kodga tegilmadi.

Commit xabarlari:
- `fix(dashboard): grafik rasmi ramkaga to'liq sig'adigan qilindi`
- `fix(position-sizer): SOL/XRP/AVAX hajmi coin hisobida to'g'ri chiqadigan qilindi`

---

# D4.5 XAVFSIZLIK — Telegram matnidagi misol raqam soxtaga almashtirildi (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| Sabab | Repo GitHub'da ochiq (public). `utils/telegram.py` dagi "MT5 login" so'rovi matnida misol sifatida haqiqiy hisobga o'xshash 9 xonali raqam turardi |
| `utils/telegram.py` | Bitta qator: "Login faqat raqamlardan iborat..." misoli `12345678` ga almashtirildi. Boshqa misollar (`123456789`, `+998901234567`) allaqachon soxta edi. CRLF saqlandi |
| Test | `tests/test_telegram_examples_fake.py`: `<code>` ichidagi 7+ xonali raqam soxtalar ro'yxatida bo'lishi shart. Xabarda raqamning o'zi emas, faqat qator raqami chiqadi |
| Eslatma | Agar eski raqam GitHub tarixiga (oldingi commitga) allaqachon tushgan bo'lsa, bu o'zgartirish uni tarixdan o'chirmaydi. U parol emas, faqat hisob raqami, lekin repo public ekanini hisobga oling |

Commit xabari: `fix(telegram): misol matnida haqiqiy MT5 login o'rniga soxta raqam`

---

# D4.4 TOZALASH — eski ccxt/marshmallow tuzatmasi va `--exclude` (2026-12-13)

| O'zgarish | Tafsilot |
|---|---|
| `bot.py` | Boshidagi "CCXT Marshmallow xatosini to'g'irlash" bloki (`sys.modules['ccxt.marshmallow'] = marshmallow`) olib tashlandi, shu bilan `sys` importi ham. Bot `ccxt` ni import qilmaydi (u faqat `backtest_100_signals.py` da), shuning uchun blok hech narsaga yaramasdi. Bot xatti-harakati o'zgarmaydi |
| `update_requirements.py --exclude PAKET [PAKET ...]` | Ko'rsatilgan paketga tegilmaydi: ro'yxatga qo'shilmaydi, mavjud qatori o'zgarmaydi. Nom registr va `-`/`_` ga befarq; `--add` dan ustun |
| Testlar | `tests/test_bot_imports_clean.py` (2), `tests/test_requirements_sync.py` (+6, jami 47) |

Sizning `requirements.txt` ingizda `marshmallow==...` qatori qolgan bo'lsa, qo'lda o'chirishingiz mumkin (skript qator o'chirmaydi). Endi `bot.py` uni import qilmagani uchun skript uni qayta qo'shmaydi.
`ccxt` faqat backtest uchun kerak: ro'yxatda qoldirish yoki `--exclude ccxt` bilan tegmaslik mumkin.

Commit xabarlari:
- `refactor(bot): ishlatilmaydigan ccxt/marshmallow tuzatmasi olib tashlandi`
- `feat(deps): update_requirements ga --exclude qo'shildi`

---

# D4.3 QO'SHIMCHA — requirements.txt ni o'rnatilgan kutubxonalar bilan to'ldirish (2026-12-13)

| Belgi | Tafsilot |
|---|---|
| Nima uchun | `pip install mplfinance` kabi buyruqdan keyin `requirements.txt` ni qo'lda yangilash esdan chiqadi; ro'yxat o'rnatilgan holatdan orqada qoladi |
| Yangi fayllar | `utils/requirements_sync.py` (mantiq), `scripts/update_requirements.py` (CLI), `tests/test_requirements_sync.py` (47 test) |
| Ishlashi | Loyiha `.py` fayllaridagi importlarni topadi, har biriga mos paketning O'RNATILGAN versiyasini oladi va `paket==versiya` yozadi. Standart rejim faqat reja ko'rsatadi, `--write` yozadi (eski nusxa `requirements.txt.bak`) |
| Xavfsizlik | Faqat `.py` o'qiladi (`.env`, bazalar, kalitlar o'qilmaydi). Qator o'chirilmaydi; CRLF/LF saqlanadi; ikkinchi yurgizish hech narsani o'zgartirmaydi |
| O'tkaziladi | `tests/`, virtual muhitlar (`.venv*`, `pyvenv.cfg` bor papka), keshlar, `logs/`, `data/`, `vector_db/`, `bilim_bazasi/` |
| Cheklov | `importlib.import_module("...")` kabi satr orqali importlar ko'rinmaydi: `--add PAKET` bering. O'rnatilmagan paket (masalan, Windows bo'lmagan joyda `MetaTrader5`) yozilmaydi, faqat ro'yxatda ko'rsatiladi |
| Talab | Python 3.10+ (sizda `.venv_311`) |

Ishlatish (botni ishga tushiradigan muhitdan):

```
.venv_311\Scripts\python.exe -m pip install mplfinance
.venv_311\Scripts\python.exe scripts\update_requirements.py            # reja
.venv_311\Scripts\python.exe scripts\update_requirements.py --write    # yozish
```

Commit xabari: `feat(deps): requirements.txt ni o'rnatilgan versiyalar bilan to'ldiruvchi skript`

---

# D4.2 TUZATISH — AI tekshiruvi o'chiq bo'lsa ham monitoring grafigi (2026-12-13)

| Belgi | Tafsilot |
|---|---|
| Xato | `ai_review_enabled = False` bo'lsa monitoring oynasida signal bor (BUY, sifat 70), lekin grafik o'rnida "Bu instrument uchun hali signal grafigi yo'q" turardi |
| Sabab | `bot._review_signal` ning `NO_AI` tarmog'i `_publish_analysis` ga `chart_bytes=None` berardi: grafik faqat AI uchun chizilardi |
| Tuzatish | `NO_AI` tarmog'ida ham `_dashboard_chart` (yangi) grafik chizadi va oynaga yozadi. Chizish xatosi (kutubxona yo'q, matplotlib xatosi) signalni to'xtatmaydi, faqat grafiksiz qoladi |
| Test | `tests/test_word_plan_compliance.py`: eski "AI o'chiq: grafiksiz" testi almashtirildi (3 ta: grafik bor / chizish xatosi signalni to'xtatmaydi / bo'sh bayt) |
| Eslatma | Grafik uchun `mplfinance` o'rnatilgan bo'lishi kerak: `pip install mplfinance`. U bo'lmasa kartada grafik chiqmaydi (signal ishlayveradi) |

Commit xabari: `fix(dashboard): AI o'chiq bo'lsa ham signal grafigi chiziladi`

---

# D4.1 TUZATISH — «Asos» qatorida sessiya belgisi kesilishi (2026-12-13)

| Belgi | Tafsilot |
|---|---|
| Xato | Signal xabarida `London killzone (11:41 UZT)` o'rniga `London killzone (11` chiqardi (`Osiyo sessiyasi (07:00 UZT)` ham `... (07`) |
| Sabab | `bot.py` `_tag_reason`: `note.split(':')[0]` izohni birinchi `:` da kesardi, u esa soat ichida (`11:41`) |
| Ikkinchi joy | Xuddi shu xato `bot._book_context` da ham edi: AI baholash so'roviga `sessiya = London killzone (11` ketardi |
| Tuzatish | Ikkala joyda `note.split(': ', 1)[0]` (ikki nuqta + probel). `core/manager.py` ga tegilmadi (u kesmaydi) |
| Test | `tests/test_d4_1_session_tag.py` (9 ta; avval 3 tasi aynan shu matn bilan qizil edi) |

Qo'lda tuzatish (zipsiz): `bot.py` da ikki qatorni almashtiring va botni qayta ishga tushiring:
`tag = note.split(':')[0].strip()` -> `tag = note.split(': ', 1)[0].strip()` (`_tag_reason` ichida),
`label = session_note.split(':')[0].strip() if session_note else ''` -> `label = session_note.split(': ', 1)[0].strip() if session_note else ''` (`_book_context` ichida).

Commit xabari: `fix(bot): sessiya nomi soat ichidagi ':' da kesilmasin (_tag_reason, _book_context)`

---

# D4 TO'LQINI — v27.6 dagi, mening daraxtimda yo'q bo'lgan hamma funksiyalar (2026-12-13)

Bu zip KUMULYATIV: `titan_full_v27.2_kitob_D` ustiga to'g'ridan-to'g'ri qo'yiladi (D2 va D3 ham ichida, alohida qo'yish shart emas).
`titan_full_v27.6_mukammal.zip` dagi mening daraxtimda YO'Q bo'lgan hamma funksiya ko'chirildi (tafsilot: `SOLISHTIRISH_V27_6.md`).
Test: `pytest tests/` va `python -m unittest discover -s tests -t .`. Yangi test fayllari: `tests/test_d4_v276_port.py` (97 ta),
`tests/test_smc_books_compliance.py` (v27.6 dagisi o'zgarishsiz, 5 ta); `tests/test_word_plan_compliance.py` oxiriga v27.6 ning
`TestWordPlanCompliance` (5 ta) qo'shildi. v27.6 ning o'z test fayllari ham mening daraxtimda to'liq o'tadi (10/10).

## Xatti-harakat va shartnoma o'zgarishlari (ishga tushirishdan OLDIN o'qing)

| O'zgarish | Ta'siri | Qaytarish |
|---|---|---|
| `risk_guard.weekly_loss_check` / `total_drawdown_check` imzosi v27.6 niki bo'ldi: `weekly_loss_check(week_pnl_usd, week_base, limit_pct, new_risk_usd=0.0) -> (ok, qolgan_usd, matn)`, `total_drawdown_check(peak, current, limit) -> (ok, dd_pct, matn)` | Mening D2 mantiqim (yopiq+suzuvchi P&L, yangi pik) nomi o'zgardi: `weekly_loss_status` va `total_drawdown_status`. `MT5Client` endi shularni chaqiradi: savdo xatti-harakati O'ZGARMADI | Agar o'zingizning faylingiz eski nom bilan chaqirsa, nomini `*_status` ga almashtiring (ichki chaqiruvchilar faqat `mt5_client.py` va testlar edi) |
| Kill-switch ogohlantirishi endi to'g'ridan-to'g'ri Telegramga ketadi (`MT5Client.set_kill_switch_notifier`) | Avval faqat navbatga tushib, bot sikli uni olguncha kutardi. Yuborib bo'lmasa (`False`, xato yoki bildirgich yo'q) navbat (`drain_alerts`) zaxira bo'lib qoladi: ogohlantirish YO'QOLMAYDI | Hech narsa kerak emas |
| Telegram MT5 menyusi: 2 ta yangi tugma (`📆 Haftalik Limit`, `🛡 Umumiy DD`), qatorlar tartibi o'zgardi | Admin bosib 6/10/15/0 va 10/12/20/0 ni tanlaydi; qiymat `utils/risk_settings.set_value` orqali tekshiriladi (terminaldagi bilan bir xil) | Tugmalarni ishlatmaslik yetarli; sozlama `weekly_dd 0` / `total_dd 0` bilan o'chadi |
| Risk Status: kunlik / haftalik / umumiy qatorlari va kill-switch faol bo'lsa `🚨 DIQQAT` | Faqat ko'rinish | — |
| Yangi manzil `/api/chart/<simvol>?t=...` (faqat login bilan) | `chart_url` endi shu ko'rinishda ham, eski `/static/charts/...png?v=` ko'rinishida ham qabul qilinadi (brauzer va server regexi bir xil) | — |
| Dashboarddagi «Analiz so'rash» natijasi (matn + grafik) kuzatuvdagi simvol kartasiga ham yoziladi | Faqat turlar `technical/scalping/fundamental`, faqat kuzatuvdagi simvol, xato ("❌") yozilmaydi. Chat va mentor javoblari kartaning AI sababini bosmaydi | — |
| `mplfinance` ixtiyoriy | O'rnatilmagan bo'lsa grafik bo'sh bayt bo'lib qaytadi, signal tahlili davom etadi | — |

## v27.6 dan nima ko'chirildi (9 qator ro'yxatingiz bo'yicha)

| # | v27.6 elementi | Mening daraxtimda (D4 dan keyin) |
|---|---|---|
| 1 | `telegram.py`: `check_duplicates=True`, `mt5_max_pos:`, `mt5_wk_dd:`, `mt5_tot_dd:`, Risk Status | `check_duplicates` D2 dan bor; QO'SHILDI: uchala callback, ikki tugma, `pct_limit_keyboard`, `_sync_kill_switch_alert`, Risk Status yangilanishi |
| 2 | `risk_guard.py`: `weekly_loss_check()`, `total_drawdown_check()` | QO'SHILDI v27.6 imzosida (nol/NaN/matn: xavfsiz tomonga). Mening eski mantiqim `*_status` nomida saqlandi |
| 3 | `risk_settings.py`: `max_pos`, `weekly_dd`, `total_dd` | `weekly_dd`, `total_dd` D2 dan bor; QO'SHILDI: `max_pos` (= `max_pos_per_symbol`) |
| 4 | `mt5_client.py`: `check_weekly_drawdown()`, `check_total_drawdown()`, `_notify_kill_switch()` | Tekshiruvlar D2 dan bor (`open_trade` ichida); QO'SHILDI: `set_kill_switch_notifier`, `_emit_alert`, `_notify_kill_switch` (bir davr uchun bir marta, bazada `mt5_ks_alert_<tur>`) |
| 5 | `shadow_journal.py`: `record_signal()`, `compute_r_multiple()`, `summarize_journal()`, `export_weekly_csv()` | QO'SHILDI yangi `utils/shadow_jsonl.py` da (JSONL; `utils.shadow_journal` dan ham import qilinadi). Ishlab chiqarish jurnali SQLite bo'lib qoladi |
| 6 | `scripts/weekly_report.py` | QO'SHILDI `--journal` (JSONL, R-birlikda ALL/APPROVE/REJECT) va `--csv` (`--out` sinonimi). `--db`/`--days` rejimi o'zgarmadi |
| 7 | `bot.py`: `_update_symbol_dashboard()`, `_review_signal`, `_handle_ai` (`req.get('chat_id')`) | QO'SHILDI: `_sanitize_sym`, `_update_symbol_dashboard`, `_write_analysis_state` (umumiy yozuvchi; `_publish_analysis` ham shuni ishlatadi), `_store_ai_result`; `_handle_ai` `chat_id` siz va standart `XAU/USD`/`technical` bilan ishlaydi. `_review_signal` allaqachon bor (yangilik -> takror to'xtatish -> AI tartibi bir xil), nusxalanmadi |
| 8 | `utils/dashboard.py`, `index.html`: `/api/symbols_data`, `/api/chart/<sym_key>` | QO'SHILDI: `get_chart` (login, kalit tekshiruvi, `Cache-Control: private`), `ai_verdict` (oq ro'yxat), brauzer regexi |
| 9 | `tests/test_word_plan_compliance.py`: `TestWordPlanCompliance` | QO'SHILDI 1:1 (5 ta test) + `test_smc_books_compliance.py` |

## Ataylab KO'CHIRILMAGAN yoki o'zgartirilgan (sababi bilan)

| v27.6 elementi | Qaror |
|---|---|
| `bot.py` `from utils.smc_sessions import current_session` | v27.6 da shu funksiya modulda YO'Q: `import bot` ImportError beradi. D3 da modulga qo'shilgan; mening daraxtimda `import bot` ishlaydi |
| `request_ai` kirishi tekshiruvsiz (`rai`) | Mening `dashboard` yo'lim tekshiradi (tur regexi, simvol ro'yxati): ko'chirilmadi |
| Haftalik/umumiy tekshiruvda NaN jimgina o'tib ketishi | Ko'chirilmadi: mening `weekly_loss_check`/`total_drawdown_check` NaN/matnda RAD etadi |
| Kill-switch xabari event loop tashqarisida chaqirilsa yo'qolishi | `_sync_kill_switch_alert` loop yo'q bo'lsa `False` qaytaradi: xabar navbatda qoladi |
| JSONL jurnal hech qachon natijaga yechilmasdi | Ko'chirildi, lekin ishlab chiqarishga ULANMAGAN: bot SQLite soya jurnalini yuritadi va natijani o'zi yechadi |
| `generate_signal(loss_streak=...)` | Hamon e'tiborga olinmaydi: psixologiya darvozasi `bot._psychology_gate` da (doimiy qulf xavfi). v27.6 ning psixologiya testi baribir o'tadi |
| `bilim_bazasi/*` (5 fayl) | Ko'chirilmadi: oldingi KB zipidagi bilan ayniy |
| `YO_RIQNOMA.md` | Ko'chirilmadi: `YORIQNOMA.md` (11-bo'lim) bor |
| v27.6 `index.html` ning `shadow_summary` / `kill_switch` kalitlari | Mening `index.html` `risk` / `shadow_stats` kalitlari bilan ishlaydi (to'liqroq): analog |

Eslatma: D3 jadvalidagi (pastda) `_update_symbol_dashboard`, `_sanitize_sym`, `get_chart`, `_notify_kill_switch`, `set_kill_switch_notifier`
va JSONL jurnal qatorlari "IKKILANMADI" edi. Siz hammasi bo'lishini so'radingiz: D4 da ularning hammasi qo'shildi.

## Yangi va o'zgargan fayllar (D4)

| Fayl | Nima |
|---|---|
| `utils/shadow_jsonl.py` (yangi) | `record_signal`, `compute_r_multiple`, `load_entries`, `update_entry_outcome`, `summarize_group`, `summarize_journal`, `export_weekly_csv`, `_normalize_verdict`, `_rewrite_entries`, `_csv_safe`; atomik qayta yozuv, CSV formula-neytral |
| `utils/shadow_journal.py` | v27.6 JSONL funksiyalarini qayta eksport qiladi (`ShadowJournal` klassiga tegilmadi) |
| `utils/risk_guard.py` | `weekly_loss_check`, `total_drawdown_check` (v27.6 imzosi); `weekly_loss_status`, `total_drawdown_status` (eski mantiq) |
| `utils/risk_settings.py` | `ALIASES = {"max_pos": "max_pos_per_symbol"}` |
| `utils/mt5_client.py` (CRLF) | `set_kill_switch_notifier`, `_emit_alert`, `_notify_kill_switch`; `_alert_once` shu orqali |
| `utils/telegram.py` (CRLF) | tugmalar, callbacklar, Risk Status, `_sync_kill_switch_alert`, `pct_limit_keyboard`, `_risk_limit_confirmation` |
| `utils/dashboard.py`, `utils/chart_store.py`, `templates/index.html` | `/api/chart/<sym_key>`, `ai_verdict`, ikki manzilli `is_chart_url` / `CHART_URL_RE` |
| `bot.py` | `_sanitize_sym`, `_update_symbol_dashboard`, `_write_analysis_state`, `_store_ai_result`, `_handle_ai` |
| `core/indicator.py` | `mplfinance` ixtiyoriy |
| `scripts/weekly_report.py`, `scripts/risk_guard_settings.py` | `--journal`, `--csv`; `max_pos` namunasi |
| `tests/test_d4_v276_port.py`, `tests/test_smc_books_compliance.py` (yangi), `tests/test_word_plan_compliance.py` | yangi testlar; D2 sinflari `WeeklyLossStatusTests`/`TotalDrawdownStatusTests` ga o'tkazildi (`*_status` ni sinaydi) |

## Tavsiya etilgan commit xabarlari (Conventional Commits; men commit qilmadim)

```
feat(risk): v27.6 weekly_loss_check/total_drawdown_check shartnomasi, eski mantiq *_status nomida
feat(risk): max_pos taxallusi
feat(shadow): utils/shadow_jsonl.py (JSONL jurnal, R-statistika, CSV)
feat(mt5): kill-switch bildirgichi (set_kill_switch_notifier) va navbat zaxirasi
feat(telegram): Haftalik Limit / Umumiy DD tugmalari, Risk Status kill-switch holati
feat(dashboard): /api/chart/<sym_key>, ai_verdict, «Analiz so'rash» natijasi kartaga
feat(bot): _update_symbol_dashboard, _sanitize_sym, _handle_ai chat_id siz
feat(report): weekly_report --journal/--csv
fix(indicator): mplfinance bo'lmasa grafik bo'sh bayt
test(d4): v27.6 compliance va port testlari
docs(d4): PATCH_NOTES, ARCHITECTURE, YORIQNOMA 11-bo'lim, SOLISHTIRISH_V27_6
```

---

# D3 TO'LQINI — v27.5 dan ko'chirilgan funksiyalar, foyda ehtimoli (2026-12-13)

Bu zip KUMULYATIV: `titan_full_v27.2_kitob_D` ustiga to'g'ridan-to'g'ri qo'yiladi (D2 ni alohida qo'yish shart emas; D2 allaqachon
qo'yilgan bo'lsa ham xavfsiz: fayllar ustidan yoziladi). Jami 31 fayl. `titan_full_v27.5_mukammal_gemini.zip` dagi mening daraxtimda
YO'Q bo'lgan hamma funksiya ko'chirildi; bor analoglari ikkilanmadi (pastdagi jadval). Test: `python -m unittest discover -s tests`
(408 ta OK) va `pytest tests/` (1227 ta o'tdi). Yangi test fayli: `tests/test_d3_v275_port.py` (164 ta test).

## Xatti-harakat o'zgarishlari (ishga tushirishdan OLDIN o'qing)

| O'zgarish | Ta'siri | Qaytarish |
|---|---|---|
| `risk.psychology.mode` sukut `warn` | Signal O'TADI, lekin ketma-ket 2 zarar / kuniga 6 signal / FOMO (>1.5 ATR) bo'lsa "Asos" qatoriga `⚠ ...` belgisi qo'shiladi va logga yoziladi | `risk.psychology.mode: off`; to'xtatish uchun `block` |
| MT5 haftalik byudjet OLDIDAN tekshiruvi (yangi) | Shu hafta zarari + yangi savdo SL dagi zarari haftalik limitdan (sukut 6%) oshsa, savdo OCHILMAYDI (avval limitga yetgandan KEYIN to'xtardi) | `python scripts/risk_guard_settings.py weekly_dd 0` yoki `precheck 0` (kunlik oldindan tekshiruv ham o'chadi) |
| `smc.tp_mode`, `smc.asian_sweep`, `smc.session_bonus` | Sukut O'CHIQ: signal narxlari va soni o'zgarmaydi | Yoqish: YORIQNOMA 10-bo'lim |
| `utils/smc_sessions.py` oynalari UTC (London 07-10, NY 12-15) | Faqat `session_bonus` uchun. Sizning `session.*` filtringiz (London 10-14 UZT = 05-09 UTC) o'zgarmadi: ikki oyna bir-biriga mos EMAS | `session_bonus: false` (sukut) |

## v27.5 dan nima ko'chirildi va nima uchun aynan shunday

| v27.5 elementi | Mening daraxtimda | Qaror |
|---|---|---|
| `utils/psychology_guard.py` (`check_trading_psychology`) | yo'q edi | KO'CHIRILDI, lekin tuzatilgan: v27.5 da zarar seriyasi faqat g'alaba bilan nollanardi (bot ertasiga ham qulflangan qolardi) va FOMO/overtrading parametrlari ishlatilmasdi. Endi seriya 12 soatda o'zi nollanadi, FOMO ATR da o'lchanadi, rejim `off/warn/block` |
| `utils/smc_fibo_patterns.py` (Engulfing, Order Block, Fibo 1.272/1.618 zonasi) | yo'q edi | KO'CHIRILDI (algoritm bir xil), NaN/bo'sh kirishda xato bermaydi. Jonli signalda Fibo TP: `smc.tp_mode: fibo` |
| `utils/smc_sessions.py` (`get_session_info`, `detect_asian_sweep`) | yo'q edi | KO'CHIRILDI. v27.5 `bot.py` `current_session` ni import qilardi, lekin u modulda YO'Q edi (`import bot` -> ImportError): qo'shildi. Osiyo sweep "oxirgi 20 sham" emas, haqiqiy 00-05 UTC oynasi bilan (`detect_asian_range_sweep`); eski funksiya moslik uchun saqlandi |
| Haftalik byudjet oldindan tekshiruvi (v27.5 da `weekly_loss_check(..., new_risk)`; D4 dan keyin bu nom v27.6 imzosida, qarang yuqorida) | haftalik tekshiruv faqat limitga yetgandan keyin | KO'CHIRILDI: `risk_guard.week_budget_check` + `MT5Client.open_trade` |
| Fibo TP (1.272/1.618) indikatorda | yo'q edi | KO'CHIRILDI: `GeminiIndicator._targets`; chegara qo'riqchilari: TP1 >= 1R, TP2 <= `fibo_tp_max_rr`·R, trendga qarshi savdoda hamisha qisqa RR maqsadlari |
| `bilim_bazasi/*.txt` (4 ta + KATALOG.md) | `titan_bilim_bazasi.zip` da | KO'CHIRILMADI: md5 bo'yicha ayniy (oldingi "faqat v27.5 da" degan gapim xato edi) |
| `_update_symbol_dashboard`, `_sanitize_sym`, `get_chart` | `bot._publish_analysis`, `chart_store.sanitize_symbol`, himoyalangan `/static/charts/` | IKKILANMADI: analog bor; v27.5 variantida grafik loginsiz ochiq edi |
| `_notify_kill_switch` / `set_kill_switch_notifier` | `MT5Client._alert_once`, `drain_alerts` + `kill_reset` | IKKILANMADI: analog bor; v27.5 da `bot_state["kill_switch"]` hech qachon yozilmasdi |
| JSONL soya jurnal | `utils/shadow_journal.py` (SQLite) | IKKILANMADI: v27.5 natijani hech qachon hal qilmasdi (`update_entry_outcome` faqat testda) |
| `calculate_quality`, `detect_*` takroriylari | `GeminiIndicator._quality`, `core/patterns.py`, `core/smc_tools.py` | IKKILANMADI: analog bor |
| v27.5 nuqsonlari (loginsiz statik, `request_ai` tekshiruvsiz, `import bot` xatosi) | — | KO'CHIRILMADI |

## Yangi va o'zgargan fayllar (D3)

| Fayl | Nima |
|---|---|
| `utils/psychology_guard.py` (yangi) | `check_trading_psychology`, `chasing_atr`, `loss_streak_from_rows`, `daily_trade_count`, `psychology_settings`, `psychology_verdict` |
| `utils/smc_fibo_patterns.py` (yangi) | `detect_engulfing`, `detect_order_blocks`, `calc_fibo_engulfing_levels` |
| `utils/smc_sessions.py` (yangi) | `get_session_info`, `current_session`, `detect_asian_sweep`, `detect_asian_range_sweep` |
| `utils/profit_probability.py` (yangi) | `breakeven_win_rate`, `expectancy_r`, `wilson_interval`, `prob_profit`, `bootstrap_summary`, `simulate_equity`, `assess`, `scenario_table`, matn formatlari |
| `scripts/profit_probability.py` (yangi) | CLI: soya jurnalidan yoki formuladan foyda ehtimoli |
| `core/indicator.py` | `_targets` (Fibo/RR maqsadlar), `_asian_flags`, `_session_bonus`; `generate_signal` shularni chaqiradi (sukut o'zgarmaydi: TP ifodalari bit-bit bir xil) |
| `utils/risk_guard.py` | `week_budget_check` |
| `utils/mt5_client.py` (CRLF saqlandi) | `open_trade`: kunlik byudjetdan keyin haftalik byudjet tekshiruvi |
| `utils/shadow_journal.py` | `ShadowJournal.closed_r_values(verdict, since)` |
| `bot.py` | `_psychology_gate`, `_notify_psychology`, `_chase_distance`; `_review_signal` va webhook yo'li shuni chaqiradi; yangi holat `'psychology'` |
| `tests/test_d3_v275_port.py` (yangi) | 164 ta test (v27.5 ning 5 ta kitob-testi 1:1 + qaror testi) |
| `config/settings_wave_d3_snippet.yaml` (yangi) | Yangi kalitlar namunasi |
| `D3_FUNKSIYALAR.md` (yangi) | Zipdagi hamma fayl va funksiyalar (AST dan), D3 qo'shganlari qalin |
| `TALABLAR_HISOBOT.md`, `YORIQNOMA.md`, `ARCHITECTURE.md`, `O_RNATISH.md` | Yangilandi |

Qolgan 13 fayl D2 to'lqinidan (kumulyativ zip uchun qayta kiritilgan, o'zgarmagan): ro'yxat `D3_FUNKSIYALAR.md` da.

Tavsiya etilgan commit xabarlari: `feat(psychology): ketma-ket zarar, overtrading va FOMO himoyasi (vaqt bo'yicha nollanadi)`,
`feat(smc): Engulfing, Order Block va Fibo 1.272/1.618 yordamchilari (v27.5 dan)`, `feat(smc): sessiya moduli, current_session
tuzatildi, haqiqiy Osiyo sweep`, `feat(indicator): smc.tp_mode fibo, asian_sweep, session_bonus (sukut o'chiq)`, `feat(risk):
haftalik zarar byudjetini savdo oldidan tekshirish`, `feat(analytics): foyda ehtimoli (binomial, bootstrap, Monte-Karlo)`,
`feat(shadow): closed_r_values`, `test: test_d3_v275_port`, `docs: D3 hujjatlari`.

---

# D2 TO'LQINI — pozitsiya limiti, kill-switch, soya rejim, monitoring oynasi (2026-12-13)

Bu to'plam `titan_full_v27.2` (D to'lqini) ustiga qo'yiladi: faqat o'zgargan/yangi fayllar. Test: `python -m unittest
discover -s tests` va `pytest tests/` (hammasi o'tdi; yangi fayl: `tests/test_word_plan_compliance.py`).

## Xatti-harakat o'zgarishlari (ishga tushirishdan OLDIN o'qing)

| O'zgarish | Ta'siri | Qaytarish |
|---|---|---|
| Instrument limiti `mt5_max_pos_per_symbol` (sukut 1): Telegram 1-click `check_duplicates=True` bilan ochadi | Bir simvol/yo'nalishda limitdan ortiq savdo ochilmaydi (1-click ham) | Telegram: «📊 Instrument limiti» -> Cheklovsiz (0) |
| Haftalik zarar `mt5_weekly_dd_pct` (sukut 6.0) | Dushanba 00:00 UTC dan beri yopilgan zarar limitga yetsa yangi savdo yo'q | `python scripts/risk_guard_settings.py weekly_dd 0` |
| Umumiy drawdown kill-switch `mt5_total_dd_pct` (sukut 12.0): LATCH | Peak equity dan pasayish limitga yetsa savdo qulflanadi va o'zi OCHILMAYDI | `python scripts/risk_guard_settings.py kill_reset` |
| Dashboard `templates/index.html` yangi (siz eskisini almashtiradi) | Yangi qorong'u monitoring oynasi | Eski faylni zaxiradan qaytaring |
| Flask `/static` ochiq yo'li o'chirildi, o'rniga login talab qiladigan yo'l | Grafiklar faqat kirgan foydalanuvchiga | — |
| `/api/request_ai` kirishni tekshiradi (tur `^[a-z_]{1,24}$`, simvol ro'yxatda) | Noto'g'ri so'rov 400 | — |
| `mt5_trades` jadvali endi (login, ticket) kaliti bilan, `login` ustuni qo'shildi. Birinchi ishga tushishda AVTOMATIK migratsiya | Eski qatorlar o'sha paytdagi faol hisobga (`mt5_login`) yoziladi, ma'lumot yo'qolmaydi | Migratsiya bitta tranzaksiyada: xato bo'lsa eski jadval o'zgarmaydi. Qo'lda ortga qaytarish shart emas |
| Auto-BU/Partial monitori faqat ULANGAN hisobning bitimlariga tegadi | Hisob almashganda boshqa hisobning kuzatuvdagi bitimlari endi o'chib ketmaydi (avval "yopilgan" deb o'chardi) | — (xato edi) |

## Yangi va o'zgargan fayllar

| Fayl | Nima |
|---|---|
| `utils/risk_settings.py` | `max_pos_per_symbol`, `weekly_dd`, `total_dd`, `reset_kill_switch`, CLI `kill_reset` |
| `utils/risk_guard.py` | `week_start_utc`, `weekly_loss_status`, `total_drawdown_status` (sof funksiyalar; D2 da `*_check` deb nomlangan, D4 da qayta nomlandi) |
| `utils/mt5_client.py` (CRLF) | `check_weekly_drawdown`, `check_total_drawdown`, `risk_snapshot`, admin ogohlantirish navbati (`drain_alerts`), `on_fill`; `open_trade`: kunlik -> haftalik -> umumiy; `connected_login()`; monitor faqat ulangan hisob bitimlari bilan |
| `utils/telegram.py` (CRLF) | Instrument limiti tugmasi, `check_duplicates=True`, kill-switch ogohlantirishlarini adminga yuborish; 1-click bitimga hisob raqami yoziladi |
| `utils/database.py` (CRLF) | `delete_settings_by_prefix` (kill_reset uchun); `mt5_trades` (login, ticket) kaliti + migratsiya; `add_mt5_trade/get_active_mt5_trades/mark_mt5_tp1_done/delete_mt5_trade` ixtiyoriy `login` bilan (eski chaqiruvlar avvalgidek ishlaydi) |
| `utils/outcome.py` | `resolve_exit` (WIN/LOSS chiqish narxi) |
| `utils/shadow_journal.py` (yangi) | Soya jurnal (APPROVE/REJECT/NO_AI), R-birlik statistikasi, kutilma, PF, max DD, slippage, CSV |
| `scripts/weekly_report.py` (yangi) | Haftalik hisobot -> `data/weekly_report.csv` |
| `utils/chart_store.py` (yangi) | Grafikni `static/charts/<simvol>.png` ga xavfsiz saqlash, SMC xulosasi |
| `utils/dashboard.py` | Xavfsiz statik yo'l, `/api/symbols_data` kengaytmasi, kiritish tekshiruvi |
| `templates/index.html` (yangi) | Monitoring oynasi (XSS-xavfsiz, `textContent`) |
| `bot.py` | Soya yozuvi, fill-hook, tahlil e'lon qilish, dashboard holat sikli, `_handle_ai` KeyError tuzatildi |
| `scripts/risk_guard_settings.py` | Faqat docstring |
| `tests/test_word_plan_compliance.py` (yangi) | 5 vazifaning hammasi uchun unittest |
| `tests/test_multi_account_trades.py` (yangi) | Ikki hisobli avto-savdo: hisob bo'yicha lot, takroriy tekshiruv, bitimlarda hisob raqami, migratsiya, monitor (32 ta unittest) |
| `tests/test_risk_settings.py`, `tests/test_mt5_spread_check.py` | Minimal moslashtirish (yangi kalitlar / yangi tekshiruvlar stub) |

### Ikki hisobli avto-savdo: nima allaqachon bor, nima qo'shildi

| Band | Holat |
|---|---|
| Avto-savdo `open_trade_all_accounts(..., check_duplicates=True)` ni chaqiradi, natija hisob bo'yicha yig'iladi | BOR (`core/manager.py`, sizning faylingiz, o'zgartirilmadi); testlar bilan tasdiqlandi |
| MT5 ulanishi qulf ostida (`RLock`, `account_session`) | BOR; yangi test: monitor boshqa hisob bitimlarini o'chirmaydi |
| Takroriy kirish har hisobga alohida | BOR; testlar bilan tasdiqlandi |
| Bitimlar jadvaliga hisob raqami | QO'SHILDI (`mt5_trades.login`, kalit (login, ticket), avtomatik migratsiya) |

`core/manager.py` o'zgarmadi: u `add_mt5_trade` ni `login` siz chaqiradi va faol hisob raqami o'zi yoziladi
(menejer faqat faol hisob bitimlarini yozadi). Ixtiyoriy aniqlik uchun `_handle_auto_results` ichida
`self.db.add_mt5_trade(...)` chaqiruvining oxiriga `, login=res.get("login")` qo'shishingiz mumkin.
Hozircha Auto-BU/Partial faqat FAOL hisob bitimlari uchun ishlaydi (boshqa hisob bitimlari kuzatuvga yozilmaydi).

Tavsiya etilgan commit xabarlari: `feat(risk): instrument limiti va check_duplicates 1-click`, `feat(risk): haftalik zarar va umumiy
drawdown kill-switch`, `feat(shadow): soya jurnal va R-statistika`, `feat(report): weekly_report.py`, `feat(dashboard): monitoring
oynasi va himoyalangan statik`, `fix(bot): dashboard AI so'rovida chat_id KeyError`, `test: test_word_plan_compliance`.

---

# D TO'LQINI — kitob qoidalari bo'yicha to'ldirish (2026-12-11)

Hisobot: `TALABLAR_HISOBOT.md` (30 talab holati). Yo'riqnoma: `YORIQNOMA.md`. Namuna sozlamalar:
`config/settings_wave_d_snippet.yaml` (bot o'qimaydi). Test: 819 ta o'tdi (279 ta yangi).

## Xatti-harakat o'zgarishlari (ishga tushirishdan OLDIN o'qing)

| O'zgarish | Ta'siri | Qaytarish |
|---|---|---|
| Sessiya filtri: sizning `session.enabled: true` kaliti endi ISHLAYDI (avval o'qilmasdi) | Forex/oltin killzone (UZT 10-14, 17-20) tashqarisida bloklanadi; kripto faqat ogohlantiradi | `session.mode: warn` yoki `enabled: false` |
| HTF moslik: trendga qarshi signal bloklanadi (CHoCH bo'lsa qisqa maqsad bilan ruxsat) | Signallar kamayadi | `smc.htf_alignment: score` yoki `off` |
| BOS faqat yangi sindirishda | Takroriy soxta BOS yo'qoladi | `smc.bos_fresh_only: false` |
| Sweep yo'nalishi to'g'rilandi (yuqori sweep = SELL) | Sweep yoqilgan bo'lsa yo'nalish teskarisiga o'zgaradi (sizda sweep o'chiq: `min_quality 75`) | — (xato edi) |
| `tp.tp2_mult/tp3_mult` endi o'qiladi | Sizning 3.0/5.0 qiymatlaringiz ishlaydi (avval 2.5/4.0 qattiq yozilgan edi) | sozlamani o'zgartiring |
| Kunlik 2 SL dan keyin yangi signal yo'q | `risk.max_daily_losses` | `0` |
| Korrelyatsiya: bir tomonda umumiy valyuta (masalan EUR/USD BUY + XAU/USD BUY) bloklanadi | Signallar kamayadi | `risk.correlation_mode: warn` / `off` |
| MT5: SL siz savdo ochilmaydi | — | — |

O'zgarmaganlar: `mt5_max_risk_pct` (3%), `core/manager.py` (sizning faylingiz), yangilik filtri sukuti
(faqat High). Pullback va Fibo+Engulfing sukut bo'yicha O'CHIQ.

## Yangi va o'zgargan fayllar

| Fayl | Nima |
|---|---|
| `utils/sessions.py`, `utils/discipline.py`, `utils/checklist.py`, `utils/risk_policy.py` (yangi) | Sessiya, intizom, eslatma va AI konteksti, risk siyosati |
| `core/smc_tools.py`, `core/patterns.py` (yangi) | CHoCH, OB, Pullback, Fibo+Engulfing, sham shakllari |
| `utils/journal.py`, `scripts/export_journal.py` (yangi) | Jurnal CSV |
| `utils/kb_check.py`, `scripts/kb_tekshiruv.py` (yangi) | Bilim bazasi qamrovi |
| `core/indicator.py` | HTF moslik, CHoCH, POI, sweep tuzatildi, BOS yangiligi, tp koeffitsiyentlari, kitob strategiyalari |
| `bot.py` | `_book_gates` (sessiya, kunlik limit, korrelyatsiya), eslatma sikli, webhook yo'lida ham darvozalar |
| `utils/ai_engine.py` | `book_context` va qisqa RAG so'rovi |
| `utils/mt5_client.py` | SL majburiy |
| `utils/news.py` | `news.min_impact: medium` |
| `utils/database.py` | `get_signal_journal(days)` |

Tavsiya etilgan commit xabarlari: `feat(session): killzone filtri va eslatma`, `feat(smc): CHoCH, OB, pullback,
fibo-engulfing`, `fix(indicator): sweep yo'nalishi, BOS yangiligi, tp koeffitsiyentlari`, `feat(risk): kunlik
SL limiti va korrelyatsiya`, `fix(mt5): SL majburiy`, `feat(journal): CSV eksport`, `docs: talablar hisoboti va yo'riqnoma`.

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
