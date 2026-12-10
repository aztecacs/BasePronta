from pathlib import Path

from .decoder import (
    decodificar_bytes,
    normalizar_quebras_linha,
    remover_ruido_inicial,
)
from .dialect import detectar_dialeto, parse_texto_csv
from .header import detectar_cabecalho, sanitizar_colunas
from .models import (
    CandidateElimination,
    ColumnMapping,
    ColumnProfile,
    DialectCandidateScore,
    DialectSpec,
    ParseAnomaly,
    SniffConfig,
    SniffReport,
    TypedTable,
    TypePromotion,
)
from .standardize import padronizar_csv_rfc4180, padronizar_csv_rfc4180_bytes
from .types import inferir_coluna_amostra, pode_parsear_como, refinar_e_converter_tabela

__all__ = [
    "CandidateElimination",
    "ColumnMapping",
    "ColumnProfile",
    "DialectCandidateScore",
    "DialectSpec",
    "ParseAnomaly",
    "SniffConfig",
    "SniffReport",
    "TypedTable",
    "TypePromotion",
    "padronizar_csv_rfc4180",
    "padronizar_csv_rfc4180_bytes",
    "sniff_csv_bytes",
    "sniff_csv_file",
    "sniff_csv_text",
]


def _executar_pipeline_texto(
    texto_bruto: str,
    encoding_detectado: str,
    file_size_bytes: int,
    source_name: str,
    config: SniffConfig | None = None,
) -> TypedTable:
    cfg = config or SniffConfig()

    texto_norm, original_newline = normalizar_quebras_linha(texto_bruto)
    texto_util, skip_rows, warnings = remover_ruido_inicial(texto_norm, cfg)

    dialect = detectar_dialeto(
        texto_util=texto_util,
        encoding=encoding_detectado,
        original_newline=original_newline,
        skip_rows=skip_rows,
        config=cfg,
    )

    rows, malformed_full = parse_texto_csv(
        texto_util,
        delimiter=dialect.delimiter,
        quotechar=dialect.quotechar,
        escapechar=dialect.escapechar,
        doublequote=dialect.doublequote,
    )
    if malformed_full > 0:
        warnings.append(
            f"Detectada(s) {malformed_full} linha(s) com erro de parsing estrutural no arquivo completo."
        )

    if not rows:
        report = SniffReport(
            source_name=source_name,
            file_size_bytes=file_size_bytes,
            dialect=dialect,
            has_header=bool(cfg.has_header) if cfg.has_header is not None else False,
            header_confidence=1.0 if cfg.has_header is not None else 0.0,
            header_reason="arquivo_sem_linhas",
            column_mappings=(),
            columns=(),
            total_rows_read=0,
            sample_rows_used=0,
            full_scan_performed=True,
            padded_rows_count=0,
            extra_columns_rows_count=0,
            anomalies=(),
            warnings=tuple(warnings),
        )
        return TypedTable(columns=(), typed_rows=(), raw_rows=(), report=report)

    total_rows_read = len(rows)
    full_scan_performed = (
        total_rows_read <= cfg.full_scan_threshold_rows
        or dialect.confidence < cfg.low_confidence_threshold
    )
    sample_rows_used = (
        total_rows_read if full_scan_performed else min(cfg.sample_size, total_rows_read)
    )
    if not full_scan_performed:
        warnings.append(
            f"Inferencia inicial baseada em amostra de {sample_rows_used} linhas com refinamento completo posterior."
        )
    elif total_rows_read > cfg.sample_size:
        warnings.append(
            "Amostra expandida para varredura completa devido ao tamanho ou confianca do dialeto."
        )

    num_colunas = max(dialect.column_count, len(rows[0]))
    padded_rows_count = 0
    extra_columns_rows_count = 0
    padded_raw_indices: list[int] = []
    extra_raw_indices: list[int] = []
    rows_normalizadas: list[list[str]] = []

    for raw_idx, row in enumerate(rows):
        if len(row) < num_colunas:
            padded_rows_count += 1
            padded_raw_indices.append(raw_idx)
            rows_normalizadas.append(list(row) + [""] * (num_colunas - len(row)))
        elif len(row) > num_colunas:
            extra_columns_rows_count += 1
            extra_raw_indices.append(raw_idx)
            rows_normalizadas.append(list(row[:num_colunas]))
        else:
            rows_normalizadas.append(list(row))

    if padded_rows_count > 0:
        warnings.append(
            f"Aplicado preenchimento nulo (null_padding) em {padded_rows_count} linha(s) com menos colunas."
        )
    if extra_columns_rows_count > 0:
        warnings.append(
            f"Encontradas {extra_columns_rows_count} linha(s) com colunas excedentes (truncadas em {num_colunas} colunas)."
        )

    amostra_linhas = rows_normalizadas[:sample_rows_used]
    has_header, header_confidence, header_reason = detectar_cabecalho(
        amostra_linhas,
        cfg,
        inferir_tipo_coluna_fn=inferir_coluna_amostra,
        pode_parsear_como_fn=pode_parsear_como,
    )

    if has_header:
        nomes_brutos: list[str] | None = rows_normalizadas[0]
        linhas_dados = rows_normalizadas[1:]
    else:
        nomes_brutos = None
        linhas_dados = rows_normalizadas

    mappings = sanitizar_colunas(nomes_brutos, num_colunas)
    amostra_dados_count = min(
        len(linhas_dados),
        max(1, sample_rows_used - (1 if has_header else 0)),
    )

    typed_rows, raw_rows, col_profiles, anomalies = refinar_e_converter_tabela(
        linhas_dados=linhas_dados,
        mappings=mappings,
        sample_rows_count=amostra_dados_count,
        config=cfg,
    )

    if anomalies:
        warnings.append(
            f"Registradas {len(anomalies)} anomalia(s) de conversao de tipo durante o refinamento."
        )

    offset_dados = 1 if has_header else 0
    padded_row_indices = tuple(
        idx - offset_dados for idx in padded_raw_indices if idx >= offset_dados
    )
    extra_columns_row_indices = tuple(
        idx - offset_dados for idx in extra_raw_indices if idx >= offset_dados
    )

    report = SniffReport(
        source_name=source_name,
        file_size_bytes=file_size_bytes,
        dialect=dialect,
        has_header=has_header,
        header_confidence=header_confidence,
        header_reason=header_reason,
        column_mappings=mappings,
        columns=col_profiles,
        total_rows_read=len(linhas_dados),
        sample_rows_used=amostra_dados_count,
        full_scan_performed=full_scan_performed,
        padded_rows_count=padded_rows_count,
        extra_columns_rows_count=extra_columns_rows_count,
        anomalies=anomalies,
        warnings=tuple(warnings),
        padded_row_indices=padded_row_indices,
        extra_columns_row_indices=extra_columns_row_indices,
    )

    columns = tuple(m.sanitized_name for m in mappings)
    return TypedTable(
        columns=columns,
        typed_rows=typed_rows,
        raw_rows=raw_rows,
        report=report,
    )


def sniff_csv_bytes(
    conteudo_bytes: bytes,
    source_name: str = "<memory>",
    config: SniffConfig | None = None,
) -> TypedTable:
    """Executa deteccao completa de dialeto, cabecalho e tipos sobre bytes CSV."""
    cfg = config or SniffConfig()
    texto, encoding_detectado = decodificar_bytes(
        conteudo_bytes,
        encoding_override=cfg.encoding,
    )
    return _executar_pipeline_texto(
        texto_bruto=texto,
        encoding_detectado=encoding_detectado,
        file_size_bytes=len(conteudo_bytes),
        source_name=source_name,
        config=cfg,
    )


def sniff_csv_text(
    conteudo: str,
    source_name: str = "<memory>",
    config: SniffConfig | None = None,
    encoding: str = "utf-8",
) -> TypedTable:
    """Executa deteccao completa de dialeto, cabecalho e tipos sobre texto CSV."""
    return _executar_pipeline_texto(
        texto_bruto=conteudo,
        encoding_detectado=encoding,
        file_size_bytes=len(conteudo.encode("utf-8", errors="replace")),
        source_name=source_name,
        config=config,
    )


def sniff_csv_file(
    caminho_arquivo: Path,
    config: SniffConfig | None = None,
) -> TypedTable:
    """Le um arquivo CSV em disco e retorna sua TypedTable com SniffReport."""
    if not caminho_arquivo.exists():
        raise FileNotFoundError(f"Arquivo nao encontrado: {caminho_arquivo}")

    conteudo_bytes = caminho_arquivo.read_bytes()
    return sniff_csv_bytes(
        conteudo_bytes=conteudo_bytes,
        source_name=caminho_arquivo.name,
        config=config,
    )
