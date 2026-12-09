# 📱 MJ_TRADING — Android APK Yig'ish va Mavjud APK'ni Tahrirlash Yo'riqnomasi

## 1. Tayyorlangan Mobil Ilovalar (Desktop `.exe` larning Android Klonlari)

- **`mj_client_mobile.py`** (`MJ_TRADING`) — Mijoz ilovasi: Qurilma ID (`MJ-XXXXXXXXXX`), litsenziya aktivatsiyasi, Obuna Botiga 1-bosishda o'tish (`?start=MACHINE_ID`), tariflar va chek skrinshotini yuklash, shaxsiy Gemini/Claude/Telegram kalitlarini saqlash.
- **`mj_admin_mobile.py`** (`MJ_TRADING Admin`) — Admin paneli: to'lov cheklarini tasdiqlash/rad etish, litsenziyalarni boshqarish/bekor qilish, narx va bot sozlamalarini tahrirlash.
- **Logotip:** Ikkala ilova ham `mj_logo_512.png` logotipi bilan yig'iladi (`buildozer_client.spec` va `buildozer_admin.spec`).

### Windows'da Avval Sinab Ko'rish
```powershell
.\.venv_311\Scripts\python.exe -m pip install kivy requests
.\.venv_311\Scripts\python.exe mj_client_mobile.py
.\.venv_311\Scripts\python.exe mj_admin_mobile.py
```

---

## 2. Yangi `.apk` Fayllarni Yig'ish (WSL2 / Ubuntu / Linux)

Buildozer faqat Linux (yoki Windows'dagi WSL2 Ubuntu) da ishlaydi:

```bash
# 1. Tizim paketlari va Buildozer o'rnatish
sudo apt update && sudo apt install -y git zip unzip openjdk-17-jdk python3-pip autoconf libtool pkg-config zlib1g-dev libncurses5-dev cmake libffi-dev libssl-dev
pip install --upgrade buildozer cython

# 2. Mijoz APK yig'ish
cp buildozer_client.spec buildozer.spec
buildozer -v android debug
# Tayyor fayl: bin/mjtradingclient-1.0.0-arm64-v8a_armeabi-v7a-debug.apk

# 3. Admin APK yig'ish
cp buildozer_admin.spec buildozer.spec
buildozer -v android debug
# Tayyor fayl: bin/mjtradingadmin-1.0.0-arm64-v8a_armeabi-v7a-debug.apk
```

---

## 3. Mavjud Tayyor `.apk` Faylni Tahrirlash Yo'riqnomasi

Agar qo'lingizda allaqachon yasalgan tayyor `.apk` fayl bo'lsa (masalan, `MJ_TRADING.apk`), uning ichidagi matn, domen URL, ilova nomi yoki logotipini quyidagicha tahrirlashingiz mumkin:

1. **APK'ni ochish (`apktool`):**
   ```powershell
   apktool d MJ_TRADING.apk -o apk_ochilgan
   ```
2. **Nima tahrirlanadi (`apk_ochilgan\` ichida):**
   - **Ilova nomi:** `res\values\strings.xml` ichidagi `<string name="app_name">...</string>`.
   - **Logotip (ikonka):** `res\mipmap-*\ic_launcher.png` fayllarini `mj_logo_512.png` ga moslab almashtirish.
   - **Paket nomi / Versiya:** `AndroidManifest.xml` va `apktool.yml`.
   - **Python kodi (agar Kivy/Buildozer APK bo'lsa):** `assets\private.tar` (yoki `lib\`) ichidagi `.pyc`/`.py` fayllarni manba kod (`mj_client_mobile.py`) dan yangilab qayta Buildozer bilan yig'ish ancha toza va xavfsizroq.
3. **Qayta yig'ish va imzolash (aks holda Android o'rnatmaydi!):**
   ```powershell
   apktool b apk_ochilgan -o MJ_TRADING_new.apk
   zipalign -v -p 4 MJ_TRADING_new.apk MJ_TRADING_aligned.apk
   keytool -genkey -v -keystore mj.keystore -alias mjkey -keyalg RSA -keysize 2048 -validity 10000
   apksigner sign --ks mj.keystore --out MJ_TRADING_tayyor.apk MJ_TRADING_aligned.apk
   ```
