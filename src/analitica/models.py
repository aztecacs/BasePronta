from dataclasses import asdict, dataclass
from typing import Any

from sniffer.models import SniffReport


@dataclass(frozen=True)
class CategoryFrequency:
    """Frequencia de uma categoria dentro de uma coluna classificada como dimension."""

    column_name: str
    category_value: str
    count: int
    percentage: float
    rank: int


@dataclass(frozen=True)
class QualitySignal:
    """Sinal estrutural ou de qualidade detectado sobre o conjunto de dados."""

    row_index: int | None
    column_name: str
    category: str
    severity: str
    raw_value: str
    detail: str


@dataclass(frozen=True)
class AnalyticalColumnProfile:
    """Perfil analitico agnostico de uma coluna (papel, estatisticas e qualidade)."""

    index: int
    original_name: str
    sanitized_name: str
    inferred_type: str
    detected_format: str | None
    analytical_role: str
    total_rows: int
    null_count: int
    null_rate: float
    distinct_count: int
    uniqueness_rate: float
    min_value: str | None
    max_value: str | None
    sum_value: float | None
    mean_value: float | None
    median_value: float | None
    stdev_value: float | None
    outlier_count: int
    parse_anomaly_count: int
    eliminated_candidates: tuple[str, ...]


@dataclass(frozen=True)
class DatasetProfile:
    """Resumo analitico completo e agnostico ao dominio de uma tabela tipada."""

    source_name: str
    total_rows: int
    total_columns: int
    completeness_rate: float
    duplicate_row_count: int
    columns: tuple[AnalyticalColumnProfile, ...]
    dimension_summaries: tuple[CategoryFrequency, ...]
    quality_signals: tuple[QualitySignal, ...]
    sniff_report: SniffReport

    def to_dict(self) -> dict[str, Any]:
        """Serializa o perfil analitico completo em dicionario padrao."""
        return asdict(self)
