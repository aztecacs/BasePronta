from pathlib import Path

from sniffer import SniffConfig, TypedTable, sniff_csv_bytes, sniff_csv_file, sniff_csv_text
from sniffer.decoder import decodificar_bytes, normalizar_quebras_linha, remover_ruido_inicial
from sniffer.dialect import detectar_dialeto


def decodificar_bytes_csv(conteudo_bytes: bytes) -> str:
    """Decodifica bytes de CSV testando UTF-8 (com BOM), Windows-1252 e Latin-1."""
    texto, _ = decodificar_bytes(conteudo_bytes)
    return texto


def detectar_delimitador(texto: str) -> str:
    """Detecta o delimitador do CSV usando o motor de pontuacao do Sniffer."""
    cfg = SniffConfig()
    texto_norm, original_newline = normalizar_quebras_linha(texto)
    texto_util, skip_rows, _ = remover_ruido_inicial(texto_norm, cfg)
    spec = detectar_dialeto(
        texto_util=texto_util,
        encoding="utf-8",
        original_newline=original_newline,
        skip_rows=skip_rows,
        config=cfg,
    )
    return spec.delimiter


def _limpar_linhas_legado(tabela: TypedTable) -> tuple[list[str], list[dict]]:
    colunas = list(tabela.columns)
    registros = []
    for row in tabela.raw_rows:
        linha_limpa = {chave: (valor or "").strip() for chave, valor in row.items()}
        if any(valor != "" for valor in linha_limpa.values()):
            registros.append(linha_limpa)
    return colunas, registros


def ler_csv_texto(conteudo: str) -> tuple[list[str], list[dict]]:
    """Le o texto de um CSV normalizando cabecalhos e valores e ignorando linhas vazias."""
    tabela = sniff_csv_text(conteudo, config=SniffConfig(has_header=True))
    return _limpar_linhas_legado(tabela)


def ler_csv_bytes(conteudo_bytes: bytes) -> tuple[list[str], list[dict]]:
    """Decodifica bytes e retorna (colunas, registros) de um arquivo CSV."""
    tabela = sniff_csv_bytes(conteudo_bytes, config=SniffConfig(has_header=True))
    return _limpar_linhas_legado(tabela)


def ler_csv(caminho_arquivo: Path) -> list[dict]:
    """Le um arquivo CSV em disco e retorna a lista de registros normalizados."""
    tabela = sniff_csv_file(caminho_arquivo, config=SniffConfig(has_header=True))
    _, registros = _limpar_linhas_legado(tabela)
    return registros


def ler_bytes_com_sniff(
    conteudo_bytes: bytes,
    source_name: str = "<upload>",
    config: SniffConfig | None = None,
) -> TypedTable:
    """Le bytes CSV retornando TypedTable tipada e SniffReport completo."""
    return sniff_csv_bytes(conteudo_bytes, source_name=source_name, config=config)


def ler_csv_com_sniff(
    caminho_arquivo: Path,
    config: SniffConfig | None = None,
) -> TypedTable:
    """Le arquivo CSV em disco retornando TypedTable tipada e SniffReport completo."""
    return sniff_csv_file(caminho_arquivo, config=config)
