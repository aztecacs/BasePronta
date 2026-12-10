from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PASTA_ENTRADA = DATA_DIR / "entrada"
PASTA_SAIDA = DATA_DIR / "saida"
BANCO_DB = DATA_DIR / "validador.db"

ARQUIVO_ENTRADA_PADRAO = PASTA_ENTRADA / "lancamentos_teste.csv"
ARQUIVO_SAIDA_PADRAO = PASTA_SAIDA / "resultado_validacao.csv"

MAX_DIAS_SEM_CONTATO = 5
OPENAI_MODEL_PADRAO = "gpt-4o-mini"
OPENAI_TIMEOUT_SEGUNDOS = 20
