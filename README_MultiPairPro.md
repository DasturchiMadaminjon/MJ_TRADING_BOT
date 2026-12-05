# MultiPairPro: sozlash qo'llanmasi

Bitta grafikka qo'yiladi, bir nechta instrumentni kuzatadi. Strategiya: **H4 da EMA 50/200 trend + H1 da RSI pullback + ADX filtri**, SL/TP ATR bo'yicha. Martingale yo'q, grid yo'q.

> Foydani kafolatlamaydi. Kompilyatsiya qilib ko'rilmagan va Strategy Tester'da sinalmagan. Avval demo hisobda ishlating.

## 1. Qaysi instrumentlarda ishlaydi

Risk ustuni taxminiy: 78$ hisobda **0.01 lot** bilan SL urilsa yo'qotiladigan ulush (H1 ATR odatiy bo'lganda). Real qiymat volatillikka bog'liq. Robot o'zi hisoblaydi va `Maks risk` (3%) dan oshsa savdoni o'tkazib yuboradi, Experts logida sababi yoziladi.

| Instrument | 78$ standart hisobda | Taxminiy risk | Izoh |
|---|---|---|---|
| EURUSD | Ha | 1.5–2.3% | Asosiy, eng arzon spred |
| USDJPY | Ha | 1.3–1.9% | |
| AUDUSD | Ha | 1.2–1.8% | |
| NZDUSD | Ha | 1.1–1.7% | |
| USDCAD | Ha | 1.3–2.0% | |
| USDCHF | Ha | 1.4–2.0% | |
| GBPUSD | Ba'zan | 2–3% | Volatillik oshsa o'tkazib yuboriladi |
| EURJPY | Ba'zan | 2–3% | |
| GBPJPY | Kamdan-kam | 2.5–4% | Ko'pincha o'tkazib yuboriladi |
| XAUUSD (oltin) | **Yo'q** | 10–19% | Faqat cent hisobda yoki 500$+ depozitda. Oltin uchun alohida robotingiz bor |
| SOLUSD, BTCUSD | **Yo'q** | | Bu strategiya kripto 24/7 uchun emas. SOL uchun alohida robot bor |
| Indekslar, neft | Tavsiya etilmaydi | | Sinalmagan |

Valyuta konflikti filtri: bir valyutaga bir yo'nalishda 1 tadan ortiq pozitsiya ochilmaydi. Masalan EURUSD BUY ochiq bo'lsa, GBPUSD BUY, EURJPY BUY va USDCHF SELL ochilmaydi (hammasi bitta valyutaga tikish bo'ladi).

## 2. Sozlash jadvali (78$ depozit)

| Parametr | Qiymat | Nima uchun |
|---|---|---|
| `InpSymbols` | `EURUSD,GBPUSD,USDJPY,AUDUSD,USDCAD,NZDUSD,USDCHF,EURJPY` | Ro'yxat vergul bilan, ko'pi bilan 15 ta |
| `InpSymbolSuffix` | `` (bo'sh) | Brokeringizda `EURUSDm` yoki `EURUSD.` bo'lsa `m` yoki `.` yozing |
| `InpSignalTF` / `InpTrendTF` | H1 / H4 | Standart |
| `InpRiskPercent` | 1.5 | Min lot odatda undan yuqori risk beradi, shuning uchun 2-qatordagi limit ishlaydi |
| `InpHardMaxRiskPct` | 3.0 | Min lot riski shundan oshsa savdo yo'q |
| `InpMaxTotalRiskPct` | 5.0 | Hamma ochiq pozitsiyalar jami riski. 78$ da amalda 2 ta pozitsiya |
| `InpMaxPositions` | 3 | Depozit o'sgach jami risk limiti baribir to'xtatadi |
| `InpMaxPerCurrency` | 1 | Valyuta konflikti filtri |
| `InpMaxDailyLossPct` | 5.0 | Kunlik zarar 5% ga yetsa, ertagacha savdo yo'q |
| `InpMaxConsecLosses` | 3 | 3 ta ketma-ket zarardan keyin ertagacha pauza |
| `InpMaxSpreadAtrFrac` | 0.20 | Spred ATR ning 20% idan oshsa kirmaydi |
| `InpSlAtrMult` | 1.5 | SL = 1.5 ATR |
| `InpTp1R` / `InpTp2R` / `InpTp3R` | 1.0 / 1.5 / 2.5 | Bosqichlar R da (R = SL masofasi) |
| `InpStartHour` / `InpEndHour` | 8 / 20 | **Server vaqti**, London + Nyu-York |
| `InpFridayNoEntryHour` / `InpFridayCloseHour` | 16 / 20 | Juma kuni yangi savdo 16:00 gacha, 20:00 da hammasi yopiladi |
| `InpBlackoutFrom` / `InpBlackoutTo` | 0 / 0 | Yangilik soatlarini o'tkazib yuborish uchun, masalan 14 / 17 |
| `InpMagic` | 777001 | Boshqa robotlardan farq qiladi |
| `InpUseAiGateway` | true | `http://127.0.0.1:8000` WebRequest ro'yxatida bo'lishi shart |

Server vaqti: Market Watch'dagi soatga qarang. Server UTC+2 bo'lsa, Toshkent vaqti = server + 3 soat. Ya'ni 08–20 server vaqti = 11:00–23:00 Toshkent.

## 3. Ishga tushirish

1. `MultiPairPro.mq5` ni `MQL5\Experts` ga ko'chiring, MetaEditor'da **F7** bosing.
2. Market Watch'da hamma instrumentlar ko'rinib turishi uchun o'ng tugma, "Show All". Robot ularni o'zi ham qo'shadi.
3. **Faqat bitta** grafikka (masalan EURUSD H1) qo'ying. Boshqa grafiklarga qo'ymang, robot hammasini o'zi kuzatadi.
4. Algo Trading tugmasini yoqing. WebRequest ro'yxatida `http://127.0.0.1:8000` borligini tekshiring.
5. `ai_gateway.py` ishlab turishi kerak.
6. Experts logida shu qator chiqishi kerak: `[MPP][INIT] 8 instrument: ...`. Topilmagan instrument bo'lsa ogohlantirish chiqadi, suffiksni tekshiring.

## 4. Bot bilan ulanish

| Hodisa | Qachon | Telegram sarlavhasi |
|---|---|---|
| `/evaluate` | Signal chiqqanda, savdodan oldin | AI tahlili: APPROVE yoki REJECT |
| `OPENED` | Savdo ochilganda | YANGI BITIM OCHILDI |
| `TP1_PARTIAL` | 1R da: SL breakeven ga, lot yetsa 50% yopiladi | TP1 URILDI |
| `TP2_PARTIAL` | 1.5R da: SL 0.5R foydani qulflaydi, trailing boshlanadi | TP2 URILDI |
| `TP3_CLOSED` | Yakuniy TP (2.5R) | TP3 |
| `SL_HIT` | Zarar bilan SL | STOP LOSS URILDI |
| `CLOSED` | Breakeven, trailing yoki Juma yopish | BITIM YOPILDI |

AI faqat riskni **kamaytira** oladi (1.5% dan past), oshira olmaydi. `tp1_price` maydoni 1R darajasini, `tp3_price` yakuniy TP ni bildiradi. Gateway kodini o'zgartirish shart emas.

Muhim: AI prompt'iga forex kontekstini qo'shing (spred 20–30 punkt normal; oltin emas). Aks holda AI to'g'ri signallarni rad etishi mumkin.

AI javobini kutish paytida (6 soniyagacha) robot boshqa pozitsiyalarni boshqarmaydi. Server tez javob berishi kerak.

## 5. Cheklovlar

- 0.01 lotni bo'lib bo'lmaydi: 1 va 2-bosqichda qisman yopish ishlamaydi, faqat SL suriladi. Telegram sarlavhasi baribir "50% yopildi" deydi, izohda "min lot saqlandi" yoziladi.
- Yangilik filtri avtomatik emas: `InpBlackoutFrom/To` ni o'zingiz sozlaysiz.
- Kunlik limit faqat shu robotning (`InpMagic`) savdolarini hisoblaydi.
- Tester'da AI va Telegram o'chiq. Ko'p instrumentli test uchun Strategy Tester'da barcha simvollar tarixini yuklab olish kerak.

## v1.01 — Bitta nusxa qulfi (MUHIM)

Robot **bitta grafikka** qo'yiladi (istalgan juftlik, H1 tavsiya). U `InpSymbols` dagi 8 juftlikni o'zi
skanerlaydi, shuning uchun har bir juftlik grafigiga alohida qo'yish KERAK EMAS.

Agar tasodifan bir nechta grafikka qo'yilsa, v1.01 da faqat bittasi ("ASOSIY") savdo qiladi, qolganlari
"ZAXIRA" rejimiga o'tadi (savdo ham, Telegram xabari ham yo'q). Jurnalda (Experts) shunday yoziladi:

```
[MPP][LOCK] EURUSD: bu nusxa ASOSIY - savdo qiladi
[MPP][LOCK] GBPUSD: ZAXIRA rejimi - robot boshqa grafikda allaqachon ishlayapti, bu nusxa savdo QILMAYDI
```

- Asosiy grafik yopilsa yoki robot olib tashlansa, qulf bo'shaydi va zaxiradagi nusxa 15 soniyadan keyin asosiy bo'ladi.
- Timeframe o'zgartirish qulfni buzmaydi (robot qayta ishga tushadi va qulfni qayta oladi).
- Ortiqcha nusxalarni olib tashlash: grafikda o'ng tugma → Ekspertlar ro'yxati → Olib tashlash.
