from validador import PERFIL_CONDOMINIOS, PERFIL_LANCAMENTOS

NOMES_PERFIL = {
    PERFIL_CONDOMINIOS: "Esteira de Condomínios",
    PERFIL_LANCAMENTOS: "Lançamentos Financeiros",
}
MAX_PREVIEW_ROWS = 2000
LARGE_DATASET_THRESHOLD = 50_000

OPCAO_AUTO = "Automático"
OPCAO_RIGIDEZ_FLEXIVEL = "Flexível (recomendado)"
OPCAO_RIGIDEZ_RIGIDO = "Rígido"

MAPA_SEPARADOR = {
    OPCAO_AUTO: None,
    "Ponto e vírgula (;)": ";",
    "Vírgula (,)": ",",
    "Tabulação (Tab)": "\t",
    "Barra vertical (|)": "|",
}
MAPA_ACENTOS = {
    OPCAO_AUTO: None,
    "Padrão moderno (UTF-8)": "utf-8-sig",
    "Padrão Excel / Windows (CP1252)": "cp1252",
    "Padrão clássico (Latin-1)": "latin-1",
}
MAPA_CABECALHO = {
    OPCAO_AUTO: None,
    "Sim": True,
    "Não": False,
}
NOMES_DELIMITADOR_LEGIVEL = {
    ";": "ponto e vírgula (;)",
    ",": "vírgula (,)",
    "\t": "tabulação (Tab)",
    "|": "barra vertical (|)",
}
NOMES_TIPO_LEGIVEL = {
    "string": "Texto",
    "integer": "Número inteiro",
    "decimal": "Número decimal",
    "boolean": "Sim / Não",
    "date": "Data",
    "datetime": "Data e hora",
}
NOMES_PAPEL_LEGIVEL = {
    "metric": "Valor para somar / medir",
    "dimension": "Categoria / filtro",
    "temporal": "Data / linha do tempo",
    "identifier": "Código único (ID)",
    "free_text": "Texto livre",
    "empty": "Coluna vazia",
}
NOMES_CATEGORIA_QUALIDADE = {
    "PARSE_ERROR": "Formato inválido",
    "EXTRA_COLUMNS": "Colunas a mais na linha",
    "NULL_PADDING": "Colunas faltando na linha",
    "DUPLICATE_ROW": "Linha repetida",
    "OUTLIER": "Valor muito fora da média",
    "OUTLIER_SUMMARY": "Resumo de valores fora da média",
    "EMPTY_COLUMN": "Coluna 100% vazia",
    "HIGH_NULL_RATE": "Muitos campos vazios",
    "TYPE_PROMOTION": "Ajuste automático de tipo",
}
NOMES_SEVERIDADE_LEGIVEL = {
    "ALTA": "Crítica",
    "MEDIA": "Atenção",
    "BAIXA": "Informativa",
}


def formatar_inteiro_br(valor: int) -> str:
    """Formata inteiros no padrao brasileiro com ponto separador de milhar."""
    return f"{valor:,}".replace(",", ".")
