# MJ_TRADING_BOT — Tizim Arxitekturasi

## Papkalar va Modullar Tuzilishi

```text
MJ_TRADING_BOT/
├── bot.py                        # Asosiy ishga tushirish dvigateli (skaner, AI, menyu)
├── bot.bat                       # Windows tezkor boshqaruv (.venv_311, watchdog, stop)
├── watchdog.py                   # 24/7 kuzatuvchi (crash/freeze bo'lsa qayta yoqadi)
├── license_server.py             # FastAPI (8090) + SQLite + Telegram Obuna Boti polleri
├── mj_trading_admin.py           # Desktop Admin Panel (Tkinter)
├── mj_trading_client.py          # Desktop Mijoz Ilovasi (Tkinter)
├── mj_admin_mobile.py            # Mobil Admin Panel (Kivy / Android APK)
├── mj_client_mobile.py           # Mobil Mijoz Ilovasi (Kivy / Android APK)
├── buildozer_admin_spec.txt      # Admin APK Buildozer konfiguratsiyasi
├── buildozer_client_spec.txt     # Mijoz APK Buildozer konfiguratsiyasi
├── core/
│   ├── manager.py                # TradeManager (dedup, real MT5 lot, 1-click/avto savdo)
│   ├── watcher.py                # Bozor va signal kuzatuvchisi
│   └── indicator.py              # SMC indikator hisob-kitoblari (BOS, FVG, OB)
├── utils/
│   ├── telegram.py               # TelegramNotifier (menyular, FSM, MT5/EA boshqaruvi)
│   ├── mt5_client.py             # MetaTrader 5 API (ulanish, spread, DD guard, BU, Magic)
│   ├── robot_manager.py          # .ex5 / .mq5 / .py robotlarni yuklash va boshqarish
│   ├── web_search.py             # CBU.uz kurslar, wttr.in ob-havo, DuckDuckGo qidiruv
│   ├── tg_channel_reader.py      # Telethon yopiq kanal o'quvchi va analizator
│   └── database.py               # SQLite baza (signals, users, stats, mt5_trades, robots)
├── config/
│   └── settings.yaml             # Juftliklar, taymfreym va strategiya sozlamalari
└── logs/
    ├── bot_data.db               # Asosiy bot SQLite bazasi (GitHub'ga kirmaydi)
    └── license_server.db         # Obuna va litsenziya bazasi (GitHub'ga kirmaydi)
```

## Ma'lumotlar Oqimi

1. **Signal va MT5 Oqimi**: `watcher.py` SMC setup topadi → `core/manager.py` MT5 real balansidan lot hisoblaydi → `Avto-Savdo` yoqilgan bo'lsa `MT5Client.open_trade()` ishlaydi → Adminga boshqaruv tugmalari, `ACTIVE` foydalanuvchilarga toza signal (`📢 Signallarni Tarqatish`) yuboriladi.
2. **Pozitsiya Himoyasi**: `TelegramNotifier._mt5_monitor_loop()` har 8 soniyada `MT5Client.process_breakeven_and_partial()` ni ishlatadi (TP1 da 50% yopish + Entry ga Breakeven).
3. **Robotlar Izolyatsiyasi**: Har bir `MT5_EA` yoki `PYTHON` robot alohida `Magic Number` (`273001+`) bilan ishlaydi va `utils/telegram.py` orqali statistikasi/pauzasi boshqariladi.
4. **Obuna va Litsenziya**: `license_server.py` HMAC-SHA256 imzoli kalitlar (`MJ-XXXX-XXXX-CCCC`) yaratadi, rad etilgan to'lovlar va bekor qilingan (`REVOKED`) kalitlarni bazadan butunlay o'chiradi hamda `tg_users` orqali mijozga Telegram'da kalit yuboradi.