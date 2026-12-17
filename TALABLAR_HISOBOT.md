# Titan V27.2 — kitob talablari bo'yicha hisobot

Asos: `bilim_bazasi/` dagi 4 ta fayl (SMC darsligi, Simple Trading Book, Fibo+Engulfing
strategiyasi, atamalar lug'ati) va sizning `wincalgo_killzone.txt` faylingiz (sessiya vaqtlari).

> **Halol xulosa.** "Bot mukammal" deb tasdiqlab bo'lmaydi: bot hech qachon jonli MT5/Telegram
> bilan va tarixiy ma'lumotda (backtest) sinalmadi. Quyida har talab bo'yicha **kod nima qiladi**
> va **qanday testlangan** yozilgan. 30 talabdan 24 tasi to'liq bajarilgan, 5 tasi qisman,
> 1 tasi bajarilmagan. Testlar kodning mantiqini tasdiqlaydi, foyda kafolatini emas.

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
| T9 | Killzone: London 10:00–14:00, Nyu-York 17:00–20:00 (UZT) | wincalgo_killzone, SMC | Bajarildi (yangi) ⚠ | `utils/sessions.py`. Sozlamangizda `session.enabled: true` bo'lgani uchun forex/oltin killzone tashqarisida BLOKLANADI. |
| T10 | Osiyo sessiyasida katta savdo yo'q | SMC, wincalgo | Bajarildi (yangi) ⚠ | 05:00–10:00 UZT: "yonlama bozor" izohi bilan bloklanadi. |
| T11 | London "soxta tushlik" (16:00–17:00 UZT) va killzone tashqarisi | SMC, wincalgo | Bajarildi (yangi) ⚠ | Alohida sabab bilan bloklanadi. Kripto (24/7) sukut bo'yicha faqat ogohlantiradi. |
| T12 | 2–3 yulduzli yangiliklar paytida savdo yo'q | SMC, Simple Trading Book | Bajarildi (yangi) | `news.min_impact: medium` = High+Medium. Sukut o'zgarmadi (faqat High). |
| T13 | Fibo kirish zonasi 0.382–0.786 | Fibo+Engulfing | Bajarildi (yangi) | `fibo_engulfing_setup`. Sukut: O'CHIQ (`signal_mode` bilan yoqiladi). |
| T14 | Fibo maqsadlari 1.272 va 1.618 | Fibo+Engulfing | Bajarildi (yangi) | Kitob misoli (fibo0=3182.896, fibo1=3058.349 → TP1 3024.473, TP2 2981.379) testda tekshirilgan. TP3 = 2.0 kengaytmasi MENING qo'shimcham (kitobda faqat TP1/TP2). |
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
| T27 | Savdo oldidan psixologiya/tekshiruv ro'yxati | SMC darslik (FOMO, intizom) | Bajarildi (yangi) | Har killzone boshida Telegramga eslatma (kuniga 1 marta har zona uchun, shanba-yakshanba yo'q). |
| T28 | Savdo jurnali | Intizom (kitobda aniq yo'q) | Bajarildi (yangi) | `python scripts/export_journal.py` → CSV. "Izoh" ustunini (zarar sababi) siz to'ldirasiz: bot sababni bilmaydi. |
| T29 | AI signalni kitob qoidalariga solishtirib baholaydi | SMC darslik | Bajarildi (yangi) | AI promptiga qoidalar ro'yxati + joriy holat (sessiya, HTF, bugungi SL lar) qo'shiladi; RAG qidiruvi qisqa so'rov bilan. |
| T30 | Bilim bazasi vektor indeksi qurilgan | — | Qisman | Indeksni `build_vectors.py` quradi (Gemini kvotasi kerak, sizning kompyuteringizda). `scripts/kb_tekshiruv.py` faqat matnda kalit so'zlar borligini tekshiradi. |

**Jami:** Bajarildi 24 (yangi 19, tuzatildi 4 — T1, T2, T21, T24, avvaldan 1 — T5), Qisman 5 (T6, T20, T22, T23, T30), Bajarilmadi 1 (T19).

## 3. Bilim bazasi qamrovi (matn tekshiruvi)

`python scripts/kb_tekshiruv.py bilim_bazasi` (sizning KB zipingizda ishga tushirilgan):
kitob talablaridan **21/21** ning kalit so'zi bazada topildi (BOS 84, likvidlik 240, CHoCH 29,
Order Block 45, FVG 63, Premium/Discount 29, killzone/London/Nyu-York 51, yangilik 17, Fibo 21+18, ...).

**Kitobda aniq yozilmagan** (bot intizomi uchun qo'shilgan): kunlik 2-SL to'xtatgichi (T25) va savdo jurnali (T28).
"Jurnal" so'zi bazada faqat "Uoll-strit jurnali" sifatida uchraydi.

## 4. Nimani tekshirdim va nimani tekshira olmadim

| Tekshirildi | Natija |
|---|---|
| Avtomatik testlar (sintetik shamlar bilan) | 819 ta o'tdi (540 ta avvalgi + 279 ta yangi) |
| Kalit qoidalarni buzish sinovi (mutatsiya): kunlik limit, SL majburiy, sweep yo'nalishi, BOS yangiligi, sessiya rejimi, jurnal xavfsizligi, KB qamrovi | 8 tadan 8 tasi testlar tomonidan ushlandi |
| Yangi fayllar `black -l 88` va `flake8` dan o'tdi | Ha (E501 uzun docstring qatorlari bundan mustasno) |

| Tekshira olmadim | Sabab |
|---|---|
| Jonli MT5 va Telegram | Mening muhitimda ular yo'q. Birinchi ishga tushirishni demo hisobda qiling. |
| Tarixiy sinov (backtest) | Strategiya foydali ekanini isbotlamadim. Yangi strategiyalar shuning uchun sukut bo'yicha O'CHIQ. |
| Vektor indeksi sifati | `build_vectors.py` Gemini embedding kvotasini sarflaydi, sizda ishlaydi. |
| `core/manager.py` (sizning faylingiz) | Zipda yo'q, o'zgartirilmadi. U 2-kirish va `loss_streak` ni o'zi boshqaradi. |

## 5. Ma'lum cheklovlar

- Kitoblar mashina tarjimasi: "Buyurtma bloki", "Nomutanosiblik" kabi atamalar noaniq. Lug'at fayli (`00_SMC_atamalar_xaritasi.txt`) shuning uchun bor.
- Kitob misollari asosan SELL tomonida; BUY mantig'i ko'zgudagi aks (taxmin).
- Kitoblar mualliflik huquqi ostida: faqat shaxsiy botingiz uchun, tarqatmang va sotmang.
- Bilim bazasi AI ga ma'lumot beradi, qaror qabul qilmaydi. Bu moliyaviy maslahat emas va foyda kafolati emas.
