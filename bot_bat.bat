@echo off

setlocal EnableExtensions DisableDelayedExpansion

title Titan V27.2 - Bot Launcher



rem =====================================================================

rem  bot.bat - Titan V27.2 botni .venv_311 orqali 24/7 ishga tushirish

rem  Loyiha papkasida (bot.py va watchdog.py bilan birga) turishi kerak.

rem =====================================================================



set "ROOT=%~dp0"

set "PY=%ROOT%.venv_311\Scripts\python.exe"

set "PYW=%ROOT%.venv_311\Scripts\pythonw.exe"

if not exist "%PY%" set "PY=%ROOT%.venv\Scripts\python.exe"

if not exist "%PYW%" set "PYW=%PY%"

if not exist "%PY%" set "PY=python"

if not exist "%PYW%" set "PYW=pythonw"



set "BOT=%ROOT%bot.py"

set "WD=%ROOT%watchdog.py"



chcp 65001 >nul

set "PYTHONUTF8=1"

set "MPLBACKEND=Agg"

pushd "%ROOT%"



if "%~1"=="" goto :run_bot

if /i "%~1"=="bot" goto :run_bot

if /i "%~1"=="run" goto :run_bot

if /i "%~1"=="watchdog" goto :run_wd

if /i "%~1"=="wd" goto :run_wd

if /i "%~1"=="bg" goto :run_bg

if /i "%~1"=="start" goto :run_bg

if /i "%~1"=="status" goto :status_all

if /i "%~1"=="stop" goto :stop_all

if /i "%~1"=="help" goto :help

if /i "%~1"=="/?" goto :help



:run_bot

if not exist "%BOT%" (

    echo [XATO] bot.py topilmadi: %BOT%

    popd

    endlocal & exit /b 2

)

echo [INFO] Ishga tushmoqda: bot.py ...

"%PY%" "%BOT%"

set "RC=%ERRORLEVEL%"

popd

endlocal & exit /b %RC%



:run_wd

if not exist "%WD%" (

    echo [XATO] watchdog.py topilmadi: %WD%

    popd

    endlocal & exit /b 2

)

echo [INFO] 24/7 Watchdog ishga tushmoqda: watchdog.py ...

"%PY%" "%WD%"

set "RC=%ERRORLEVEL%"

popd

endlocal & exit /b %RC%



:run_bg

if not exist "%WD%" (

    echo [XATO] watchdog.py topilmadi: %WD%

    popd

    endlocal & exit /b 2

)

echo [INFO] Bot 24/7 orqa fonda (terminal yopilsa ham) ishga tushirilmoqda...

powershell -NoProfile -Command "Start-Process -FilePath '%PYW%' -ArgumentList '\"%WD%\"' -WorkingDirectory '%ROOT%' -WindowStyle Hidden"

echo [OK] Orqa fonda ishga tushdi! Terminalni yopishingiz mumkin.

echo [INFO] To'xtatish uchun: .\bot.bat stop

popd

endlocal & exit /b 0



:status_all

echo [INFO] Ishlayotgan jarayonlar tekshirilmoqda...

powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'bot\.py|watchdog\.py' }; if ($p) { $p | Select-Object ProcessId, Name, CommandLine | Format-Table -AutoSize } else { Write-Host '[HOLAT] Bot ishlamayapti (ochiq emas).' }"

popd

endlocal & exit /b 0



:stop_all

echo [INFO] Ishlayotgan bot.py va watchdog.py jarayonlari to'xtatilmoqda...

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'bot\.py|watchdog\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

echo [OK] Barcha bot jarayonlari to'xtatildi.

popd

endlocal & exit /b 0



:help

echo.

echo  bot.bat - Titan V27.2 ishga tushirish buyruqlari:

echo.

echo    bot.bat             bot.py ni oddiy rejimda ishga tushirish

echo    bot.bat bg          24/7 orqa fonda ishga tushirish (terminal yopilsa ham ishlaydi)

echo    bot.bat watchdog    24/7 watchdog rejimini ko'rinadigan oynada ishga tushirish

echo    bot.bat status      bot hozir ishlayaptimi-yo'qmi tekshirish

echo    bot.bat stop        orqa fondagi bot.py va watchdog.py ni to'xtatish

echo    bot.bat help        ushbu yordamni ko'rsatish

echo.

popd

endlocal & exit /b 0