# Titan V27.2 — kitob talablari bo'yicha hisobot (D3 holati, 2026-12-13)

Asos: `bilim_bazasi/` dagi 4 ta fayl (SMC darsligi, Simple Trading Book, Fibo+Engulfing
strategiyasi, atamalar lug'ati) va sizning `wincalgo_killzone.txt` faylingiz (sessiya vaqtlari).

> **Halol xulosa.** "Bot mukammal" deb tasdiqlab bo'lmaydi: bot hech qachon jonli MT5/Telegram
> bilan sinalmadi va to'liq tarixiy sinovdan (backtest) o'tmadi. Quyida har talab bo'yicha **kod nima
> qiladi** va **qanday testlangan** yozilgan. 30 talabdan 24 tasi to'liq bajarilgan, 5 tasi qisman,
> 1 tasi bajarilmagan (D3 dan keyin ham shunday: D3 to'rt talabning QAMROVINI kengaytirdi — T9, T10,
> T14, T27 — lekin hisob o'zgarmadi). Testlar kodning mantiqini tasdiqlaydi, foyda kafolatini emas.
> Foyda ehtimoli: 6-bo'limda (hozirgi ma'lumot bilan "yetarli emas / past": ijobiy kutilma isbotlanmagan).

## 1. Holat belgilari

| Belgi | Ma'no |
|---|---|
| Bajarildi (yangi) | Botda yo'q edi, qo'shildi va testlandi |
| Bajarildi (tuzatildi) | Bor edi, lekin kitobga zid ishlardi, tuzatildi |
| Bajarildi (avvaldan) | Bor edi va kitobga mos |
| Qisman | Bir qismi bor, farqi pastda yozilgan |
| Bajarilmadi | Hozircha yo'q |
| ⚠ | Standart xatti-harakat o'zgardi (sozlama bilan qaytariladi) |

## 2. Talablar jadvali (T1–T30)

| № | Kitob talabi | Manba | Holat | Qanday bajarilgan / farqi |
|---|---|---|---|---|
| T1 | BOS: narx oxirgi tasdiqlangan pivotni sham YOPILISHI bilan yangidan sindirsa | SMC darslik | Bajarildi (tuzatildi) ⚠ | Avval pivot ustida turgan har sham BOS berardi. Endi faqat yangi sindirish (`smc.bos_fresh_only: true`). |
| T2 | Likvidlik sweep: yuqoridagi likvidlik olinsa SELL, pastdagi olinsa BUY | SMC darslik | Bajarildi (tuzatildi) | Yo'nalish teskari edi, to'g'rilandi. Sozlamangizda `min_quality: 75` bo'lgani uchun sweep o'chiq (faqat BOS). |
| T3 | CHoCH: trend o'zgarishi belgisi | SMC darslik | Bajarildi (yangi) | `core/smc_tools.py: choch_flags`. Trendga qarshi savdo faqat CHoCH bilan va qisqa maqsad bilan. |
| T4 | Order Block (OB) kirish zonasi sifatida | SMC darslik | Bajarildi (yangi) | `find_order_block`: kuchli shamdan oldingi oxirgi qarama-qarshi sham; yopilish bilan buzilgan blok yaroqsiz. |
| T5 | FVG (nomutanosiblik) | SMC darslik | Bajarildi (avvaldan) | Endi OB bilan birga POI (qiziqish zonasi) sifatida sifat balliga kiradi. |
| T6 | Premium/Discount: BUY pastda, SELL yuqorida | SMC darslik | Qisman | Bor edi (0.382/0.618 chegarasi, sifat balliga ta'sir qiladi). Kitob 50% (muvozanat) deydi. Yangi Pullback modelida 0.5–0.786 majburiy. Eski BOS oqimida qattiq to'siq emas. |
| T7 | Yuqori vaqt (HTF) trendi bilan bir yo'nalishda savdo | SMC darslik | Bajarildi (yangi) ⚠ | `smc.htf_alignment: block` (sukut). Qarshi trend faqat CHoCH bilan. `score` = faqat ball, `off` = o'chiq. |
| T8 | Bozor tuzilmasi: HH/HL, LH/LL | SMC darslik | Bajarildi (yangi) | `market_structure`, CHoCH shunga tayanadi. |
| T9 | Killzone: London 10:00–14:00, Nyu-York 17:00–20:00 (UZT) | wincalgo_killzone, SMC | Bajarildi (yangi) ⚠ | `utils/sessions.py`. Sozlamangizda `session.enabled: true` bo'lgani uchun forex/oltin killzone tashqarisida BLOKLANADI. D3: `utils/smc_sessions.py` (v27.5, UTC oynalar) + ixtiyoriy `smc.session_bonus`; ULARNING London oynasi (07–10 UTC) sizning filtringizdan (05–09 UTC) farq qiladi, shuning uchun bonus sukut o'chiq. |
| T10 | Osiyo sessiyasida katta savdo yo'q | SMC, wincalgo | Bajarildi (yangi) ⚠ | 05:00–10:00 UZT: "yonlama bozor" izohi bilan bloklanadi. D3: Osiyo diapazoni sweepi (Judas Swing; kitobdagi "Asian range" rasmi) — `smc.asian_sweep` (sukut o'chiq), HAQIQIY 00–05 UTC oynasi bo'yicha. |
| T11 | London "soxta tushlik" (16:00–17:00 UZT) va killzone tashqarisi | SMC, wincalgo | Bajarildi (yangi) ⚠ | Alohida sabab bilan bloklanadi. Kripto (24/7) sukut bo'yicha faqat ogohlantiradi. |
| T12 | 2–3 yulduzli yangiliklar paytida savdo yo'q | SMC, Simple Trading Book | Bajarildi (yangi) | `news.min_impact: medium` = High+Medium. Sukut o'zgarmadi (faqat High). |
| T13 | Fibo kirish zonasi 0.382–0.786 | Fibo+Engulfing | Bajarildi (yangi) | `fibo_engulfing_setup`. Sukut: O'CHIQ (`signal_mode` bilan yoqiladi). |
| T14 | Fibo maqsadlari 1.272 va 1.618 | Fibo+Engulfing | Bajarildi (yangi) | Kitob misoli (fibo0=3182.896, fibo1=3058.349 → TP1 3024.473, TP2 2981.379) testda tekshirilgan. TP3 = 2.0 kengaytmasi MENING qo'shimcham (kitobda faqat TP1/TP2). D3: asosiy BOS/sweep oqimida ham `smc.tp_mode: fibo` (sukut `rr`); TP1 < 1R yoki TP2 > 6R bo'lsa RR ga qaytadi. |
| T15 | SL fibo 0 darajasida (zarba boshlanishida) | Fibo+Engulfing | Bajarildi (yangi) | + 0.1·ATR bufer. Kitob faqat SELL ni ko'rsatadi, BUY — oynadagi (mirror) taxmin. |
| T16 | Engulfing tasdiq sham | Fibo+Engulfing, STB | Bajarildi (yangi) | `core/patterns.py`: ko'tarilgan va tushgan engulfing. |
| T17 | Boshqa sham shakllari (hammer, shooting star, doji, morning/evening star, uch askar/qarg'a) | Simple Trading Book | Bajarildi (yangi) | `detect_patterns` → bullish / bearish / indecision. |
| T18 | Pullback modeli: BOS → POI ga qaytish → tasdiq sham | SMC darslik | Bajarildi (yangi) | `pullback_setup`. Sukut: O'CHIQ. |
| T19 | Breakout → retest → tasdiq sham (alohida model) | Simple Trading Book | Bajarilmadi | Alohida funksiya yo'q. G'oya Pullback modeli (BOS → qaytish → tasdiq) orqali qisman qoplanadi. |
| T20 | Risk: bitta savdoga 1% (kamdan-kam 1.5%), maksimum 2% | SMC darslik | Qisman | Sukut: faqat ogohlantirish (`[RISK]` qatori), qiymat jim o'zgarmaydi. Qat'iy chegara: `risk.max_risk_pct`. MT5 dagi `mt5_max_risk_pct` 3% da qoldirildi (kichik depozitda minimal lot sig'ishi uchun). |
| T21 | Stop-Loss har doim qo'yiladi | SMC, STB | Bajarildi (tuzatildi) ⚠ | MT5 `open_trade` SL siz (yoki 0, NaN, matn) savdoni ochmaydi. |
| T22 | SL tuzilma ortida (POI/zarba boshlanishi) | SMC, Fibo | Qisman | Yangi strategiyalarda SL POI/zarba ortida. Eski BOS signalida SL = 100 sham ekstremumi − 0.5·ATR (o'zgarmadi), kirish = BOS sham yopilishidagi bozor narxi. |
| T23 | Risk/foyda kamida 1:1.5 (kitob 1:3 gacha) | SMC, STB | Qisman | `smc.min_rr` (sukut 1.5) faqat yangi strategiyalarga qo'llanadi; eski BOS oqimida `rr` faqat ballga kiradi. |
| T24 | Maqsadlar sozlamadan (`tp1/2/3_mult`) | — | Bajarildi (tuzatildi) ⚠ | Avval TP2/TP3 koeffitsiyenti qattiq yozilgan edi (2.5/4.0). Endi sizning 3.0/5.0 qiymatlaringiz ishlaydi. |
| T25 | Kuniga 2 ta SL dan keyin to'xtash | Intizom (kitobda aniq yo'q) | Bajarildi (yangi) ⚠ | `risk.max_daily_losses` (sukut 2, `0` = o'chiq). Kun UTC bo'yicha. Xabar kuniga 1 marta. |
| T26 | Bog'liq juftliklarda bir tomonga ikki savdo ochmaslik | SMC darslik | Bajarildi (yangi) ⚠ | `risk.correlation_mode` (block/warn/off). Umumiy valyuta bir tomonda = to'qnashuv, qarama-qarshi tomon = hedj. Kripto bitta omil. |
| T27 | Savdo oldidan psixologiya/tekshiruv ro'yxati; FOMO va ortiqcha savdodan saqlanish | SMC darslik (13-bob "Psixologik"), Simple Trading Book (8–9-bet "How to Avoid FOMO") | Bajarildi (yangi, D3 da kengaytirildi) | Eslatma: har killzone boshida Telegramga (kuniga 1 marta har zona uchun, shanba-yakshanba yo'q). D3: `bot._psychology_gate` — ketma-ket 2 zarar (12 soatda nollanadi), kuniga 6 signal, FOMO (zonadan >1.5 ATR); sukut `warn`. Kitob psixologiyani umumiy yozadi: 2 / 6 / 1.5 sonlari kitobdan EMAS, v27.5 dan olingan sozlanadigan standartlar. |
| T28 | Savdo jurnali | Intizom (kitobda aniq yo'q) | Bajarildi (yangi) | `python scripts/export_journal.py` → CSV. "Izoh" ustunini (zarar sababi) siz to'ldirasiz: bot sababni bilmaydi. |
| T29 | AI signalni kitob qoidalariga solishtirib baholaydi | SMC darslik | Bajarildi (yangi) | AI promptiga qoidalar ro'yxati + joriy holat (sessiya, HTF, bugungi SL lar) qo'shiladi; RAG qidiruvi qisqa so'rov bilan. |
| T30 | Bilim bazasi vektor indeksi qurilgan | — | Qisman | Indeksni `build_vectors.py` quradi (Gemini kvotasi kerak, sizning kompyuteringizda). `scripts/kb_tekshiruv.py` faqat matnda kalit so'zlar borligini tekshiradi. |

**Jami:** Bajarildi 24 (yangi 19, tuzatildi 4 — T1, T2, T21, T24, avvaldan 1 — T5), Qisman 5 (T6, T20, T22, T23, T30), Bajarilmadi 1 (T19).

### 2b. Kitobdan tashqari intizom va xavf qatlamlari (D2, D3)

Bular kitob "talablari" emas, lekin kitob qoidalarini amalda ushlab turadi. Holat belgilari yuqoridagidek.

| № | Qatlam | Qayerda | Holat | Izoh |
|---|---|---|---|---|
| X1 | Bir simvolda savdo soni limiti (sukut 1) | `mt5_max_pos_per_symbol`, 1-click ham | Bajarildi (D2) ⚠ | Telegram -> "Instrument limiti". |
| X2 | Haftalik zarar limiti (6%) | `check_weekly_drawdown` | Bajarildi (D2) ⚠ | Dushanba 00:00 UTC dan; yangi haftada o'zi ochiladi. |
| X3 | Haftalik byudjetni savdo OLDIDAN tekshirish | `risk_guard.week_budget_check`, `open_trade` | Bajarildi (D3) ⚠ | v27.5 g'oyasi; kunlik byudjet tekshiruvi bilan bir xil mantiq. |
| X4 | Umumiy drawdown kill-switch (12%, LATCH) | `check_total_drawdown`, `kill_reset` | Bajarildi (D2) ⚠ | O'zi ochilmaydi. |
| X5 | Soya jurnal, R-statistika, haftalik hisobot | `utils/shadow_journal.py`, `scripts/weekly_report.py` | Bajarildi (D2) | AI filtri foyda keltiryaptimi — shu yerda ko'rinadi. |
| X6 | Ikki hisobda avto-savdo (hisob bo'yicha lot, bitimda hisob raqami) | `open_trade_all_accounts`, `mt5_trades.login` | Bajarildi (D2) | `core/manager.py` sizniki, o'zgartirilmadi. |
| X7 | Foyda ehtimoli hisoblagichi | `utils/profit_probability.py`, `scripts/profit_probability.py` | Bajarildi (D3) | Faqat HISOB: natija beradigan strategiya emas (6-bo'lim). |

## 3. Bilim bazasi qamrovi (matn tekshiruvi)

`python scripts/kb_tekshiruv.py bilim_bazasi` (sizning KB zipingizda ishga tushirilgan):
kitob talablaridan **21/21** ning kalit so'zi bazada topildi (BOS 84, likvidlik 240, CHoCH 29,
Order Block 45, FVG 63, Premium/Discount 29, killzone/London/Nyu-York 51, yangilik 17, Fibo 21+18, ...).

**Kitobda aniq yozilmagan** (bot intizomi uchun qo'shilgan): kunlik 2-SL to'xtatgichi (T25) va savdo jurnali (T28).
"Jurnal" so'zi bazada faqat "Uoll-strit jurnali" sifatida uchraydi.

## 4. Nimani tekshirdim va nimani tekshira olmadim

| Tekshirildi | Natija |
|---|---|
| Avtomatik testlar (sintetik shamlar bilan) | D3 dan keyin: `pytest` — 1227 ta o'tdi (kitob_D da 819, D2 dan keyin 1063); `unittest discover` — 408 ta OK (D2 dan keyin 244) |
| D3 testlari (`tests/test_d3_v275_port.py`) | 164 ta; v27.5 ning 5 ta kitob-testi 1:1 ko'chirilgan |
| Kalit qoidalarni buzish sinovi (mutatsiya), kitob_D: kunlik limit, SL majburiy, sweep yo'nalishi, BOS yangiligi, sessiya rejimi, jurnal xavfsizligi, KB qamrovi | 8 tadan 8 tasi ushlandi |
| Mutatsiya sinovi, D3: zarar seriyasi oynasi, FOMO ishorasi, haftalik byudjet, `current_session`, Fibo TP qo'riqchisi, sukut rejim, MT5 oldindan tekshiruv, bot bloki, binomial nol natija, bonus chegarasi, Osiyo sweep sukuti, jurnal OPEN qatorlari | 12 tadan 12 tasi ushlandi (bittasi dastlab o'tib ketgan edi: nol natijani foyda deb sanash; test qo'shildi) |
| Yangi fayllar `black -l 88` va `flake8 --max-line-length 88` | Ha, ogohlantirishsiz |

| Tekshira olmadim | Sabab |
|---|---|
| Jonli MT5 va Telegram | Mening muhitimda ular yo'q. Birinchi ishga tushirishni demo hisobda qiling. |
| Tarixiy sinov (backtest) | Strategiya foydali ekanini isbotlamadim. D3 da faqat INDIKATIV sinov qildim (6.3-bo'lim: bitta juftlik, 7 oy, AI filtrisiz). Yangi strategiyalar shuning uchun sukut bo'yicha O'CHIQ. |
| Vektor indeksi sifati | `build_vectors.py` Gemini embedding kvotasini sarflaydi, sizda ishlaydi. |
| `core/manager.py` (sizning faylingiz) | Zipda yo'q, o'zgartirilmadi. U 2-kirish va `loss_streak` ni o'zi boshqaradi. |

## 5. Ma'lum cheklovlar

- Kitoblar mashina tarjimasi: "Buyurtma bloki", "Nomutanosiblik" kabi atamalar noaniq. Lug'at fayli (`00_SMC_atamalar_xaritasi.txt`) shuning uchun bor.
- Kitob misollari asosan SELL tomonida; BUY mantig'i ko'zgudagi aks (taxmin).
- Kitoblar mualliflik huquqi ostida: faqat shaxsiy botingiz uchun, tarqatmang va sotmang.
- Bilim bazasi AI ga ma'lumot beradi, qaror qabul qilmaydi. Bu moliyaviy maslahat emas va foyda kafolati emas.

## 6. Foyda ko'rish ehtimoli (D3)

Savol: "bot foyda ko'rishi ehtimoli qancha?" Halol javob: **hozirgi ma'lumot bilan uni ishonchli aytib bo'lmaydi.** Soya jurnali
yangi (yopilgan signal yo'q), bot hech qachon jonli sinalmadi. Shuning uchun uch qatlamli baho beraman: (1) formula (win-rate ga
bog'liq), (2) Monte-Karlo (risk va drawdown), (3) indikatorning ommaviy EUR/USD tarixidagi indikativ sinovi. Hammasi
`scripts/profit_probability.py` bilan takrorlanadi (3-qatlam: skript yo'q, natijalar quyida).

### 6.1 Formula: win-rate -> foyda ehtimoli (RR = 1:1.5, xarajatsiz; zararsizlik win-rate = 40%)

| Win-rate | Kutilma (R/savdo) | 30 savdodan keyin foyda | 100 savdodan keyin | 300 savdodan keyin |
|---|---|---|---|---|
| 30% | -0.250 | 8.4% | 1.2% | 0.0% |
| 35% | -0.125 | 22.0% | 12.5% | 3.1% |
| 40% | 0.000 | 42.2% | 45.7% | 47.5% |
| 45% | +0.125 | 64.1% | 81.7% | 95.4% |
| 50% | +0.250 | 81.9% | 97.2% | 100.0% |
| 55% | +0.375 | 92.9% | 99.8% | 100.0% |
| 60% | +0.500 | 97.9% | 100.0% | 100.0% |

RR 1:2 da zararsizlik win-rate 33.3%: 40% win-rate 100 savdodan keyin 90.9% foyda beradi. Xarajat (spred + komissiya + slippage ~0.05R)
zararsizlik nuqtasini RR 1.5 da 40% dan ~42% ga suradi. Ma'no: **foyda ehtimoli win-rate zararsizlik nuqtasidan qancha yuqoriligiga
va savdolar soniga bog'liq**; nuqtadan pastda savdolar ko'payganda ehtimol KAMAYADI.

### 6.2 Monte-Karlo: risk va drawdown (RR 1:1.5, xarajat 0.05R, 100 savdo, 20 000 yo'l)

| Win-rate | Kutilma | 100 savdodan keyin foyda | Risk 1%: 12% drawdownga yetish | Risk 1%: median daromad | Risk 2%: 12% drawdownga yetish | Risk 2%: median daromad |
|---|---|---|---|---|---|---|
| 35% | -0.175R | 5.9% | 90.9% | -16.7% | 99.8% | -31.5% |
| 40% | -0.050R | 30.3% | 66.9% | -5.6% | 98.2% | -12.2% |
| 45% | +0.075R | 69.1% | 35.2% | +7.0% | 90.6% | +12.7% |
| 50% | +0.200R | 93.3% | 12.6% | +21.2% | 73.8% | +44.5% |
| 55% | +0.325R | 99.4% | 3.2% | +37.3% | 49.2% | +85.4% |
| 60% | +0.450R | 100.0% | 0.6% | +55.5% | 27.0% | +137.8% |

Haftalik 6% limit (haftada 10 savdo; taxminiy: hafta ichidagi pikdan pasayish deb hisoblandi): 50% win-rate da risk 1% bo'lsa haftada 6% pasayish ehtimoli ~5%, 2% bo'lsa ~52%; 40% win-rate da
mos ravishda ~15% va ~72%. **Xulosa: bitta savdoga 2% risk bilan ijobiy kutilmali strategiyada ham 12% umumiy kill-switch ehtimoli
yuqori (50% win-rate da ~74%); 1% da u ancha past (~13%).** Kitob ham 1% (ko'pi bilan 2%) deydi. Eslatma: `mt5_max_risk_pct` hozir 3%
(kichik depozit uchun); riskni 1% ga tushirish yaxshiroq: `python scripts/risk_guard_settings.py max_risk 1`.

### 6.3 Indikativ sinov: GeminiIndicator ommaviy EUR/USD H1 tarixida

Ma'lumot: `backtesting` kutubxonasi bilan birga keladigan ommaviy EUR/USD H1 (2017-04..2018-02, 5000 sham). Har sham uchun signal
so'raldi, savdo SL/TP1 gacha 240 sham kuzatildi, SL va TP bir shamda bo'lsa SL (konservativ), xarajat 1.5 pip. Savdolar bir-biriga
ustma-ust tushmaydi. **AI filtri, killzone filtri, kunlik limit va psixologiya YO'Q** — bu bot signalining "xom" holati.

| Variant | Signallar | Win-rate (95% oraliq) | Zararsizlik win-rate | Kutilma (R) | "Haqiqiy kutilma > 0" ehtimoli | 100 savdoda foyda (binomial / Monte-Karlo, risk 1%) | Daraja |
|---|---|---|---|---|---|---|---|
| `min_quality 70` (sukut) | 33 | 33.3% (19.8–50.4%) | 44.8% | -0.21 | 10% | 1% / 1% | past |
| `min_quality 50` (sweep yoqiq) | 47 | 44.7% (31.4–58.8%) | 47.6% | -0.06 | 34% | 28% / 26% | past |
| `min_quality 70` + `tp_mode: fibo` | 33 | 33.3% (19.8–50.4%) | 44.5% | -0.20 | 11% | 1% / 1% | past |
| `min_quality 50` + `tp_mode: fibo` | 45 | 46.7% (32.9–60.9%) | 45.7% | +0.02 | 53% | 59% / 53% | past |

Nima aytib bo'ladi: bu ma'lumotda indikatorning xom signalida **ijobiy kutilma isbotlanmadi** (4 variantdan 3 tasida kutilma manfiy,
bittasida ~0; ishonch oralig'lari 0 ni qamraydi). Nima aytib BO'LMAYDI: bu bot jonli ishlaganda zarar ko'radi degan xulosa — namuna
kichik (33–47 savdo), bitta juftlik, 7 oy, H1 (bot 15m/1h da ishlashi mumkin), AI filtri va sessiya filtri yo'q, SL keng
(o'rtacha 79–134 pip: 100 shamlik ekstremum), savdolarning ~21–36% i 240 shamda hal bo'lmay bozor narxida yopildi.
Fibo TP varianti 1 ta xususiy holda yaxshiroq ko'rindi, lekin farq statistik ahamiyatsiz.

### 6.4 Xulosa darajasi

| Savol | Javob |
|---|---|
| Foyda ehtimoli (bugungi dalil bilan) | **Past / noaniq.** Xom signalda ijobiy kutilma isbotlanmadi; AI filtri ta'sirini faqat soya jurnali ko'rsatadi (hali ma'lumot yo'q). |
| Qachon aniq aytish mumkin | Kamida 30 (yaxshisi 100) ta yopilgan APPROVE signaldan keyin: `python scripts/profit_probability.py`. "yuqori" daraja = "haqiqiy kutilma > 0" ehtimoli >= 90%. |
| Foyda ehtimolini oshiradigan nima | (1) win-rate zararsizlik nuqtasidan yuqori bo'lishi (RR 1.5 da >40%, xarajat bilan >42%); (2) risk 1%; (3) faqat soya jurnalda tasdiqlangan sozlamalarni yoqish. |
| Nima kafolatlanmaydi | Foyda. Bu bahoning hammasi o'tmish ma'lumotiga va "kelajak o'xshash" farazga tayanadi. Moliyaviy maslahat emas. |
