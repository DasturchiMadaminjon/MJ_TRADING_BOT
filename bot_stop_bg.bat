@echo off

setlocal EnableExtensions

title Titan V27.2 - Orqa Fondan O'chirish

chcp 65001 >nul



powershell -NoProfile -Command "$procs = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'bot\.py|watchdog\.py' }; if ($procs) { $procs | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Write-Host '[OK] Orqa fondagi bot va watchdog toliq ochirildi.' -ForegroundColor Green } else { Write-Host '[HOLAT] Orqa fonda ishlayotgan bot topilmadi.' -ForegroundColor Yellow }"



echo.

pause

endlocal

