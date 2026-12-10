from typing import Callable

from .models import ColumnMapping, SniffConfig


def sanitizar_colunas(
    nomes_brutos: list[str] | None,
    num_colunas: int,
) -> tuple[ColumnMapping, ...]:
    """Normaliza e deduplica nomes de colunas mantendo mapeamento do original."""
    if nomes_brutos is None:
        return tuple(
            ColumnMapping(
                index=i,
                original_name="",
                sanitized_name=f"col_{i}",
                was_generated=True,
                was_deduplicated=False,
            )
            for i in range(num_colunas)
        )

    ajustados = list(nomes_brutos[:num_colunas])
    if len(ajustados) < num_colunas:
        ajustados.extend([""] * (num_colunas - len(ajustados)))

    usados: set[str] = set()
    contadores: dict[str, int] = {}
    mappings: list[ColumnMapping] = []

    for i, bruto in enumerate(ajustados):
        limpo = (bruto or "").replace("\ufeff", "").replace("\r", " ").replace("\n", " ").strip()
        was_generated = False
        was_deduplicated = False

        if not limpo:
            base = f"col_{i}"
            was_generated = True
        else:
            base = limpo

        if base not in usados:
            sanitized = base
        else:
            was_deduplicated = True
            n = contadores.get(base, 1) + 1
            while f"{base}_{n}" in usados:
                n += 1
            contadores[base] = n
            sanitized = f"{base}_{n}"

        usados.add(sanitized)
        mappings.append(
            ColumnMapping(
                index=i,
                original_name=bruto or "",
                sanitized_name=sanitized,
                was_generated=was_generated,
                was_deduplicated=was_deduplicated,
            )
        )

    return tuple(mappings)


def _parece_rotulo(valor: str) -> bool:
    texto = (valor or "").strip()
    if not texto or len(texto) > 35:
        return False
    if "@" in texto or "http://" in texto.lower() or "https://" in texto.lower():
        return False
    if len(texto.split()) > 4:
        return False
    if texto.endswith((".", "!", "?")):
        return False
    return True


def detectar_cabecalho(
    linhas_amostra: list[list[str]],
    config: SniffConfig,
    inferir_tipo_coluna_fn: Callable[[list[str], SniffConfig], tuple[str, str | None, list]],
    pode_parsear_como_fn: Callable[[str, str, str | None, SniffConfig], bool],
) -> tuple[bool, float, str]:
    """Detecta se a primeira linha da amostra e cabecalho ou linha de dados."""
    if config.has_header is not None:
        return config.has_header, 1.0, "override_explicito"

    if not linhas_amostra:
        return False, 0.0, "amostra_vazia"

    num_colunas = max(len(r) for r in linhas_amostra)

    if len(linhas_amostra) == 1:
        linha0 = linhas_amostra[0]
        tipo_unico = True
        for val in linha0:
            t_inf, _, _ = inferir_tipo_coluna_fn([val], config)
            if t_inf != "string":
                tipo_unico = False
                break
        if tipo_unico and len({v.strip().lower() for v in linha0 if v.strip()}) == len(linha0):
            return True, 0.6, "linha_unica_textual"
        return False, 0.6, "linha_unica_dados"

    linha0 = list(linhas_amostra[0]) + [""] * max(0, num_colunas - len(linhas_amostra[0]))
    corpo = [
        list(r) + [""] * max(0, num_colunas - len(r))
        for r in linhas_amostra[1:]
    ]

    contraste_header = 0
    contraste_dados = 0

    for j in range(num_colunas):
        valores_corpo = [r[j] for r in corpo]
        tipo_corpo, fmt_corpo, _ = inferir_tipo_coluna_fn(valores_corpo, config)
        if tipo_corpo == "string":
            continue

        val0 = (linha0[j] or "").strip()
        if val0.lower() in config.null_tokens:
            continue

        if pode_parsear_como_fn(val0, tipo_corpo, fmt_corpo, config):
            contraste_dados += 1
        else:
            contraste_header += 1

    if contraste_header > 0 and contraste_dados == 0:
        return True, 0.98, "contraste_tipo_cabecalho_vs_corpo"

    if contraste_header > contraste_dados:
        conf = round(
            min(0.95, 0.70 + 0.25 * contraste_header / (contraste_header + contraste_dados)),
            2,
        )
        return True, conf, "contraste_tipo_majoritario"

    if contraste_dados > 0 and contraste_header == 0:
        return False, 0.95, "primeira_linha_compativel_com_tipos_do_corpo"

    # Caso all-string (ou empate raro): avaliar 4 sinais objetivos
    valores0_norm = [(v or "").strip() for v in linha0]
    nulos_linha0 = sum(1 for v in valores0_norm if v.lower() in config.null_tokens)
    unicos_linha0 = len({v.lower() for v in valores0_norm if v}) == len(valores0_norm)

    sem_sobreposicao = 0
    for j in range(num_colunas):
        v0 = valores0_norm[j]
        if not v0:
            continue
        corpo_set = {(r[j] or "").strip() for r in corpo}
        if v0 not in corpo_set:
            sem_sobreposicao += 1
    taxa_sem_sobreposicao = sem_sobreposicao / max(1, num_colunas)

    taxa_rotulos = sum(1 for v in valores0_norm if _parece_rotulo(v)) / max(1, num_colunas)

    score = 0.0
    score += 0.35 if unicos_linha0 else -0.35
    score += 0.20 if nulos_linha0 == 0 else -0.25
    if taxa_sem_sobreposicao >= 0.8:
        score += 0.30
    elif taxa_sem_sobreposicao <= 0.4:
        score -= 0.30
    score += 0.15 if taxa_rotulos >= 0.75 else -0.15

    if score >= 0.45:
        conf = round(min(0.90, 0.50 + score * 0.40), 2)
        return True, conf, "heuristica_all_string_cabecalho"

    conf = round(min(0.90, 0.50 + abs(score) * 0.40), 2)
    return False, conf, "heuristica_all_string_dados"
