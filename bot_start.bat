@echo off

setlocal EnableExtensions

title Titan V27.2 - 24/7 Orqa Fonda Ishga Tushirish

chcp 65001 >nul



set "PYTHONUTF8=1"

set "MPLBACKEND=Agg"

set "PYTHONIOENCODING=utf-8"

set "ROOT=%~dp0"

set "ROOT_CLEAN=%ROOT:~0,-1%"

set "PY=%ROOT%.venv_311\Scripts\python.exe"

if not exist "%PY%" set "PY=%ROOT%.venv\Scripts\python.exe"

if not exist "%PY%" set "PY=python"

set "WD=%ROOT%watchdog.py"



if not exist "%WD%" (

    echo [XATO] watchdog.py topilmadi: %WD%

    pause

    exit /b 2

)



if not exist "%ROOT%logs" mkdir "%ROOT%logs"

pushd "%ROOT%"



powershell -NoProfile -Command "$running=$false; foreach($p in (Get-CimInstance Win32_Process)){ if(($p.Name -match '^python') -and ($p.CommandLine -match 'watchdog\.py')){ $running=$true } }; if($running){ Write-Host '[OGOHLANTIRISH] Bot allaqachon 24/7 orqa fonda ishlamoqda!' -ForegroundColor Yellow } else { Start-Process -FilePath '%PY%' -ArgumentList 'watchdog.py' -WorkingDirectory '%ROOT_CLEAN%' -WindowStyle Hidden -RedirectStandardOutput 'logs\watchdog_out.log' -RedirectStandardError 'logs\watchdog_err.log'; Start-Sleep -Seconds 3; $ok=$false; foreach($p in (Get-CimInstance Win32_Process)){ if(($p.Name -match '^python') -and ($p.CommandLine -match 'watchdog\.py')){ $ok=$true } }; if($ok){ Write-Host '[OK] Bot 24/7 orqa fonda ishga tushdi!' -ForegroundColor Green } else { Write-Host '[XATO] Ishga tushmadi! logs\watchdog_err.log:' -ForegroundColor Red; if(Test-Path 'logs\watchdog_err.log'){ Get-Content 'logs\watchdog_err.log' } } }"



popd

echo.

pause

endlocal

