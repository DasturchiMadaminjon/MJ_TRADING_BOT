# Titan V27.3 — Mukammal SMC Bot Yo'riqnomasi

## 1. Botning asosiy xususiyatlari
1. **SMC Darslik Yadro (Marcos Leitao + Fibo+Engulfing):**
   - **Sessiya va Killzone:** Asian Range (`00:00–05:00 UTC`), London Killzone (`07:00–10:00 UTC`), New York Killzone (`12:00–15:00 UTC`), Asian High/Low Judas Swing sweep aniqlash va NY Lunch (`16:00–18:00 UTC`) past likvidlik ogohlantirishi.
   - **Struktura va Kirish Tasdig'i:** BOS (trend davomi), CHoCH (trend burilishi), Liquidity Sweep (soya bilan tozalash), Order Block (OB), unmitigated FVG va Bullish/Bearish Engulfing shamlari.
   - **Fibonachchi:** Premium/Discount (`50%` muvozanat), OTE (`0.382–0.786`) kirish zonasi hamda `1.272` (`TP1`) va `1.618` (`TP2`) kengayish maqsadlari.
2. **Risk va Psixologiya Himoyasi:**
   - Har bir savdo uchun 1%–1.5% (maks. 2%) risk, kunlik zarar byudjeti (`day_budget_check`) va ochiq pozitsiyalar jami riski (`total_risk_check`).
   - Ketma-ket 2 ta zarar (`loss_streak >= 2`) da yangi signalni avtomatik bloklash (`utils/psychology_guard.py`), FOMO (kechikib quvish) va kunlik ortiqcha savdo (`overtrading`) cheklovi.
3. **Bilim Bazasi (RAG) va AI Tahlil:**
   - `bilim_bazasi/` papkasida 4 ta tozalangan manba (`00_SMC_atamalar_xaritasi.txt`, `01_SMC_darslik_Marcos_Leitao.txt`, `02_Simple_Trading_Book_kripto_asoslar.txt`, `03_Fibo_Engulfing_strategiyasi.txt`) mavjud.
4. **Telegram, Yangiliklar va MT5:**
   - ForexFactory High Impact yangiliklar ogohlantirishi (UZT vaqti + ta'sir qiladigan juftliklar), dinamik obuna tizimi, MT5 dollar-asosli TP/SL va `SignalGate` dublikat himoyasi.

## 2. O'rnatish tartibi
1. Botni to'xtating (`bot_stop_bg.bat`) va mavjud `.env`, `config/settings.yaml`, `logs/`, `data/` papkalarini saqlab qoling.
2. `titan_full_v27.2/` ichidagi barcha fayllarni (jumladan `bilim_bazasi/` ni) loyiha ildiziga nusxalang.
3. Agar `bilim_bazasi/` da eski rasm-PDF yoki `_OCR.txt` fayllar bo'lsa, ularni o'chiring (aks holda RAG ikki marta indekslaydi).
4. Vektor bazani yangilang: `.venv_311\Scripts\python.exe build_vectors.py`
5. Tizimni tekshiring: `.venv_311\Scripts\python.exe scripts\check_install.py`
6. Testlarni tekshiring: `.venv_311\Scripts\python.exe -m unittest tests\test_smc_books_compliance.py`
7. Botni ishga tushiring: `bot_start.bat`

## 3. Foydalanish tartibi
- **Skaner va Signallar:** Bot har ~3 daqiqada bozorni skanerlaydi, Killzone va MTF (HTF+LTF) shartlari mos kelganda `SignalGate` orqali bir marta sifatli signal yuboradi.
- **Psixologik tanaffus:** Agar ketma-ket 2 ta zarar qayd etilsa (`loss_streak >= 2`), bot yangi signal bermaydi — bu Marcos Leitao darsligining 12–13-bob qoidasidir.
- **Yangiliklar va Risk:** Muhim USD/EUR yangiliklaridan oldin `news.py` ogohlantirish yuboradi; yangi bitim ochmaslik yoki SL ni Breakeven ga ko'tarish tavsiya etiladi.
