from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SniffConfig:
    """Configuracao deterministica e overrides opcionais da camada fisica do CSV."""

    sample_size: int = 200
    max_sample_chars: int = 65536
    full_scan_threshold_rows: int = 1000
    low_confidence_threshold: float = 0.85
    use_type_score_pruning: bool = True
    candidate_delimiters: tuple[str, ...] = (",", ";", "\t", "|")
    candidate_quotechars: tuple[str | None, ...] = ('"', "'", None)
    candidate_escapechars: tuple[str | None, ...] = (None, "\\")
    null_tokens: frozenset[str] = frozenset(
        {"", "na", "n/a", "null", "none", "nan", "-", "--"}
    )
    comment_prefixes: tuple[str, ...] = ("#", "//", "/*")
    allow_null_padding: bool = True
    strict_types: bool = False
    error_tolerance_ratio: float = 0.10
    prefer_day_first: bool = True
    encoding: str | None = None
    delimiter: str | None = None
    quotechar: str | None = None
    escapechar: str | None = None
    has_header: bool | None = None
    null_padding: bool | None = None
    skip_rows: int | None = None
    type_overrides: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DialectCandidateScore:
    """Resultado de avaliacao de uma hipotese candidata de dialeto."""

    delimiter: str
    quotechar: str | None
    escapechar: str | None
    doublequote: bool
    null_padding: bool
    column_count_mode: int
    consistency_ratio: float
    malformed_rows: int
    score: float
    pattern_score: float = 0.0
    type_score: float | None = None
    pruned: bool = False


@dataclass(frozen=True)
class DialectSpec:
    """Especificacao fisica detectada (ou forcada via override) para o CSV."""

    encoding: str
    original_newline: str
    newline_normalized: str
    delimiter: str
    quotechar: str | None
    escapechar: str | None
    doublequote: bool
    null_padding: bool
    skip_rows: int
    column_count: int
    confidence: float
    overrides_applied: tuple[str, ...]
    candidates_evaluated: tuple[DialectCandidateScore, ...]


@dataclass(frozen=True)
class ColumnMapping:
    """Mapeamento auditavel entre nome original do cabecalho e nome sanitizado."""

    index: int
    original_name: str
    sanitized_name: str
    was_generated: bool
    was_deduplicated: bool


@dataclass(frozen=True)
class CandidateElimination:
    """Registro do motivo pelo qual um tipo candidato foi descartado na amostra."""

    candidate_type: str
    row_index: int
    sample_value: str
    reason: str


@dataclass(frozen=True)
class ParseAnomaly:
    """Ocorrencia de falha de conversao registrada durante o refinamento."""

    row_index: int
    column_name: str
    raw_value: str
    expected_type: str
    reason: str


@dataclass(frozen=True)
class TypePromotion:
    """Registro de promocao de tipo fisico durante a varredura em escala."""

    column_name: str
    from_type: str
    to_type: str
    row_index: int
    trigger_value: str
    reason: str


@dataclass(frozen=True)
class ColumnProfile:
    """Perfil fisico inferido para uma coluna apos amostragem e refinamento."""

    index: int
    original_name: str
    sanitized_name: str
    inferred_type: str
    detected_format: str | None
    nullable: bool
    null_count: int
    non_null_count: int
    all_null: bool
    eliminated_candidates: tuple[CandidateElimination, ...]
    promotions: tuple[TypePromotion, ...]
    conversion_errors: int


@dataclass(frozen=True)
class SniffReport:
    """Relatorio completo e rastreavel das decisoes fisicas da ingestao."""

    source_name: str
    file_size_bytes: int
    dialect: DialectSpec
    has_header: bool
    header_confidence: float
    header_reason: str
    column_mappings: tuple[ColumnMapping, ...]
    columns: tuple[ColumnProfile, ...]
    total_rows_read: int
    sample_rows_used: int
    full_scan_performed: bool
    padded_rows_count: int
    extra_columns_rows_count: int
    anomalies: tuple[ParseAnomaly, ...]
    warnings: tuple[str, ...]
    padded_row_indices: tuple[int, ...] = ()
    extra_columns_row_indices: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serializa o relatorio completo em dicionario padrao."""
        return asdict(self)


@dataclass(frozen=True)
class TypedTable:
    """Tabela tipada produzida pelo Sniffer junto com linhas brutas e relatorio."""

    columns: tuple[str, ...]
    typed_rows: tuple[dict[str, Any], ...]
    raw_rows: tuple[dict[str, str], ...]
    report: SniffReport
