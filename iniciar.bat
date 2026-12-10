@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   Preparador e Validador de Planilhas para Power BI
echo ============================================================
echo.

set "PYTHON_CMD="
python --version >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON_CMD=python"
) else (
    py -3 --version >nul 2>&1
    if %errorlevel%==0 (
        set "PYTHON_CMD=py -3"
    )
)

if not defined PYTHON_CMD (
    echo [ERRO] Python 3.11+ nao encontrado no computador.
    echo.
    echo Baixe e instale em: https://www.python.org/downloads/
    echo IMPORTANTE: na tela inicial da instalacao, marque a opcao:
    echo   "Add Python to PATH"
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Criando ambiente virtual isolado ^(.venv^)...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Nao foi possivel criar o ambiente virtual .venv.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" -c "import streamlit, dotenv" >nul 2>&1
if errorlevel 1 (
    echo [2/3] Instalando dependencias necessarias ^(primeira execucao^)...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar dependencias. Verifique sua conexao com a internet.
        pause
        exit /b 1
    )
) else (
    echo [2/3] Dependencias ja instaladas.
)

echo [3/3] Abrindo a ferramenta no navegador...
echo       ^(Para encerrar, feche esta janela ou pressione Ctrl+C^)
echo.
".venv\Scripts\python.exe" -m streamlit run src\app.py
if errorlevel 1 (
    echo.
    echo [ERRO] A aplicacao foi encerrada com erro.
    pause
    exit /b 1
)
