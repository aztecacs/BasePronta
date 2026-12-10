#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "============================================================"
echo "  Preparador e Validador de Planilhas para Power BI"
echo "============================================================"
echo

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERRO] Python 3.11+ nao encontrado. Instale o Python 3 antes de continuar."
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/3] Criando ambiente virtual (.venv)..."
  python3 -m venv .venv
fi

if ! ".venv/bin/python" -c "import streamlit, dotenv" >/dev/null 2>&1; then
  echo "[2/3] Instalando dependencias (primeira execucao)..."
  ".venv/bin/python" -m pip install -r requirements.txt
else
  echo "[2/3] Dependencias ja instaladas."
fi

echo "[3/3] Abrindo a ferramenta no navegador..."
".venv/bin/python" -m streamlit run src/app.py
