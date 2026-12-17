# Titan V27.2 — to'liq paket (signal_fix + A + B + C)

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
