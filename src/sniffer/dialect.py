from collections import Counter
import csv
import io
import math
import re

from .models import DialectCandidateScore, DialectSpec, SniffConfig
from .types import (
    eh_nulo,
    parse_boolean,
    parse_date,
    parse_datetime,
    parse_decimal,
    parse_integer,
)

TYPE_SCORE_WEIGHT = 1.5
_RE_DELIM_COLADO = re.compile(r"\d[;|\t]\d")


def _contar_aspas_nao_escapadas(
    texto: str,
    quotechar: str,
    escapechar: str | None,
) -> int:
    if not escapechar:
        return texto.count(quotechar)
    texto_sem_escape = texto.replace(escapechar + quotechar, "")
    return texto_sem_escape.count(quotechar)


def parse_texto_csv(
    texto: str,
    delimiter: str,
    quotechar: str | None,
    escapechar: str | None,
    doublequote: bool,
) -> tuple[list[list[str]], int]:
    """Executa parsing CSV com tratamento de erros e deteccao de aspas abertas."""
    if not texto.strip():
        return [], 0

    reader_kwargs: dict = {"delimiter": delimiter}
    if quotechar is None:
        reader_kwargs["quoting"] = csv.QUOTE_NONE
        reader_kwargs["escapechar"] = escapechar
    else:
        reader_kwargs["quoting"] = csv.QUOTE_MINIMAL
        reader_kwargs["quotechar"] = quotechar
        reader_kwargs["escapechar"] = escapechar
        reader_kwargs["doublequote"] = doublequote

    rows: list[list[str]] = []
    malformed_rows = 0
    leitor = csv.reader(io.StringIO(texto, newline=""), **reader_kwargs)

    while True:
        try:
            row = next(leitor)
        except StopIteration:
            break
        except csv.Error:
            malformed_rows += 1
            continue

        if not row or all(cell.strip() == "" for cell in row):
            continue
        rows.append(row)

    linhas_fisicas = sum(1 for ln in texto.split("\n") if ln.strip())
    if quotechar is not None and linhas_fisicas >= 3 and len(rows) < 0.7 * linhas_fisicas:
        tem_multilinha = any("\n" in cell for row in rows for cell in row)
        qtd_aspas = _contar_aspas_nao_escapadas(texto, quotechar, escapechar)
        if tem_multilinha and qtd_aspas % 2 == 1:
            malformed_rows += max(1, linhas_fisicas - len(rows))

    return rows, malformed_rows


def _selecionar_amostra_texto(
    texto_util: str,
    sample_size: int,
    max_sample_chars: int,
) -> str:
    linhas_nao_vazias = [ln for ln in texto_util.split("\n") if ln.strip()]
    limite_linhas = max(1, sample_size)
    selecionadas: list[str] = []
    chars_acumulados = 0

    for idx, linha in enumerate(linhas_nao_vazias[:limite_linhas]):
        custo = len(linha) + (1 if selecionadas else 0)
        if idx >= 2 and max_sample_chars > 0 and (chars_acumulados + custo) > max_sample_chars:
            break
        selecionadas.append(linha)
        chars_acumulados += custo

    return "\n".join(selecionadas)


def _moda_colunas(col_counts: list[int]) -> int:
    contagem = Counter(col_counts)
    return max(contagem.items(), key=lambda item: (item[1], item[0]))[0]


def calcular_type_score_amostra(
    rows: list[list[str]],
    config: SniffConfig,
) -> float:
    """Pontua a coerencia tipica das celulas nao nulas (0.0 a 1.0)."""
    corpo = rows[1:51] if len(rows) >= 2 else rows[:50]
    if not corpo:
        return 0.0

    soma_pontos = 0.0
    total_nao_nulas = 0

    for row in corpo:
        for cell in row:
            if eh_nulo(cell, config.null_tokens):
                continue
            total_nao_nulas += 1
            if (
                parse_boolean(cell)[0]
                or parse_integer(cell)[0]
                or parse_decimal(cell)[0]
                or parse_date(cell, prefer_day_first=config.prefer_day_first)[0]
                or parse_datetime(cell, prefer_day_first=config.prefer_day_first)[0]
            ):
                soma_pontos += 1.0
            elif _RE_DELIM_COLADO.search(cell):
                soma_pontos += 0.0
            else:
                soma_pontos += 0.35

    if total_nao_nulas == 0:
        return 0.0
    return round(soma_pontos / total_nao_nulas, 4)


def _resolver_espaco_busca_dialeto(
    config: SniffConfig,
) -> tuple[tuple[str, ...], list[tuple[str | None, str | None, bool]], tuple[bool, ...], list[str]]:
    """Resolve overrides da configuracao e deduplica combinacoes de aspas/escape."""
    overrides_applied: list[str] = []
    if config.encoding is not None:
        overrides_applied.append("encoding")
    if config.has_header is not None:
        overrides_applied.append("has_header")
    if config.skip_rows is not None:
        overrides_applied.append("skip_rows")

    if config.delimiter is not None:
        delimiters: tuple[str, ...] = (config.delimiter,)
        overrides_applied.append("delimiter")
    else:
        delimiters = config.candidate_delimiters

    if config.quotechar is not None:
        q_val: str | None = None if config.quotechar == "" else config.quotechar
        quotechars: tuple[str | None, ...] = (q_val,)
        overrides_applied.append("quotechar")
    else:
        quotechars = config.candidate_quotechars

    if config.escapechar is not None:
        e_val: str | None = None if config.escapechar == "" else config.escapechar
        escapechars: tuple[str | None, ...] = (e_val,)
        overrides_applied.append("escapechar")
    else:
        escapechars = config.candidate_escapechars

    if config.null_padding is not None:
        null_paddings: tuple[bool, ...] = (config.null_padding,)
        overrides_applied.append("null_padding")
    elif config.allow_null_padding:
        null_paddings = (False, True)
    else:
        null_paddings = (False,)

    quote_combos: list[tuple[str | None, str | None, bool]] = []
    vistos_q: set[tuple[str | None, str | None, bool]] = set()
    for q in quotechars:
        for esc in escapechars:
            if q is None:
                combo = (None, esc, False)
            elif esc is None:
                combo = (q, None, True)
            else:
                combo = (q, esc, False)
            if combo not in vistos_q:
                vistos_q.add(combo)
                quote_combos.append(combo)

    return delimiters, quote_combos, null_paddings, overrides_applied


def _pontuar_padrao_estrutural(
    rows: list[list[str]],
    malformed: int,
    delim: str,
    q: str | None,
    esc: str | None,
    dbl: bool,
    npad: bool,
    amostra_texto: str,
) -> tuple[float, dict]:
    """Calcula a pontuacao estrutural (Fase A) de uma hipotese de dialeto."""
    if not rows:
        return (
            -1000.0,
            {
                "delimiter": delim,
                "quotechar": q,
                "escapechar": esc,
                "doublequote": dbl,
                "null_padding": npad,
                "mode_cols": 0,
                "consistency": 0.0,
                "malformed": malformed,
                "pattern_score": -1000.0,
            },
        )

    col_counts = [len(r) for r in rows]
    mode_cols = _moda_colunas(col_counts)
    total_rows = len(col_counts)
    consistency = sum(1 for c in col_counts if c == mode_cols) / total_rows
    short_ratio = sum(1 for c in col_counts if c < mode_cols) / total_rows
    long_ratio = sum(1 for c in col_counts if c > mode_cols) / total_rows

    total_cells = sum(col_counts)
    empty_cells = sum(1 for r in rows for cell in r if cell.strip() == "")
    empty_cell_ratio = empty_cells / max(1, total_cells)

    pattern_score = 4.0 * consistency
    if mode_cols > 1:
        pattern_score += 1.5 + min(0.5, 0.15 * math.log2(mode_cols))
    pattern_score -= 2.5 * long_ratio
    pattern_score -= (0.15 * short_ratio) if npad else (2.5 * short_ratio)
    pattern_score -= 50.0 * malformed

    if mode_cols > 1 and empty_cell_ratio > 0.85:
        pattern_score -= 1.5

    if (
        q is not None
        and esc is not None
        and (esc + q) in amostra_texto
        and malformed == 0
    ):
        pattern_score += 0.25
    if q == '"' and esc is None and dbl:
        pattern_score += 0.03
    elif q == '"':
        pattern_score += 0.015
    if not npad:
        pattern_score += 0.01

    pattern_score = round(pattern_score, 4)
    return (
        pattern_score,
        {
            "delimiter": delim,
            "quotechar": q,
            "escapechar": esc,
            "doublequote": dbl,
            "null_padding": npad,
            "mode_cols": mode_cols,
            "consistency": round(consistency, 4),
            "malformed": malformed,
            "pattern_score": pattern_score,
        },
    )


def _avaliar_type_score_com_poda(
    preliminares: list[tuple[float, list[list[str]], dict]],
    config: SniffConfig,
    precedencia_delim: dict[str, int],
) -> list[DialectCandidateScore]:
    """Executa a Fase B (type_score) podando candidatos estruturalmente inferiores."""
    best_total_score = -1e9
    resultados: list[DialectCandidateScore] = []

    for pattern_score, rows, info in preliminares:
        malformed = info["malformed"]
        mode_cols = info["mode_cols"]

        if pattern_score <= -500 or malformed > 0 or mode_cols <= 1:
            t_score: float | None = 0.0
            pruned = True
            final_score = pattern_score
        elif (
            config.use_type_score_pruning
            and (pattern_score + TYPE_SCORE_WEIGHT) < best_total_score
        ):
            t_score = None
            pruned = True
            final_score = pattern_score
        else:
            t_score = calcular_type_score_amostra(rows, config)
            pruned = False
            final_score = round(pattern_score + TYPE_SCORE_WEIGHT * t_score, 4)
            if final_score > best_total_score:
                best_total_score = final_score

        resultados.append(
            DialectCandidateScore(
                delimiter=info["delimiter"],
                quotechar=info["quotechar"],
                escapechar=info["escapechar"],
                doublequote=info["doublequote"],
                null_padding=info["null_padding"],
                column_count_mode=mode_cols,
                consistency_ratio=info["consistency"],
                malformed_rows=malformed,
                score=final_score,
                pattern_score=pattern_score,
                type_score=t_score,
                pruned=pruned,
            )
        )

    resultados.sort(
        key=lambda c: (
            -c.score,
            -c.consistency_ratio,
            c.malformed_rows,
            precedencia_delim.get(c.delimiter, 999),
        )
    )
    return resultados


def _calcular_confianca_dialeto(
    vencedor: DialectCandidateScore,
    resultados: list[DialectCandidateScore],
    amostra_texto: str,
) -> float:
    """Calcula a confianca final combinando consistencia efetiva e margem sobre concorrentes."""
    if vencedor.score <= -500:
        return 0.0
    if vencedor.malformed_rows > 0:
        return max(0.1, round(vencedor.consistency_ratio * 0.5, 4))

    rows_v, _ = parse_texto_csv(
        amostra_texto,
        vencedor.delimiter,
        vencedor.quotechar,
        vencedor.escapechar,
        vencedor.doublequote,
    )
    if rows_v:
        col_counts_v = [len(r) for r in rows_v]
        if vencedor.null_padding:
            efetiva = (
                sum(1 for c in col_counts_v if c <= vencedor.column_count_mode)
                / len(col_counts_v)
            )
        else:
            efetiva = vencedor.consistency_ratio
    else:
        efetiva = 0.0

    outros_delims = [r for r in resultados if r.delimiter != vencedor.delimiter]
    if outros_delims:
        margem = max(0.0, vencedor.score - outros_delims[0].score)
        fator_margem = min(1.0, margem / 1.5)
        return round(min(1.0, 0.7 * efetiva + 0.3 * fator_margem), 4)
    return round(min(1.0, efetiva), 4)


def detectar_dialeto(
    texto_util: str,
    encoding: str,
    original_newline: str,
    skip_rows: int,
    config: SniffConfig,
) -> DialectSpec:
    """Pontua combinacoes de dialeto em duas fases (estrutura + type_score com poda)."""
    delimiters, quote_combos, null_paddings, overrides_applied = _resolver_espaco_busca_dialeto(
        config
    )
    amostra_texto = _selecionar_amostra_texto(
        texto_util,
        config.sample_size,
        config.max_sample_chars,
    )
    precedencia_delim = {d: i for i, d in enumerate(delimiters)}
    preliminares: list[tuple[float, list[list[str]], dict]] = []

    for delim in delimiters:
        for q, esc, dbl in quote_combos:
            rows, malformed = parse_texto_csv(amostra_texto, delim, q, esc, dbl)
            for npad in null_paddings:
                pattern_score, info = _pontuar_padrao_estrutural(
                    rows, malformed, delim, q, esc, dbl, npad, amostra_texto
                )
                preliminares.append((pattern_score, rows, info))

    preliminares.sort(
        key=lambda item: (
            -item[0],
            -item[2]["consistency"],
            item[2]["malformed"],
            precedencia_delim.get(item[2]["delimiter"], 999),
        )
    )

    resultados = _avaliar_type_score_com_poda(preliminares, config, precedencia_delim)
    vencedor = resultados[0]
    confidence = _calcular_confianca_dialeto(vencedor, resultados, amostra_texto)

    return DialectSpec(
        encoding=encoding,
        original_newline=original_newline,
        newline_normalized="\n",
        delimiter=vencedor.delimiter,
        quotechar=vencedor.quotechar,
        escapechar=vencedor.escapechar,
        doublequote=vencedor.doublequote,
        null_padding=vencedor.null_padding,
        skip_rows=skip_rows,
        column_count=max(1, vencedor.column_count_mode),
        confidence=confidence,
        overrides_applied=tuple(overrides_applied),
        candidates_evaluated=tuple(resultados[:10]),
    )
