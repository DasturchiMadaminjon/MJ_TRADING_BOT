@echo off
title AI Gateway (127.0.0.1:8000)
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" ai_gateway.py
) else (
    python ai_gateway.py
)
echo.
echo Gateway toxtadi. Xatoni yuqorida korasiz. Yopish uchun istalgan tugmani bosing.
pause
