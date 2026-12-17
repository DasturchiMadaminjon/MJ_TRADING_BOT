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
