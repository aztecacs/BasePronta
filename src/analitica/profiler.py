from collections import Counter
import statistics
from typing import Any

from sniffer.models import ColumnProfile, SniffReport, TypedTable

from .models import (
    AnalyticalColumnProfile,
    CategoryFrequency,
    DatasetProfile,
    QualitySignal,
)

HIGH_NULL_RATE_THRESHOLD = 0.30
TOP_N_CATEGORIES = 15
MAX_DUPLICATE_SIGNALS = 200
MAX_OUTLIER_SIGNALS_PER_COLUMN = 200
CRITICAL_SIGNAL_CATEGORIES = frozenset({"PARSE_ERROR", "EXTRA_COLUMNS", "NULL_PADDING"})


def _eh_sequencia_identificadora(vals: list[int], col_index: int) -> bool:
    if len(vals) < 3:
        return False

    unicos_em_ordem = list(dict.fromkeys(vals))
    if len(unicos_em_ordem) < 3:
        return False
    if (len(unicos_em_ordem) / len(vals)) < 0.90:
        return False

    estritamente_crescente = all(
        unicos_em_ordem[i] < unicos_em_ordem[i + 1]
        for i in range(len(unicos_em_ordem) - 1)
    )
    estritamente_decrescente = all(
        unicos_em_ordem[i] > unicos_em_ordem[i + 1]
        for i in range(len(unicos_em_ordem) - 1)
    )
    passo_um = all(
        abs(unicos_em_ordem[i + 1] - unicos_em_ordem[i]) == 1
        for i in range(len(unicos_em_ordem) - 1)
    )

    if (estritamente_crescente or estritamente_decrescente) and min(unicos_em_ordem) >= 0:
        if col_index == 0 or passo_um:
            return True

    if min(unicos_em_ordem) > 0:
        comprimentos = {len(str(v)) for v in unicos_em_ordem}
        if len(comprimentos) == 1 and next(iter(comprimentos)) >= 6:
            return True

    return False


def _eh_codigo_categorico_inteiro(vals: list[int]) -> bool:
    if len(vals) < 20 or min(vals) <= 0:
        return False

    unicos = set(vals)
    distinct_count = len(unicos)
    uniqueness_rate = distinct_count / len(vals)
    if uniqueness_rate > 0.05:
        return False

    comprimentos = Counter(len(str(v)) for v in unicos)
    comp_modal, qtd_modal = comprimentos.most_common(1)[0]
    return comp_modal >= 4 and (qtd_modal / distinct_count) >= 0.95


def classificar_papel_analitico(
    col_profile: ColumnProfile,
    valores_nao_nulos: list[Any],
    col_index: int,
) -> str:
    """Classifica o papel analitico da coluna por propriedades fisicas e estatisticas."""
    if col_profile.all_null or not valores_nao_nulos:
        return "empty"

    tipo = col_profile.inferred_type
    if tipo in ("date", "datetime"):
        return "temporal"
    if tipo == "boolean":
        return "dimension"
    if tipo == "decimal":
        return "metric"

    if tipo == "integer":
        ints = [int(v) for v in valores_nao_nulos]
        if _eh_sequencia_identificadora(ints, col_index):
            return "identifier"
        if _eh_codigo_categorico_inteiro(ints):
            return "dimension"
        return "metric"

    textos = [str(v).strip() for v in valores_nao_nulos if str(v).strip() != ""]
    if not textos:
        return "empty"

    distinct_count = len(set(textos))
    total = len(textos)
    uniqueness_rate = distinct_count / total
    avg_len = sum(len(t) for t in textos) / total
    avg_words = sum(len(t.split()) for t in textos) / total

    if (
        total >= 3
        and avg_words <= 1.2
        and avg_len <= 40
        and (
            uniqueness_rate >= 0.90
            or (
                uniqueness_rate >= 0.80
                and sum(1 for t in textos if any(c.isdigit() for c in t)) / total >= 0.80
            )
        )
    ):
        return "identifier"

    if distinct_count <= 50 and (
        uniqueness_rate <= 0.60
        or (
            total < 10
            and uniqueness_rate <= 0.75
            and avg_words <= 3.0
            and distinct_count < total
        )
    ):
        return "dimension"

    if (
        total >= 500
        and distinct_count <= 500
        and uniqueness_rate <= 0.01
        and avg_len <= 100
    ):
        return "dimension"

    return "free_text"


def _detectar_outliers_indices(
    pares_indice_valor: list[tuple[int, float]],
    stdev_val: float,
    median_val: float,
) -> list[tuple[int, float, str]]:
    if len(pares_indice_valor) < 4:
        return []

    nums = [v for _, v in pares_indice_valor]
    q1, _, q3 = statistics.quantiles(nums, n=4, method="inclusive")
    iqr = q3 - q1

    outliers: list[tuple[int, float, str]] = []
    if iqr > 0:
        limite_inf = q1 - 1.5 * iqr
        limite_sup = q3 + 1.5 * iqr
        for r_idx, val in pares_indice_valor:
            if val < limite_inf or val > limite_sup:
                outliers.append(
                    (
                        r_idx,
                        val,
                        f"Valor fora da faixa IQR [{limite_inf:.2f}, {limite_sup:.2f}].",
                    )
                )
    elif stdev_val > 0:
        limite = 3.0 * stdev_val
        for r_idx, val in pares_indice_valor:
            if abs(val - median_val) > limite:
                outliers.append(
                    (
                        r_idx,
                        val,
                        f"Valor distante mais de 3 desvios-padrao da mediana ({median_val:.2f}).",
                    )
                )

    return outliers


def _coletar_sinais_fisicos(report: SniffReport) -> list[QualitySignal]:
    """Converte anomalias, promocoes e padding do SniffReport em sinais de qualidade."""
    sinais: list[QualitySignal] = []

    for anomalia in report.anomalies:
        sinais.append(
            QualitySignal(
                row_index=anomalia.row_index,
                column_name=anomalia.column_name,
                category="PARSE_ERROR",
                severity="ALTA",
                raw_value=anomalia.raw_value,
                detail=f"Esperado '{anomalia.expected_type}': {anomalia.reason}",
            )
        )

    for col in report.columns:
        for promo in col.promotions:
            sinais.append(
                QualitySignal(
                    row_index=promo.row_index,
                    column_name=promo.column_name,
                    category="TYPE_PROMOTION",
                    severity="BAIXA",
                    raw_value=promo.trigger_value,
                    detail=f"Promocao '{promo.from_type}' -> '{promo.to_type}' ({promo.reason}).",
                )
            )

    if report.padded_row_indices:
        for r_idx in report.padded_row_indices:
            sinais.append(
                QualitySignal(
                    row_index=r_idx,
                    column_name="*",
                    category="NULL_PADDING",
                    severity="MEDIA",
                    raw_value="",
                    detail="Linha com menos colunas que o esperado; campos ausentes preenchidos com nulo.",
                )
            )
    elif report.padded_rows_count > 0:
        sinais.append(
            QualitySignal(
                row_index=None,
                column_name="*",
                category="NULL_PADDING",
                severity="MEDIA",
                raw_value=str(report.padded_rows_count),
                detail=f"{report.padded_rows_count} linha(s) com menos colunas preenchidas com nulo.",
            )
        )

    if report.extra_columns_row_indices:
        for r_idx in report.extra_columns_row_indices:
            sinais.append(
                QualitySignal(
                    row_index=r_idx,
                    column_name="*",
                    category="EXTRA_COLUMNS",
                    severity="ALTA",
                    raw_value="",
                    detail="Linha com colunas excedentes truncadas.",
                )
            )
    elif report.extra_columns_rows_count > 0:
        sinais.append(
            QualitySignal(
                row_index=None,
                column_name="*",
                category="EXTRA_COLUMNS",
                severity="ALTA",
                raw_value=str(report.extra_columns_rows_count),
                detail=f"{report.extra_columns_rows_count} linha(s) com colunas excedentes truncadas.",
            )
        )

    return sinais


def _detectar_linhas_duplicadas(
    tabela: TypedTable,
) -> tuple[int, set[int], list[QualitySignal]]:
    """Identifica linhas exatamente duplicadas aplicando teto de sinais emitidos."""
    duplicate_row_count = 0
    indices_linhas_duplicadas: set[int] = set()
    vistos_linhas: dict[tuple[str, ...], int] = {}
    sinais: list[QualitySignal] = []

    for r_idx, raw_row in enumerate(tabela.raw_rows):
        chave = tuple((raw_row.get(col_name) or "").strip() for col_name in tabela.columns)
        if chave in vistos_linhas:
            duplicate_row_count += 1
            indices_linhas_duplicadas.add(r_idx)
            if len(sinais) < MAX_DUPLICATE_SIGNALS:
                sinais.append(
                    QualitySignal(
                        row_index=r_idx,
                        column_name="*",
                        category="DUPLICATE_ROW",
                        severity="MEDIA",
                        raw_value="",
                        detail=f"Linha duplicada exata do registro {vistos_linhas[chave] + 1}.",
                    )
                )
        else:
            vistos_linhas[chave] = r_idx

    return duplicate_row_count, indices_linhas_duplicadas, sinais


def _calcular_metricas_e_outliers(
    col_name: str,
    pares_nao_nulos: list[tuple[int, Any]],
    raw_rows: tuple[dict[str, str], ...],
    max_outlier_signals_per_column: int,
) -> tuple[str, str, float, float, float, float, int, list[QualitySignal]]:
    """Calcula estatisticas descritivas e sinais limitados de outliers para coluna metric."""
    pares_float = [(r_idx, float(val)) for r_idx, val in pares_nao_nulos]
    nums = [val for _, val in pares_float]
    min_num = min(nums)
    max_num = max(nums)
    sum_num = sum(nums)
    mean_num = statistics.fmean(nums)
    median_num = statistics.median(nums)
    stdev_num = statistics.stdev(nums) if len(nums) >= 2 else 0.0

    outliers = _detectar_outliers_indices(pares_float, stdev_num, median_num)
    outlier_count = len(outliers)
    if outlier_count > max_outlier_signals_per_column:
        outliers_ordenados = sorted(
            outliers,
            key=lambda item: (-abs(item[1] - median_num), item[0]),
        )
        outliers_exportados = sorted(
            outliers_ordenados[:max_outlier_signals_per_column],
            key=lambda item: item[0],
        )
    else:
        outliers_exportados = outliers

    sinais: list[QualitySignal] = []
    for r_idx, _, detail in outliers_exportados:
        sinais.append(
            QualitySignal(
                row_index=r_idx,
                column_name=col_name,
                category="OUTLIER",
                severity="MEDIA",
                raw_value=raw_rows[r_idx].get(col_name, ""),
                detail=detail,
            )
        )

    if outlier_count > max_outlier_signals_per_column:
        sinais.append(
            QualitySignal(
                row_index=None,
                column_name=col_name,
                category="OUTLIER_SUMMARY",
                severity="BAIXA",
                raw_value=str(outlier_count),
                detail=(
                    f"{outlier_count} outliers detectados; exibidos os "
                    f"{max_outlier_signals_per_column} mais extremos."
                ),
            )
        )

    return (
        str(min_num),
        str(max_num),
        round(sum_num, 4),
        round(mean_num, 4),
        round(median_num, 4),
        round(stdev_num, 4),
        outlier_count,
        sinais,
    )


def _resumir_dimensao(
    col_name: str,
    valores_nao_nulos: list[Any],
    top_n_categories: int,
) -> list[CategoryFrequency]:
    """Agrega frequencias Top-N e bucket (Outros) para uma coluna categorica."""
    textos_dim = [
        ("Verdadeiro" if v is True else "Falso") if isinstance(v, bool) else str(v).strip()
        for v in valores_nao_nulos
    ]
    contagem = Counter(textos_dim)
    ordenados = sorted(contagem.items(), key=lambda item: (-item[1], item[0]))
    total_validos = len(textos_dim)

    principais = ordenados[:top_n_categories]
    restantes = ordenados[top_n_categories:]
    resumo: list[CategoryFrequency] = [
        CategoryFrequency(
            column_name=col_name,
            category_value=cat_val,
            count=qtd,
            percentage=round((qtd / total_validos) * 100, 2),
            rank=rank_idx,
        )
        for rank_idx, (cat_val, qtd) in enumerate(principais, start=1)
    ]
    if restantes:
        soma_rest = sum(qtd for _, qtd in restantes)
        resumo.append(
            CategoryFrequency(
                column_name=col_name,
                category_value="(Outros)",
                count=soma_rest,
                percentage=round((soma_rest / total_validos) * 100, 2),
                rank=len(principais) + 1,
            )
        )
    return resumo


def perfilar_tabela(
    tabela: TypedTable,
    top_n_categories: int = TOP_N_CATEGORIES,
    max_outlier_signals_per_column: int = MAX_OUTLIER_SIGNALS_PER_COLUMN,
) -> DatasetProfile:
    """Constroi o perfil estrutural completo e sinais de qualidade de uma TypedTable."""
    report = tabela.report
    total_rows = len(tabela.typed_rows)
    total_columns = len(tabela.columns)

    total_cells = total_rows * total_columns
    total_nulls = sum(col.null_count for col in report.columns)
    completeness_rate = (
        round((total_cells - total_nulls) / total_cells, 4)
        if total_cells > 0
        else 1.0
    )

    quality_signals = _coletar_sinais_fisicos(report)
    duplicate_row_count, indices_linhas_duplicadas, sinais_duplicados = _detectar_linhas_duplicadas(
        tabela
    )
    quality_signals.extend(sinais_duplicados)

    analytical_columns: list[AnalyticalColumnProfile] = []
    dimension_summaries: list[CategoryFrequency] = []

    for col in report.columns:
        col_name = col.sanitized_name
        pares_nao_nulos = [
            (r_idx, tabela.typed_rows[r_idx].get(col_name))
            for r_idx in range(total_rows)
            if tabela.typed_rows[r_idx].get(col_name) is not None
        ]
        valores_nao_nulos = [val for _, val in pares_nao_nulos]

        valores_para_papel = (
            [
                val
                for r_idx, val in pares_nao_nulos
                if r_idx not in indices_linhas_duplicadas
            ]
            if col.inferred_type == "integer" and indices_linhas_duplicadas
            else valores_nao_nulos
        )
        role = classificar_papel_analitico(col, valores_para_papel, col.index)
        null_rate = round(col.null_count / total_rows, 4) if total_rows > 0 else 0.0
        distinct_count = len(set(valores_nao_nulos))
        uniqueness_rate = (
            round(distinct_count / len(valores_nao_nulos), 4)
            if valores_nao_nulos
            else 0.0
        )

        if role == "empty":
            quality_signals.append(
                QualitySignal(
                    row_index=None,
                    column_name=col_name,
                    category="EMPTY_COLUMN",
                    severity="MEDIA",
                    raw_value="",
                    detail="Coluna 100% nula ou vazia em todo o conjunto.",
                )
            )
        elif null_rate >= HIGH_NULL_RATE_THRESHOLD:
            sev = "ALTA" if null_rate >= 0.70 else "MEDIA"
            quality_signals.append(
                QualitySignal(
                    row_index=None,
                    column_name=col_name,
                    category="HIGH_NULL_RATE",
                    severity=sev,
                    raw_value=f"{null_rate:.2%}",
                    detail=f"Taxa de nulos elevada: {col.null_count}/{total_rows} ({null_rate:.2%}).",
                )
            )

        min_val: str | None = None
        max_val: str | None = None
        sum_val: float | None = None
        mean_val: float | None = None
        median_val: float | None = None
        stdev_val: float | None = None
        outlier_count = 0

        if role == "metric" and valores_nao_nulos:
            (
                min_val,
                max_val,
                sum_val,
                mean_val,
                median_val,
                stdev_val,
                outlier_count,
                sinais_metric,
            ) = _calcular_metricas_e_outliers(
                col_name,
                pares_nao_nulos,
                tabela.raw_rows,
                max_outlier_signals_per_column,
            )
            quality_signals.extend(sinais_metric)
        elif role == "temporal" and valores_nao_nulos:
            min_val = min(valores_nao_nulos).isoformat()
            max_val = max(valores_nao_nulos).isoformat()
        elif role == "dimension" and valores_nao_nulos:
            dimension_summaries.extend(
                _resumir_dimensao(col_name, valores_nao_nulos, top_n_categories)
            )

        eliminados_unicos = tuple(
            dict.fromkeys(e.candidate_type for e in col.eliminated_candidates)
        )
        analytical_columns.append(
            AnalyticalColumnProfile(
                index=col.index,
                original_name=col.original_name,
                sanitized_name=col_name,
                inferred_type=col.inferred_type,
                detected_format=col.detected_format,
                analytical_role=role,
                total_rows=total_rows,
                null_count=col.null_count,
                null_rate=null_rate,
                distinct_count=distinct_count,
                uniqueness_rate=uniqueness_rate,
                min_value=min_val,
                max_value=max_val,
                sum_value=sum_val,
                mean_value=mean_val,
                median_value=median_val,
                stdev_value=stdev_val,
                outlier_count=outlier_count,
                parse_anomaly_count=col.conversion_errors,
                eliminated_candidates=eliminados_unicos,
            )
        )

    return DatasetProfile(
        source_name=report.source_name,
        total_rows=total_rows,
        total_columns=total_columns,
        completeness_rate=completeness_rate,
        duplicate_row_count=duplicate_row_count,
        columns=tuple(analytical_columns),
        dimension_summaries=tuple(dimension_summaries),
        quality_signals=tuple(quality_signals),
        sniff_report=report,
    )


def gerar_linhas_exportacao_agnostica(
    tabela: TypedTable,
    perfil: DatasetProfile,
) -> list[dict[str, str]]:
    """Prepara linhas tipadas e sinais de qualidade por registro para exportacao CSV."""
    sinais_por_linha: dict[int, list[str]] = {}
    linhas_criticas: set[int] = set()
    for sig in perfil.quality_signals:
        if sig.row_index is None:
            continue
        if sig.category in CRITICAL_SIGNAL_CATEGORIES:
            linhas_criticas.add(sig.row_index)
        texto_sig = (
            f"{sig.category} ({sig.column_name}): {sig.detail}"
            if sig.column_name and sig.column_name != "*"
            else f"{sig.category}: {sig.detail}"
        )
        sinais_por_linha.setdefault(sig.row_index, []).append(texto_sig)

    celulas_parse_error = {
        (a.row_index, a.column_name) for a in tabela.report.anomalies
    }

    linhas_exportacao: list[dict[str, str]] = []
    for idx, typed_row in enumerate(tabela.typed_rows):
        linha_out: dict[str, str] = {}
        colunas_nulas: list[str] = []

        for col in tabela.columns:
            if (idx, col) in celulas_parse_error:
                linha_out[col] = tabela.raw_rows[idx].get(col, "").strip()
                continue

            val = typed_row.get(col)
            if val is None:
                linha_out[col] = ""
                colunas_nulas.append(col)
            elif isinstance(val, bool):
                linha_out[col] = "true" if val else "false"
            elif hasattr(val, "isoformat"):
                linha_out[col] = val.isoformat()
            elif isinstance(val, str):
                linha_out[col] = val.strip()
            else:
                linha_out[col] = str(val)

        qtd_nulos_linha = len(colunas_nulas)
        sinais_linha = list(sinais_por_linha.get(idx, []))
        if colunas_nulas:
            sinais_linha.append(
                f"NULL_VALUES ({', '.join(colunas_nulas)}): {qtd_nulos_linha} campo(s) vazio(s)."
            )

        if idx in linhas_criticas:
            status_qualidade = "CRITICO"
        elif sinais_linha:
            status_qualidade = "ALERTA"
        else:
            status_qualidade = "OK"

        linha_out["qtd_nulos_linha"] = str(qtd_nulos_linha)
        linha_out["status_qualidade"] = status_qualidade
        linha_out["sinais_qualidade"] = " | ".join(sinais_linha)
        linhas_exportacao.append(linha_out)

    return linhas_exportacao
