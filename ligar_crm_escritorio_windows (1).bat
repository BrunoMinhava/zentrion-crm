@echo off
setlocal

set PROJECT_DIR=%USERPROFILE%\Desktop\crm_zentrion_demo
set PORT=8005

if not exist "%PROJECT_DIR%" (
    echo Pasta do projeto nao encontrada: %PROJECT_DIR%
    echo Altera o caminho dentro deste ficheiro se necessario.
    pause
    exit /b 1
)

cd /d "%PROJECT_DIR%"

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado em %PROJECT_DIR%\.venv
    echo Cria primeiro a .venv e instala as dependencias.
    pause
    exit /b 1
)

echo ========================================
echo Zentrion CRM a arrancar...
echo Pasta: %PROJECT_DIR%
echo Local: http://127.0.0.1:%PORT%
for /f "tokens=14" %%i in ('ipconfig ^| findstr /i "IPv4"') do (
    set WINIP=%%i
)
if defined WINIP echo Escritorio: http://%WINIP%:%PORT%
echo ========================================

start "" http://127.0.0.1:%PORT%

".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port %PORT% --reload

pause
