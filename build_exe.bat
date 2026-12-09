@echo off

setlocal EnableExtensions

title MJ_TRADING - Ikkala EXE ni Yig'ish

chcp 65001 >nul



set "ROOT=%~dp0"

set "PY=%ROOT%.venv_311\Scripts\python.exe"

if not exist "%PY%" set "PY=%ROOT%.venv\Scripts\python.exe"

if not exist "%PY%" set "PY=python"



pushd "%ROOT%"



if not exist "mj_trading_client.py" (

    echo [XATO] mj_trading_client.py topilmadi!

    pause

    exit /b 2

)

if not exist "mj_trading_admin.py" (

    echo [XATO] mj_trading_admin.py topilmadi!

    pause

    exit /b 2

)



echo [1/4] PyInstaller va kerakli paketlar tekshirilmoqda...

"%PY%" -m pip install -q -U pyinstaller pillow requests



set "ICON_ARG="

if exist "mj_logo.ico" (

    set "ICON_ARG=--icon=mj_logo.ico"

    echo [INFO] Logotip topildi: mj_logo.ico

) else if exist "mj_logo_512.png" (

    echo [INFO] mj_logo_512.png dan mj_logo.ico yaratilmoqda...

    "%PY%" -c "from PIL import Image; Image.open('mj_logo_512.png').save('mj_logo.ico')"

    if exist "mj_logo.ico" set "ICON_ARG=--icon=mj_logo.ico"

) else (

    echo [INFO] Logotip topilmadi, standart ikona bilan yig'iladi.

)



echo.

echo [2/4] MJ_TRADING.exe (Mijoz) yig'ilmoqda...

"%PY%" -m PyInstaller --noconfirm --onedir --windowed %ICON_ARG% --name=MJ_TRADING mj_trading_client.py

if errorlevel 1 (

    echo [XATO] MJ_TRADING.exe yig'ishda xatolik!

    pause

    exit /b 1

)



echo.

echo [3/4] MJ_TRADING_Admin.exe (Admin Panel) yig'ilmoqda...

"%PY%" -m PyInstaller --noconfirm --onedir --windowed %ICON_ARG% --name=MJ_TRADING_Admin mj_trading_admin.py

if errorlevel 1 (

    echo [XATO] MJ_TRADING_Admin.exe yig'ishda xatolik!

    pause

    exit /b 1

)



echo.

echo [4/4] TAYYOR! Ikkala ilova muvaffaqiyatli yig'ildi:

echo   - Mijoz: dist\MJ_TRADING\MJ_TRADING.exe

echo   - Admin: dist\MJ_TRADING_Admin\MJ_TRADING_Admin.exe

echo.

popd

pause

endlocal

