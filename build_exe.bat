@echo off
rem AI Gateway ni bitta .exe ga yig'ish (PyInstaller). Natija: ai_gateway.exe shu papkaga qo'yiladi.
rem .env faylingiz shu papkada qoladi (exe uni o'zi turgan papkadan o'qiydi). .env HECH QAYERGA nusxalanmaydi.
title AI Gateway: EXE yig'ish
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

echo [1/3] PyInstaller o'rnatilmoqda...
"%PY%" -m pip install --quiet pyinstaller
if errorlevel 1 goto :fail

echo [2/3] ai_gateway.exe yig'ilmoqda (1-2 daqiqa)...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --name ai_gateway --collect-submodules uvicorn ai_gateway.py
if errorlevel 1 goto :fail

echo [3/3] exe shu papkaga ko'chirilmoqda...
move /y "dist\ai_gateway.exe" "ai_gateway.exe" >nul
if errorlevel 1 goto :busy

echo.
echo TAYYOR: ai_gateway.exe (ikki marta bosing yoki PowerShell da .\ai_gateway.exe)
echo .env va trade_ai_logs.jsonl shu papkada turadi. ai_gateway.py o'zgarsa, shu faylni qayta ishga tushiring.
pause
exit /b 0

:busy
echo.
echo XATO: ai_gateway.exe band (gateway hozir ishlayapti). Avval uni yoping, keyin qayta urinib ko'ring.
echo Yangi fayl shu yerda turibdi: dist\ai_gateway.exe
pause
exit /b 1

:fail
echo.
echo XATO: yig'ish muvaffaqiyatsiz. Yuqoridagi xabarni o'qing.
pause
exit /b 1
