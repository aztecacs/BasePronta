import csv

from .models import SniffConfig

ENCODINGS_FALLBACK = ("utf-8", "cp1252", "latin-1")


def decodificar_bytes(
    conteudo_bytes: bytes,
    encoding_override: str | None = None,
) -> tuple[str, str]:
    """Decodifica bytes detectando UTF-8 BOM, UTF-8, CP1252 ou Latin-1."""
    if encoding_override:
        return conteudo_bytes.decode(encoding_override), encoding_override

    if conteudo_bytes.startswith(b"\xef\xbb\xbf"):
        return conteudo_bytes.decode("utf-8-sig"), "utf-8-sig"

    for encoding in ENCODINGS_FALLBACK:
        try:
            return conteudo_bytes.decode(encoding), encoding
        except UnicodeDecodeError:
            continue

    return conteudo_bytes.decode("latin-1", errors="replace"), "latin-1"


def normalizar_quebras_linha(texto: str) -> tuple[str, str]:
    """Detecta a quebra predominante original e normaliza tudo para '\\n'."""
    if not texto:
        return "", "\n"

    qtd_crlf = texto.count("\r\n")
    sem_crlf = texto.replace("\r\n", "")
    qtd_cr = sem_crlf.count("\r")
    qtd_lf = sem_crlf.count("\n")

    if qtd_crlf >= qtd_cr and qtd_crlf >= qtd_lf and qtd_crlf > 0:
        original_newline = "\r\n"
    elif qtd_cr > qtd_lf and qtd_cr > 0:
        original_newline = "\r"
    else:
        original_newline = "\n"

    normalizado = texto.replace("\r\n", "\n").replace("\r", "\n")
    return normalizado, original_newline


def _parece_comentario(linha: str, prefixes: tuple[str, ...]) -> bool:
    stripped = linha.lstrip()
    return any(stripped.startswith(prefix) for prefix in prefixes)


def _linha_tem_delimitador_candidato(linha: str, delimiters: tuple[str, ...]) -> bool:
    return any(d in linha for d in delimiters)


def _contar_colunas_linha(linha: str, delim: str) -> int:
    try:
        cols = next(csv.reader([linha], delimiter=delim), [])
        return len(cols)
    except csv.Error:
        return linha.count(delim) + 1


def _proximas_linhas_compartilham_delimitador(
    linha_a: str,
    linha_b: str,
    delimiters: tuple[str, ...],
) -> bool:
    for delim in delimiters:
        qtd_a = _contar_colunas_linha(linha_a, delim)
        qtd_b = _contar_colunas_linha(linha_b, delim)
        if qtd_a >= 2 and qtd_a == qtd_b:
            return True
    return False


def remover_ruido_inicial(
    texto_normalizado: str,
    config: SniffConfig,
) -> tuple[str, int, list[str]]:
    """Remove linhas vazias finais e descarta comentarios/ruido antes da tabela."""
    linhas = texto_normalizado.split("\n")
    while linhas and not linhas[-1].strip():
        linhas.pop()

    if not linhas:
        return "", 0, []

    warnings: list[str] = []

    if config.skip_rows is not None:
        skip = max(0, min(config.skip_rows, len(linhas)))
        if skip > 0:
            warnings.append(f"Descartadas {skip} linha(s) iniciais por override skip_rows.")
        return "\n".join(linhas[skip:]), skip, warnings

    idx = 0
    vazias_puladas = 0
    comentarios_pulados = 0
    ruido_pulado = 0

    while idx < len(linhas):
        linha_atual = linhas[idx]
        if not linha_atual.strip():
            idx += 1
            vazias_puladas += 1
            continue
        if _parece_comentario(linha_atual, config.comment_prefixes):
            stripped = linha_atual.lstrip()
            idx += 1
            comentarios_pulados += 1
            if stripped.startswith("/*") and "*/" not in stripped:
                while idx < len(linhas):
                    linha_bloco = linhas[idx]
                    idx += 1
                    comentarios_pulados += 1
                    if "*/" in linha_bloco:
                        break
            continue

        # Verifica se a linha atual parece um titulo solto sem delimitador antes de uma tabela
        if not _linha_tem_delimitador_candidato(linha_atual, config.candidate_delimiters):
            proximas_uteis = [
                ln
                for ln in linhas[idx + 1 :]
                if ln.strip() and not _parece_comentario(ln, config.comment_prefixes)
            ]
            if len(proximas_uteis) >= 2 and _proximas_linhas_compartilham_delimitador(
                proximas_uteis[0],
                proximas_uteis[1],
                config.candidate_delimiters,
            ):
                idx += 1
                ruido_pulado += 1
                continue
        break

    if comentarios_pulados:
        warnings.append(
            f"Descartada(s) {comentarios_pulados} linha(s) de comentario antes da tabela."
        )
    if ruido_pulado:
        warnings.append(
            f"Descartada(s) {ruido_pulado} linha(s) de titulo/ruido inicial antes da tabela."
        )
    if vazias_puladas:
        warnings.append(
            f"Descartada(s) {vazias_puladas} linha(s) vazia(s) antes da tabela."
        )

    return "\n".join(linhas[idx:]), idx, warnings
