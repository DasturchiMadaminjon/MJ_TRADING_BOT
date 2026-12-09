@echo off

setlocal EnableExtensions

title Titan V27.2 - Jonli Orqa Fon Kuzatuvchisi

chcp 65001 >nul



set "ROOT=%~dp0"

pushd "%ROOT%"



:loop

cls

echo ============================================================

echo   MJ_TRADING / TITAN V27.2 - JONLI HOLAT (%TIME%)

echo ============================================================

powershell -NoProfile -Command "$found=$false; foreach($p in (Get-CimInstance Win32_Process)){ if(($p.Name -match '^python') -and ($p.CommandLine -match 'bot\.py|watchdog\.py|license_server\.py')){ $found=$true; $gp=Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue; $ram=if($gp){[math]::Round($gp.WorkingSet64/1MB,1)}else{0}; $role=if($p.CommandLine -match 'watchdog\.py'){'WATCHDOG'}elseif($p.CommandLine -match 'license_server\.py'){'LICENSE_SERVER'}else{'BOT_ENGINE'}; Write-Host ('  [OK] ' + $role.PadRight(15) + ' PID: ' + $p.ProcessId.ToString().PadRight(7) + ' RAM: ' + $ram + ' MB') -ForegroundColor Green } }; if(-not $found){ Write-Host '  [HOLAT] BOT ISHLAMAYAPTI (OFF)' -ForegroundColor Red }; if(Test-Path 'data\heartbeat.txt'){ $hb=[math]::Round(((Get-Date)-(Get-Item 'data\heartbeat.txt').LastWriteTime).TotalSeconds,0); Write-Host ('  Heartbeat yangilanganiga: ' + $hb + ' soniya') -ForegroundColor Gray }"

echo.

echo Har 3 soniyada yangilanadi. Chiqish uchun Ctrl+C bosing...

powershell -NoProfile -Command "Start-Sleep -Seconds 3"

goto :loop

