@echo off
setlocal

set PROJECT_DIR=%USERPROFILE%\Desktop\crm_zentrion_demo
set PORT=8005

if not exist "%PROJECT_DIR%" (
    echo.
    echo  ERRO: Pasta nao encontrada: %PROJECT_DIR%
    echo  Edita este ficheiro e corrige o caminho em PROJECT_DIR.
    echo.
    pause
    exit /b 1
)

cd /d "%PROJECT_DIR%"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo  ERRO: Ambiente virtual nao encontrado.
    echo  Corre primeiro o ficheiro: instalar_dependencias_crm_windows.bat
    echo.
    pause
    exit /b 1
)

:: Detectar IP da rede local
set WINIP=
for /f "tokens=14" %%i in ('ipconfig ^| findstr /i "IPv4"') do (
    if not defined WINIP set WINIP=%%i
)

echo.
echo  ============================================
echo   Zentrion CRM + NEFs - A ARRANCAR...
echo  ============================================
echo   Pasta   : %PROJECT_DIR%
echo   Porta   : %PORT%
echo   Local   : http://127.0.0.1:%PORT%
if defined WINIP (
    echo   Escritorio: http://%WINIP%:%PORT%
)
echo  ============================================
echo.
echo  Deixa esta janela aberta enquanto usas o programa.
echo  Para fechar, fecha esta janela ou prime Ctrl+C.
echo.

:: Abrir browser no endereco de rede (para os colegas usarem o mesmo link)
if defined WINIP (
    start "" "http://%WINIP%:%PORT%/dashboard"
) else (
    start "" "http://127.0.0.1:%PORT%/dashboard"
)

".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port %PORT%

pause
