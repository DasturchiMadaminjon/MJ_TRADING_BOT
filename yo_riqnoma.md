# MJ_TRADING_BOT — Foydalanish va O'rnatish Yo'riqnomasi

## 1. Botni Ishga Tushirish (Windows)

1. Kompyuterda **XMGlobal MT5** terminalini oching va hisobingizga kiring.
2. MT5 da `Tools → Options → Expert Advisors → Allow Algorithmic Trading` bandini yoqing.
3. Loyiha papkasida PowerShell ochib ishga tushiring:
   ```powershell
   .\bot.bat
   ```
   24/7 avtomatik qayta yuklash rejimi uchun:
   ```powershell
   .\bot.bat watchdog
   ```

## 2. Telegram'da MT5 Hisobga Ulanish va Robotlar

1. Telegram botda **⚙️ Sozlamalar → 🔌 Hisobga Ulanish** ni bosing.
2. **🔑 Login / Parol / Server** tugmasini bosib, 3 ta ma'lumotni kiriting (masalan: `337358492`, trader parol, `XMGlobal-MT5 9`).
3. Shu menyudan **🤖 Avto-Savdo**, **📉 Kunlik Limit (%)**, **📏 Spread Limiti (pip)**, **📋 Umumiy Holat** va **📊 Ochiq Bitimlar** ni boshqarishingiz mumkin.
4. **`.py` / `.ex5` / `.mq5` robotlar**: yuklangandan so'ng har biri alohida `Magic Number` (`273001+`) bilan ishlaydi va **🤖 Robotlar** menyusidan 7 kunlik statistika, pauza/faollashtirish hamda pozitsiyalarni yopish mumkin.

## 3. Yopiq Telegram Kanal Analizi (`📡 Kanal Analizi`)

1. Asosiy menyudan **📡 Kanal Analizi** → **🔑 .env Sozlash** orqali `my.telegram.org` dan olingan `TG_API_ID` va `TG_API_HASH` ni kiriting.
2. **🔍 Kanalni Analiz Qilish** tugmasi orqali `@username`, `t.me/+...` havolasi yoki kanal nomini yuborib, Telethon orqali tahlil oling (shuningdek `result.json` faylini ham yuklashingiz mumkin).

## 4. Obuna & Litsenziya Serveri va Ilovalar

- **Serverni ishga tushirish**:
  ```powershell
  .\.venv_311\Scripts\python.exe license_server.py
  ```
- **Mobil Admin / Mijoz ilovasini Windows'da ochish**:
  ```powershell
  .\.venv_311\Scripts\python.exe mj_admin_mobile.py
  .\.venv_311\Scripts\python.exe mj_client_mobile.py
  ```
- `Ro'yxatni Tozalash` va `Bekor Qilish (O'chirish)` tugmalari litsenziya va rad etilgan to'lovlarni bazadan butunlay o'chiradi.

## 5. Desktop `.exe` va Android `.apk` Yig'ish

- **Windows `.exe` (`--onedir` rejimi DLL xatolarini oldini oladi)**:
  ```powershell
  .\.venv_311\Scripts\python.exe -m PyInstaller --onedir --windowed --icon=mj_logo.ico --name=MJ_TRADING mj_trading_client.py
  .\.venv_311\Scripts\python.exe -m PyInstaller --onedir --windowed --icon=mj_logo.ico --name=MJ_TRADING_Admin mj_trading_admin.py
  ```
- **Android `.apk` (WSL2 Ubuntu + Buildozer)**:
  ```bash
  cp mj_client_mobile.py main.py && cp buildozer_client_spec.txt buildozer.spec && ~/.local/bin/buildozer -v android debug
  cp mj_admin_mobile.py main.py && cp buildozer_admin_spec.txt buildozer.spec && ~/.local/bin/buildozer -v android debug
  ```

## 6. GitHub'ga Xavfsiz Yuklash

`.gitignore` loyiha ildizida turganini va maxfiy fayllar (`.env`, `*.db`, `*.session`, `payments/`, `mj_*_config.json`, `titan-master-token.txt`) chiqmasligini tekshiring:

```powershell
Copy-Item gitignore.txt .gitignore -Force
git status
git add .
git commit -m "Update MJ_TRADING_BOT"
git push -u origin main
```
