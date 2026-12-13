# Titan V27.2 — foydalanish yo'riqnomasi (kitob qoidalari bilan)

Bu hujjat: bot nima qiladi, qanday o'rnatiladi, qaysi sozlama nimani o'zgartiradi va muammo
chiqsa nima qilish kerak. Talablar holati: `TALABLAR_HISOBOT.md`.

> Bot signal va (yoqilgan bo'lsa) MT5 savdo beradi, lekin foyda kafolatlanmaydi. Birinchi marta
> **demo hisobda** ishga tushiring. Bu moliyaviy maslahat emas.

## 1. Bot qanday ishlaydi (qisqa oqim)

```
Skaner (har simvol) → signal (BOS / sweep; ixtiyoriy: Pullback, Fibo+Engulfing)
   → yangilik filtri → KITOB DARVOZALARI → takror to'xtatgich → AI baholaydi → Telegram / MT5
```

**Kitob darvozalari** (yangi), shu tartibda: 1) sessiya/killzone, 2) kunlik 2-SL to'xtatgichi,
3) korrelyatsiya. Birortasi to'ssa, signal AI ga ham, Telegramga ham yuborilmaydi; sababi logga yoziladi.
TradingView `/webhook` signallari ham shu darvozalardan o'tadi (AI dan oldin).

## 2. O'rnatish

1. Botni to'xtating (`bot_stop_bg.bat`) va loyiha papkasini zaxiralang.
2. Zip ichidagi papka mazmunini loyiha ildiziga nusxalang (fayllar ustidan yoziladi). Tegilmaydi:
   `.env`, `config/settings.yaml`, `core/manager.py`, `watchdog.py`, `logs/`, `data/`, `bilim_bazasi/`.
3. Tekshiring: `python scripts/check_install.py` (`XATO` bo'lmasligi kerak).
4. Bilim bazasi: KB zipidagi `.txt` fayllarni `bilim_bazasi/` ga qo'ying, `python build_vectors.py`
   bilan indeksni quring, so'ng tekshiring: `python scripts/kb_tekshiruv.py`.
5. Birinchi ishga tushirish: demo MT5 hisobi, `session.mode: warn` (bloklamasdan kuzatish) bilan 1–2 kun.

## 3. Sozlamalar (`config/settings.yaml`)

Hammasi ixtiyoriy: yozmasangiz sukut qiymat ishlaydi. Namuna: `config/settings_wave_d_snippet.yaml`.

### 3.1 Sessiya va killzone (`session`)

| Kalit | Sukut | Ma'no |
|---|---|---|
| `enabled` | `false` | `true` bo'lsa filtr ishlaydi. **Sizda `true`** (eski fayldan). |
| `mode` | `block` | `block` = killzone tashqarisida signal berilmaydi; `warn` = faqat ogohlantirish; `off` = o'chiq. |
| `crypto_mode` | `warn` | Kripto (24/7) uchun alohida rejim. |
| `utc_offset_hours` | `5` | Toshkent (UZT). |
| `killzones` | London 10:00–14:00, NY 17:00–20:00 | Ro'yxat: `- {name: london_killzone, start: "10:00", end: "14:00"}`. |
| `reminders` | `true` | Killzone boshida Telegramga tekshiruv ro'yxati. |
| `reminder_window_min` | `15` | Killzone boshlanganidan keyin eslatma yuborish oynasi. |

Zonalar (UZT): Osiyo 05:00–10:00 (savdo yo'q), London 10:00–14:00 (killzone), "soxta tushlik"
16:00–17:00 (savdo yo'q), NY 17:00–20:00 (killzone), qolgani — killzone tashqarisi.
Eski `london_start`, `ny_start` kalitlari endi o'qilmaydi.

⚠ **Muhim:** `enabled: true` + `mode: block` bo'lsa, forex va oltin bo'yicha killzone tashqarisidagi
signallar BLOKLANADI. Bu kitobning qoidasi, lekin signallar soni sezilarli kamayadi. Avval `mode: warn` bilan sinang.

### 3.2 Strategiyalar (`smc`)

| Kalit | Sukut | Ma'no |
|---|---|---|
| `signal_mode` | `"Faqat BOS"` | Matnda `pullback` bo'lsa Pullback yoqiladi; `engulf` bo'lsa Fibo+Engulfing yoqiladi; `sweep` bo'lsa sweep yoqiladi. |
| `min_quality` | `70` (sizda `75`) | Sifat ball chegarasi. `50` va past = sweep ham yoqiladi. |
| `htf_alignment` | `block` | `block` = HTF trendga qarshi savdo yo'q (CHoCH bundan mustasno); `score` = ball kamayadi; `off` = o'chiq. |
| `bos_fresh_only` | `true` | BOS faqat yangi sindirishda (eski xatti-harakat: `false`). |
| `swing_len` | `5` | Pivot oynasi. |
| `ob_strength` | `1.5` | Order Block uchun kuchli sham: tana ≥ 1.5·ATR. |
| `min_rr` | `1.5` | Pullback va Fibo+Engulfing uchun minimal risk/foyda. |
| `pullback_zone` | `[0.5, 0.786]` | Qaytish zonasi (zarbaning ulushi). |
| `pullback_max_age`, `engulf_max_age` | `20`, `10` | Signal necha shamgacha yaroqli. |
| `sl_buffer_atr` | `0.1` | SL buferi (ATR ulushi). |
| `fibo_target_tp2` | `1.618` | Fibo maqsadi (TP2). |
| `counter_trend_tp` | `[1.0, 1.5, 2.0]` | Trendga qarshi (CHoCH) savdo maqsadlari. |

Yoqish misollari:

```yaml
smc:
  signal_mode: "BOS + Pullback"                 # BOS + kitob pullback modeli
  # signal_mode: "BOS + Fibo Engulfing"          # BOS + Fibo/Engulfing
  # signal_mode: "BOS + Pullback + Fibo Engulfing"
```

Yangi strategiyalar sukut bo'yicha O'CHIQ: ular backtestdan o'tmagan. Avval demo hisobda kuzating.
Maqsadlar `tp.tp1_mult / tp2_mult / tp3_mult` dan olinadi (sizda 1.5 / 3.0 / 5.0).

### 3.3 Intizom va risk (`risk`)

| Kalit | Sukut | Ma'no |
|---|---|---|
| `max_daily_losses` | `2` | Bugun shuncha SL bo'lsa yangi signal berilmaydi. `0` = o'chiq. Kun UTC bo'yicha (Toshkentda 05:00 da almashadi). |
| `correlation_mode` | `block` | `block` / `warn` / `off`. Bir tomonda umumiy valyutali ikkinchi savdo ochilmaydi. |
| `correlation_window_hours` | `24` | Ochiq (PENDING) signal necha soat hisobga olinadi. |
| `max_risk_pct` | yo'q | Qat'iy chegara: `trend.risk_perc` shundan oshmaydi. Berilmasa faqat ogohlantirish. |

Misol: EUR/USD BUY ochiq bo'lsa, GBP/USD BUY bloklanadi (ikkalasida USD bir tomonda: qisqa).
XAU/USD BUY ham bloklanadi (u ham USD ga qarshi). EUR/GBP SELL ruxsat: EUR qarama-qarshi tomonda (hedj).
Kriptolar bitta guruh: ETH/USDT BUY ochiq bo'lsa BTC/USDT BUY bloklanadi.
13 ta simvolli ro'yxatda bu signallar sonini kamaytiradi: ko'p bloklansa `correlation_mode: warn` ga o'ting.

Risk: kitob 1% (kamdan-kam 1.5%), maksimum 2% deydi. `trend.risk_perc: 2.0` bo'lsa ishga tushganda
`[RISK]` ogohlantirishi chiqadi. MT5 bitta savdo chegarasi (`mt5_max_risk_pct`) 3% da qoldirilgan
(kichik depozitda minimal lot sig'sin). Tushirish: `python scripts/risk_guard_settings.py max_risk 2`.

### 3.4 Yangiliklar (`news`)

`news.min_impact: medium` — 2–3 yulduzli (High + Medium) yangiliklar atrofida signal berilmaydi.
Sukut `high` (faqat 3 yulduz). Yangilik filtri AI dan oldin ishlaydi.

## 4. Kundalik foydalanish

1. **Ertalab:** Telegramda bot ishlayotganini tekshiring; `logs/` da `[SESSION]`, `[RISK]` qatorlari.
2. **Killzone boshlanganda** bot "London killzone boshlandi: savdodan oldin tekshiring" xabarini yuboradi:
   kayfiyat/FOMO, iqtisodiy kalendar, kunlik bias, likvidlik, premium/discount, risk. Savdodan oldin shuni o'qing
   (har zona uchun kuniga 1 marta, shanba-yakshanba yo'q).
3. **Signal kelganda:** "Asos" qatorida sabab teglari bo'ladi (masalan
   `SMC Setup (Q:82%) | OB .. | FVG .. | London killzone (11:30 UZT)`). `CHoCH (trendga qarshi, qisqa maqsad)` yozuvi bo'lsa — qarshi trend savdosi,
   maqsadlar qisqa.
4. **2 ta SL bo'lsa:** bot "🛑 Kunlik to'xtatgich" xabarini yuboradi (kuniga 1 marta) va yangi signal bermaydi. Kitob qoidasi: to'xtang,
   jurnalga sababini yozing, ertaga davom eting.
5. **MT5:** SL siz savdo ochilmaydi; spread, kunlik zarar va umumiy ochiq risk himoyalari avvalgidek ishlaydi.

## 5. Savdo jurnali

```
python scripts/export_journal.py                        # so'nggi 30 kun → logs/journal_YYYYMMDD.csv
python scripts/export_journal.py --days 90 --out jurnal.csv
```

CSV Excel/Google Sheets da ochiladi (UTF-8). Ustunlar: sana, soat (UZT), simvol, yo'nalish, kirish, SL, TP1,
sifat, asos, sessiya, natija, R, **Izoh**. "Izoh" bo'sh: har zarar sababini o'zingiz yozing (kitob talabi).
Skript oxirida killzone ichida va tashqarisida yutuq/zarar sonini chiqaradi: qaysi sessiyada yutqazayotganingizni ko'rasiz.

## 6. Bilim bazasi (RAG)

- Fayllar: `bilim_bazasi/*.txt`. Indeks: `python build_vectors.py` (Gemini kvotasi kerak).
- Tekshiruv: `python scripts/kb_tekshiruv.py` — kitob talablari kalit so'zlari matnda bormi.
- AI har signalda qisqa so'rov bilan qidiradi va kitob qoidalarini ro'yxat ko'rinishida oladi.
- Kitoblar mashina tarjimasi; AI javobi ularga tayanadi, lekin qaror qabul qilmaydi.

## 7. Muammolar

| Belgi | Sabab | Yechim |
|---|---|---|
| Signal deyarli yo'q | `session.mode: block` + killzone tashqarisi | `mode: warn` yoki `enabled: false`; zonalarni `killzones` bilan kengaytiring |
| "Kunlik to'xtatgich" xabari | Bugun 2 ta SL | Kitob qoidasi; o'zgartirish: `risk.max_daily_losses` |
| "Korrelyatsiya" bilan bloklandi | Bir tomonda ochiq bog'liq savdo | `correlation_mode: warn` yoki ochiq signal tugashini kuting |
| "Stop-Loss majburiy" | SL yo'q/0 | Signal manbasini tekshiring (webhook JSON da `sl`) |
| `ImportError` ishga tushganda | Zip to'liq nusxalanmagan | `python scripts/check_install.py` |
| Tokenlar | — | `.env` ni hech kimga bermang; logda token ko'rinmaydi |

## 8. Ortga qaytarish

Eski xatti-harakat: `smc.bos_fresh_only: false`, `smc.htf_alignment: off`, `session.enabled: false`,
`risk.max_daily_losses: 0`, `risk.correlation_mode: off`. Hamma yangi mantiq sozlamadan o'chiriladi;
fayllarni ortga qaytarish shart emas.

## 9. D2 to'lqini: limitlar, soya rejim, monitoring oynasi

### 9.1 Instrument limiti (bir simvolda nechta savdo)
Telegram -> MT5 menyusi -> **«📊 Instrument limiti: X ta»** -> `1 ta / 2 ta / 3 ta / Cheklovsiz`.
Terminaldan: `python scripts/risk_guard_settings.py max_pos_per_symbol 2` (0..20, 0 = cheklovsiz; sukut 1).
1-click ochish ham shu limitni tekshiradi (`check_duplicates=True`): limit to'lgan bo'lsa savdo ochilmaydi va sababi yoziladi.

### 9.2 Haftalik zarar va umumiy drawdown (kill-switch)
| Sozlama | Sukut | Buyruq | Ma'nosi |
|---|---|---|---|
| Kunlik | mavjud | `daily_dd 3` | Kunlik zarar % (avvalgidek) |
| Haftalik | 6.0 | `weekly_dd 6` | Dushanba 00:00 UTC dan beri zarar % ; yetsa yangi savdo yo'q, yangi haftada o'zi ochiladi |
| Umumiy | 12.0 | `total_dd 12` | Peak equity dan pasayish %; yetsa **qulf (latch)** — o'zi ochilmaydi |

Hammasi: `python scripts/risk_guard_settings.py <nom> <qiymat>`; `0` = o'chiq. Qulfni ochish (faqat sababini tahlil qilgach):
`python scripts/risk_guard_settings.py kill_reset`. Adminga ogohlantirish keladi: kunlik/umumiy — kuniga bir marta,
haftalik — haftasiga bir marta.

### 9.3 Soya rejim va R-statistika
Bot har bir signalni (AI tasdiqlagan ham, rad etgan ham) `data/shadow_journal.db` ga yozadi va 5 daqiqada bir natijani
tekshiradi (WIN = +R(TP1), LOSS = -1R, 72 soatda hal bo'lmasa EXPIRED). AI filtri foyda keltiryaptimi — shu jadvalda ko'rinadi:
APPROVE vs REJECT bo'yicha win-rate, o'rtacha R, kutilma (expectancy), profit factor, max drawdown (R), ketma-ket zarar, slippage.

Haftalik hisobot: `python scripts/weekly_report.py` (`--days 7 --out data/weekly_report.csv --no-print`). CSV Excel da ochiladi.
Hisobot kamida 20-30 ta hal bo'lgan signaldan keyin ma'noli bo'ladi: kamroq bo'lsa foizlarga ishonmang.

### 9.4 Monitoring oynasi (dashboard)
Brauzerda `http://<server>:<port>/` -> login (`DASHBOARD_PASSWORD`, `.env` da). Chapda instrumentlar, o'rtada oxirgi grafik va
SMC faktlari, AI sababi, «Analiz so'rash» tugmasi (so'rov Telegramga ham tushadi), tepada kunlik/haftalik/umumiy risk o'lchagichlari
va **PANIC** (ikki bosqich: birinchi bosish "TASDIQLANG", 5 soniyada ikkinchi bosish yuboradi). Grafiklar `static/charts/` da,
faqat login qilgan foydalanuvchiga ochiladi. Sahifa 5 soniyada yangilanadi (tab yashirin bo'lsa 30 s).

### 9.5 Ortga qaytarish
`mt5_max_pos_per_symbol 0`, `weekly_dd 0`, `total_dd 0` — yangi limitlar o'chadi. Soya jurnal savdoga ta'sir qilmaydi
(xato bo'lsa log yoziladi, bot ishlashda davom etadi).

### 9.6 Ikki MT5 hisobda avto-savdo
Avto-savdo (`mt5_auto_trade ON`) va 1-click har bir `auto_copy` yoqilgan hisobda ketma-ket ochadi. Har hisobga o'z kapitalidan lot
hisoblanadi (masalan 600$ -> 0.06, 1500$ -> 0.15); minimal lot riskka sig'masa o'sha hisobda savdo ochilmaydi, qolganlariga ta'sir qilmaydi.
Instrument limiti har hisobning O'Z pozitsiyalari bo'yicha tekshiriladi. Xabarda har hisob alohida qatorda ("hisob 1001", "hisob 1002").

Auto-BU/Partial hozircha faqat FAOL hisob bitimlari uchun ishlaydi. Bitimlar bazada hisob raqami bilan saqlanadi: hisobni
almashtirsangiz, avvalgi hisobning kuzatuvdagi bitimlari o'chmaydi va o'sha hisobga qaytganda
monitor ularni davom ettiradi. Eski bazangiz birinchi ishga tushishda o'zi yangilanadi (zaxira nusxa olib qo'ying: `logs/bot_data.db`).

## 10. D3 to'lqini: psixologiya himoyasi, Fibo maqsadlar, Osiyo sweep, haftalik byudjet, foyda ehtimoli

Namuna sozlamalar: `config/settings_wave_d3_snippet.yaml`. Hammasi ixtiyoriy; yozmasangiz sukut ishlaydi.
Nima qo'shilgani va qaysi funksiya qaysi faylda: `PATCH_NOTES.md` boshi va `D3_FUNKSIYALAR.md`.

### 10.1 Psixologiya himoyasi (`risk.psychology`)

Signal tekshiruv tartibi: yangilik -> sessiya/kunlik SL/korrelyatsiya -> **psixologiya** -> takror to'xtatish -> AI.

| Kalit | Sukut | Ma'no |
|---|---|---|
| `mode` | `warn` | `off` = o'chiq; `warn` = signal o'tadi, "Asos" qatoriga `⚠ ...` belgisi; `block` = signal to'xtatiladi (Telegramga kuniga 1 xabar) |
| `max_consecutive_losses` | `2` | Oxirgi yopilgan signallar ketma-ket shuncha zarar bo'lsa qoida ishga tushadi (`0` = o'chiq) |
| `streak_window_hours` | `12` | Seriya shu soatdan keyin o'zi nollanadi: ertasiga bot qulflangan qolmaydi |
| `max_daily_trades` | `6` | Bugun (UTC) shuncha signal berilgan bo'lsa overtrading (`0` = o'chiq) |
| `max_chase_atr` | `1.5` | Narx Fibo kirish zonasidan (oxirgi 100 sham diapazoni) shuncha ATR dan uzoqlashgan bo'lsa FOMO (`0` = o'chiq) |

Misol belgilar: `⚠ 2 ta zarar ketma-ket`, `⚠ Overtrading 6/6`, `⚠ FOMO 2.2 ATR`. Avval `warn` bilan 1-2 hafta kuzating,
belgilar foydali bo'lsa `block` ga o'ting. Zarar seriyasi signal vaqti bo'yicha sanaladi (PENDING va SKIP hisobga kirmaydi).

### 10.2 Fibo maqsadlar (`smc.tp_mode`)

`tp_mode: fibo` bo'lsa TP1 = 1.272, TP2 = 1.618 (oxirgi 100 sham diapazonidan), TP3 = max(RR TP3, TP2 + (TP2 - TP1)).
Faqat TP1 kamida 1R va TP2 `fibo_tp_max_rr` (6) R dan uzoq bo'lmaganda; aks holda avtomatik `rr` (tp1/2/3_mult) ga qaytadi.
Trendga qarshi (CHoCH) savdoda doim qisqa RR maqsadlar. Tekshiruv: signal xabarida TP1/TP2 ni `rr` bilan solishtiring.
Halol eslatma: Fibo TP kattaroq maqsad beradi, lekin urilish ehtimolini kamaytiradi; foydaliligi backtestda tasdiqlanmagan.

### 10.3 Osiyo sweep (`smc.asian_sweep: true`)

Oxirgi sham kunining HAQIQIY Osiyo diapazoni (00:00-05:00 UTC = 05:00-10:00 UZT) high/low idan o'tib, diapazon ichida yopilsa
(Judas Swing) qo'shimcha trigger bo'ladi: yuqori olinsa SELL, past olinsa BUY. "Asos" da `Osiyo sweep (Judas Swing)` belgisi.
Sifat chegarasi (`min_quality`) baribir qo'llanadi. Osiyo oynasining O'ZIDA bu trigger ishlamaydi (diapazon hali shakllanmagan).
Indeks vaqt turida bo'lmasa (RangeIndex) eski "oxirgi 20 sham" varianti ishlatiladi.

### 10.4 Sessiya bonusi (`smc.session_bonus: true`)

London (07-10 UTC) va NY (12-15 UTC) killzone da +10, NY Lunch (16-18 UTC) da -5 sifat balli (0..100 ga cheklangan). DIQQAT: London
oynasi sizning `session.*` filtringizdagidan (10-14 UZT = 05-09 UTC) farq qiladi. Filtringiz yoqiq bo'lsa, bonusni yoqmang.

### 10.5 Haftalik byudjetni savdo OLDIDAN tekshirish (MT5)

Avval haftalik limit (6%) faqat YETGANDAN keyin to'xtatardi. Endi `open_trade` shu hafta zarari (yopilgan + suzuvchi) va yangi savdo SL
dagi zararini qo'shib tekshiradi: limitdan oshadigan bo'lsa savdo ochilmaydi, xabar: "Haftalik zarar byudjeti yetmaydi: ... qolgan byudjet $X".
Foyda byudjetni oshirmaydi. Boshqarish: `python scripts/risk_guard_settings.py weekly_dd 6` (0 = o'chiq),
`precheck 0` (kunlik va haftalik oldindan tekshiruv o'chadi).

### 10.6 Foyda ehtimoli

```
python scripts/profit_probability.py                          # soya jurnali, AI tasdiqlagan (APPROVE) signallar
python scripts/profit_probability.py --verdict ALL --days 60 --trades 200 --risk-pct 1
python scripts/profit_probability.py --scenario --rr 1.5      # ma'lumotsiz: win-rate bo'yicha formula jadvali
```

Hisobot nimani aytadi: win-rate va 95% oralig'i; zararsizlik win-rate (RR 1.5 uchun 40%); kutilma (R / savdo); "haqiqiy kutilma > 0"
bo'lish ehtimoli (bootstrap); keyingi N savdoda foyda ehtimoli (binomial va pessimistik); Monte-Karlo: foyda ehtimoli, drawdown limitiga
(12%) yetish ehtimoli, daromad medianasi va 5%..95% oralig'i. `--cost-r` (sukut 0.05R) har savdodan ayiriladi: spred + komissiya + slippage.
**Daraja**: `yetarli emas` (30 tadan kam yopilgan signal), `past` (<60%), `o'rta` (60-90%), `yuqori` (>=90%) — "haqiqiy kutilma > 0" ehtimoliga qarab.
Bu o'tmish natijasidan olingan baho; bozor o'zgarsa u ham o'zgaradi. Kafolat emas.

### 10.7 Dasturchi uchun (Python)

```python
from utils.psychology_guard import check_trading_psychology, psychology_settings
from utils.smc_sessions import get_session_info, current_session, detect_asian_range_sweep
from utils.smc_fibo_patterns import detect_engulfing, detect_order_blocks, calc_fibo_engulfing_levels
from utils import profit_probability as pp
pp.prob_profit(100, 0.45, 1.5)             # 100 savdodan keyin jami R > 0 ehtimoli
pp.assess(journal.closed_r_values("APPROVE"), n_future=100, risk_pct=1.0)
```

### 10.8 Ortga qaytarish

`risk.psychology.mode: off`; `smc.tp_mode: rr`, `smc.asian_sweep: false`, `smc.session_bonus: false` (sukut); haftalik oldindan
tekshiruv: `weekly_dd 0` yoki `precheck 0`. Fayllarni ortga qaytarish shart emas.


## 11. D4 to'lqini: Telegram limit tugmalari, kill-switch xabari, JSONL jurnal, /api/chart

Hammasi ixtiyoriy va oldingi sozlamalarga tegmaydi (qiymatlar o'sha bazadagi `mt5_weekly_dd_pct`, `mt5_total_dd_pct`, `mt5_max_pos_per_symbol`).

### 11.1 Haftalik Limit va Umumiy DD tugmalari (Telegram)
Telegram -> MT5 menyusi. Status qatorida: `📆 Haftalik Limit: -6.0% | 🛡 Umumiy DD: -12.0%`. Ikki yangi tugma:
- **«📆 Haftalik Limit (x%)»** -> `🛡 6%`, `⚖️ 10%`, `🔥 15%`, `🔴 O'chirish (0%)`.
- **«🛡 Umumiy DD (y%)»** -> `🛡 10%`, `⚖️ 12%`, `🔥 20%`, `🔴 O'chirish (0%)`.

Faqat admin o'zgartira oladi. Qiymat terminaldagi `risk_guard_settings.py` bilan bir xil tekshiruvdan o'tadi (noto'g'ri qiymat: "❌ ..."
xabari, hech narsa yozilmaydi). Tanlagach tasdiq xabari keladi va menyu yangilanadi.
**Risk Status** endi uch qator ko'rsatadi: kunlik, haftalik, umumiy (limit bilan). Kill-switch faol bo'lsa `🚨 DIQQAT! Kill-switch faol` chiqadi.

### 11.2 `max_pos` qisqa nomi
`python scripts/risk_guard_settings.py max_pos 2` = `max_pos_per_symbol 2` (0..20, 0 = cheklovsiz). Ro'yxat/ko'rinishda nom o'zgarmaydi.

### 11.3 Kill-switch ogohlantirishi (to'g'ridan-to'g'ri)
Kunlik / haftalik / umumiy limit ishga tushganda admin Telegramda xabar oladi. Xabar bir davr uchun bir marta keladi (kunlik/umumiy: kuniga,
haftalik: haftasiga). Telegramga yuborib bo'lmasa xabar yo'qolmaydi: navbatda turadi va bot sikli uni keyin yuboradi.

### 11.4 JSONL soya jurnali va R-hisobot (v27.6 formati)
Asosiy jurnal avvalgidek SQLite (`data/shadow_journal.db`). v27.6 formatidagi JSONL fayl (`data/shadow_journal.jsonl`) bilan ishlash uchun:
```
python scripts/weekly_report.py --journal data/shadow_journal.jsonl --csv data/weekly_report.csv
```
Chiqish: `=== HAFTALIK SOYA REJIMI HISOBOTI (R-BIRLIKDA) ===` va ALL / APPROVE / REJECT qatorlari (Signallar, Yopiq, WinRate, AvgR,
Expectancy, PF, MaxDD, Streak). Fayl yo'q bo'lsa hisobot bo'sh (xato emas). `--journal` rejimida `--days` filtri yo'q: hamma yozuv sanaladi.
SQLite hisobot avvalgidek: `python scripts/weekly_report.py --days 7 --csv hisobot.csv` (`--csv` = `--out`).

### 11.5 Monitoring oynasi: `/api/chart/<simvol>` va «Analiz so'rash»
Grafik endi `/api/chart/XAU_USD?t=<vaqt>` orqali ham beriladi (faqat login qilgan foydalanuvchiga; belgi ro'yxatiga mos bo'lmagan nom 400, grafik
yo'q bo'lsa 404). Dashboarddan «Analiz so'rash» bosilganda natija (matn + grafik) Telegramga ketadi VA kuzatuvdagi simvol kartasida yangilanadi.
Faqat `technical`, `scalping`, `fundamental` turlari kartani yangilaydi; chat/mentor javobi va xato matni ("❌") kartani o'zgartirmaydi.
Kartada AI hukmi (`APPROVE` / `REJECT` / `NO_AI` / `PENDING`) ham ko'rinadi. Signal grafigi AI yoqiq yoki o'chiq bo'lishidan qat'i nazar chiziladi (D4.2); buning uchun `mplfinance` o'rnatilgan bo'lishi kerak (`pip install mplfinance`).

### 11.6 Dasturchi uchun (Python)
```python
from utils import risk_guard
risk_guard.weekly_loss_check(-30.0, 1000.0, 6.0, new_risk_usd=20.0)   # (ok, qolgan_usd, matn)
risk_guard.total_drawdown_check(1000.0, 880.0, 12.0)                  # (ok, dd_pct, matn)
risk_guard.weekly_loss_status(closed, floating, base, 6.0)            # D2 mantiqi: hisob holati
from utils import shadow_jsonl as sjl
e = sjl.record_signal("XAU/USD", "BUY", "15m", 2000, 1990, 2020, ai_verdict="APPROVE")
sjl.update_entry_outcome(e["id"], "WIN", exit_price=2020)
sjl.summarize_journal(sjl.load_entries())["APPROVE"]["expectancy_r"]
mt5_client.set_kill_switch_notifier(lambda text: True)                # True/None = yetkazildi, False = navbatga
```

### 11.7 Ortga qaytarish
Tugmalarni ishlatmaslik yetarli. `weekly_dd 0` / `total_dd 0` limitlarni o'chiradi. `mplfinance` o'rnatilmagan bo'lsa grafik bo'sh bo'ladi
(signal ishlaydi). Eski nom bilan `risk_guard.weekly_loss_check` ni 4 argument tartibida (`closed, floating, base, limit`) chaqirgan o'z kodingiz
bo'lsa, `weekly_loss_status` ga o'tkazing.
