@echo off
setlocal

set PROJECT_DIR=%USERPROFILE%\Desktop\crm_zentrion_demo

if not exist "%PROJECT_DIR%" (
    echo Pasta do projeto nao encontrada: %PROJECT_DIR%
    echo Altera o caminho dentro deste ficheiro se necessario.
    pause
    exit /b 1
)

cd /d "%PROJECT_DIR%"

where py >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado.
    echo Instala Python 3.10 e marca "Add Python to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo A criar ambiente virtual...
    py -3.10 -m venv .venv 2>nul
    if errorlevel 1 (
        py -m venv .venv
    )
)

echo A atualizar pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip

echo A instalar dependencias...
".venv\Scripts\python.exe" -m pip install -r requirements.txt

echo.
echo ========================================
echo Dependencias instaladas com sucesso.
echo Projeto: %PROJECT_DIR%
echo ========================================
pause