# Titan V27.2 — to'liq paket (signal_fix + A + B + C + D)

Qo'yish tartibi MUHIM EMAS: bu paketda hamma fayl oxirgi versiyada.

1. Botni to'xtating: `bot_stop_bg.bat`
2. Loyiha papkangizni zaxiralang (ayniqsa `bot.py`, `utils/telegram.py`, `utils/mt5_client.py`,
   `utils/database.py` ni o'zingiz qo'lda tahrirlagan bo'lsangiz).
3. Shu zip ichidagi `titan_full_v27.2` papkasi ICHIDAGI hamma narsani loyiha ildiziga nusxalang
   (mavjud fayllar ustidan yoziladi). `.env`, `config/settings.yaml`, `watchdog.py`, `logs/`, `data/`,
   `bilim_bazasi/` ga tegilmaydi.
4. Tekshiring:  `.venv_311\Scripts\python.exe scripts\check_install.py`
   - `XATO` yo'q bo'lsa -> `bot.bat` yoki `bot_start.bat`.
   - `XATO` chiqsa: har bir qatordagi "Tuzatish" ni bajaring.
5. Baribir ishlamasa: `bot.bat` ni oddiy `cmd` oynasida yuriting (oyna yopilmasin) va oxirgi
   20-30 qator xatoni yuboring. `.env` va tokenni yubormang.

Paketda YO'Q (o'zingizniki): core/manager.py, utils/analytics.py, utils/chart_generator.py,
utils/lot_sizing.py, utils/mt5_stats.py, utils/price_fetcher.py, utils/web_search.py,
watchdog.py, config/settings.yaml, .env, bilim_bazasi/*_OCR.txt (B to'lqinidagilar o'zgarishsiz qoladi).

D to'lqini (kitob qoidalari): AVVAL `PATCH_NOTES.md` boshidagi "Xatti-harakat o'zgarishlari" jadvalini o'qing:
sizning `session.enabled: true` kalitingiz endi ishlaydi va killzone tashqarisidagi signallarni to'xtatadi.
Yo'riqnoma: `YORIQNOMA.md`. Talablar hisoboti: `TALABLAR_HISOBOT.md`.

D2 to'lqini (2026-12-13): shu zip faqat o'zgargan/yangi fayllarni o'z ichiga oladi — `titan_full_v27.2` papkasi ichidagini
loyiha ildiziga nusxalang. `templates/index.html` sizning eskisini almashtiradi (zaxiralang). `.env` da `DASHBOARD_PASSWORD`
bo'lishi shart. Yangi limitlar sukut bo'yicha YOQILGAN (instrument 1, haftalik 6%, umumiy 12%): ishga tushirishdan oldin
`PATCH_NOTES.md` boshidagi jadvalni o'qing. Yo'riqnoma: `YORIQNOMA.md` 9-bo'lim. Test: `python -m unittest discover -s tests`.

D3 to'lqini (2026-12-13): shu zip KUMULYATIV (31 fayl: D2 + D3). `titan_full_v27.2` papkasi ichidagini loyiha ildiziga nusxalang;
D2 ni alohida qo'yish shart emas. `bot.py`, `core/indicator.py`, `utils/mt5_client.py`, `utils/risk_guard.py`, `utils/shadow_journal.py`
o'zgardi (o'zingiz tahrirlagan bo'lsangiz zaxiralang; `mt5_client.py` satr oxiri CRLF saqlangan). Yangi: `utils/psychology_guard.py`,
`utils/smc_fibo_patterns.py`, `utils/smc_sessions.py`, `utils/profit_probability.py`, `scripts/profit_probability.py`. Sukut xatti-harakat deyarli
o'zgarmaydi: faqat psixologiya `warn` (belgi qo'shadi) va MT5 haftalik byudjet oldindan tekshiruvi yoniq. Batafsil: `PATCH_NOTES.md` boshi,
`YORIQNOMA.md` 10-bo'lim, `D3_FUNKSIYALAR.md`. Test: `python -m unittest discover -s tests`.

D4 to'lqini (2026-12-13): shu zip KUMULYATIV (D2 + D3 + D4). `titan_full_v27.2` papkasi ichidagini loyiha ildiziga nusxalang; oldingi to'lqinlarni
alohida qo'yish shart emas. D4 da o'zgargan: `bot.py`, `core/indicator.py`, `templates/index.html`, `utils/telegram.py`, `utils/mt5_client.py`,
`utils/risk_guard.py`, `utils/risk_settings.py`, `utils/dashboard.py`, `utils/chart_store.py`, `utils/shadow_journal.py`, `scripts/weekly_report.py`
(o'zingiz tahrirlagan bo'lsangiz zaxiralang; `telegram.py` va `mt5_client.py` satr oxiri CRLF saqlangan). Yangi: `utils/shadow_jsonl.py`.
Kutubxona qo'shilmaydi. Sukut xatti-harakat o'zgarmaydi; yagona shartnoma o'zgarishi: `risk_guard.weekly_loss_check` / `total_drawdown_check`
v27.6 imzosida, eski mantiq `*_status` nomida (faqat o'z kodingiz ularni chaqirsa ahamiyatli). Batafsil: `PATCH_NOTES.md` boshi, `YORIQNOMA.md` 11-bo'lim,
`D4_FUNKSIYALAR.md`. Test: `python -m unittest discover -s tests -t .` va `pytest tests/`.

D4.3 (kutubxonalar ro'yxati): yangi paket o'rnatganingizdan keyin `requirements.txt` ni qo'lda yozmang:
`.venv_311\Scripts\python.exe scripts\update_requirements.py` (reja) va `... --write` (yozish). Loyiha importlarini
topib, o'rnatilgan versiyalarni `paket==versiya` qilib yozadi; qator o'chirmaydi, eski nusxani `requirements.txt.bak` ga saqlaydi.
Biror paketga tegmaslik uchun: `... scripts\update_requirements.py --exclude ccxt --write`.
Grafik uchun: `.venv_311\Scripts\python.exe -m pip install mplfinance`.
