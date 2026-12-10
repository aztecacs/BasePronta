from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from .models import (
    CandidateElimination,
    ColumnMapping,
    ColumnProfile,
    ParseAnomaly,
    SniffConfig,
    TypePromotion,
)

CANDIDATE_TYPES: tuple[str, ...] = (
    "boolean",
    "integer",
    "decimal",
    "date",
    "datetime",
    "string",
)

_TRUE_TOKENS = frozenset({"true", "sim", "s", "yes", "y", "verdadeiro"})
_FALSE_TOKENS = frozenset({"false", "nao", "não", "n", "no", "falso"})

_RE_INT = re.compile(r"^[+-]?\d+$")
_RE_MOEDA = re.compile(r"^\s*(?:US\$|R\$|USD|BRL|EUR|GBP|\$|€|£)\s*", re.IGNORECASE)
_RE_MILHAR_BR = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$")
_RE_DECIMAL_BR = re.compile(r"^[+-]?\d+,\d+$")
_RE_MILHAR_US = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_RE_DECIMAL_PONTO = re.compile(r"^[+-]?\d+\.\d+$")
_RE_CIENTIFICO = re.compile(r"^[+-]?\d+(?:\.\d+)?[eE][+-]?\d+$")

_FORMATOS_DATA: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m/%d/%Y",
)

_FORMATOS_HORA: tuple[str, ...] = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
)


def eh_nulo(valor: str, null_tokens: frozenset[str]) -> bool:
    return (valor or "").strip().lower() in null_tokens


def _tem_zero_a_esquerda(texto_numerico: str) -> bool:
    sem_sinal = texto_numerico.lstrip("+-")
    return len(sem_sinal) > 1 and sem_sinal.startswith("0")


def parse_boolean(valor: str) -> tuple[bool, bool | None, bool]:
    """Retorna (sucesso, valor_bool, eh_token_textual)."""
    limpo = (valor or "").strip().lower()
    if limpo in _TRUE_TOKENS:
        return True, True, True
    if limpo in _FALSE_TOKENS:
        return True, False, True
    if limpo == "1":
        return True, True, False
    if limpo == "0":
        return True, False, False
    return False, None, False


def parse_integer(valor: str) -> tuple[bool, int | None]:
    """Parseia inteiro preservando codigos com zero a esquerda como string."""
    limpo = (valor or "").strip()
    if not _RE_INT.match(limpo):
        return False, None
    if _tem_zero_a_esquerda(limpo):
        return False, None
    return True, int(limpo)


def parse_decimal(
    valor: str,
    formato_forcado: str | None = None,
) -> tuple[bool, Decimal | None, str | None]:
    """Parseia decimais nos formatos BR, US, plano ou cientifico."""
    texto = _RE_MOEDA.sub("", valor or "").strip()
    if not texto:
        return False, None, None

    ambos_sep = "," in texto and "." in texto

    if _RE_INT.match(texto):
        if _tem_zero_a_esquerda(texto):
            return False, None, None
        norm = texto
        fmt = "plain"
    elif (ambos_sep or formato_forcado != "us_decimal") and _RE_MILHAR_BR.match(texto):
        norm = texto.replace(".", "").replace(",", ".")
        fmt = "br_decimal"
    elif formato_forcado != "us_decimal" and _RE_DECIMAL_BR.match(texto):
        norm = texto.replace(",", ".")
        fmt = "br_decimal"
    elif (ambos_sep or formato_forcado != "br_decimal") and _RE_MILHAR_US.match(texto):
        norm = texto.replace(",", "")
        fmt = "us_decimal"
    elif _RE_DECIMAL_PONTO.match(texto):
        norm = texto
        fmt = "plain"
    elif _RE_CIENTIFICO.match(texto):
        norm = texto
        fmt = "scientific"
    else:
        return False, None, None

    try:
        dec = Decimal(norm)
    except InvalidOperation:
        return False, None, None

    if not dec.is_finite():
        return False, None, None
    return True, dec, fmt


def _desambiguar_barras(
    valores: list[str],
    prefer_day_first: bool,
) -> str:
    pode_dmy = True
    pode_mdy = True
    for val in valores:
        limpo = (val or "").strip()
        if "/" not in limpo or len(limpo) > 10:
            continue
        partes = limpo.split("/")
        if len(partes) != 3 or len(partes[0]) == 4:
            continue
        try:
            p1, p2 = int(partes[0]), int(partes[1])
        except ValueError:
            continue
        if p1 > 12:
            pode_mdy = False
        if p2 > 12:
            pode_dmy = False

    if pode_dmy and not pode_mdy:
        return "%d/%m/%Y"
    if pode_mdy and not pode_dmy:
        return "%m/%d/%Y"
    return "%d/%m/%Y" if prefer_day_first else "%m/%d/%Y"


def detectar_formato_data_coluna(
    valores: list[str],
    null_tokens: frozenset[str],
    prefer_day_first: bool = True,
) -> str | None:
    """Identifica o formato de data predominante ou misto de uma coluna na amostra."""
    nao_nulos = [(v or "").strip() for v in valores if not eh_nulo(v, null_tokens)]
    if not nao_nulos:
        return None

    formato_barras = _desambiguar_barras(nao_nulos, prefer_day_first)
    ordem = ("%Y-%m-%d", "%Y/%m/%d", formato_barras, "%d-%m-%Y")
    for fmt in ordem:
        if all(_parse_data_com_formato(v, fmt) is not None for v in nao_nulos):
            return fmt

    if all(parse_date(v, prefer_day_first=prefer_day_first)[0] for v in nao_nulos):
        return "mixed_date"
    return None


def _parse_data_com_formato(texto: str, fmt: str) -> date | None:
    try:
        return datetime.strptime(texto, fmt).date()
    except ValueError:
        return None


def parse_date(
    valor: str,
    formato_forcado: str | None = None,
    prefer_day_first: bool = True,
) -> tuple[bool, date | None, str | None]:
    texto = (valor or "").strip()
    if not texto:
        return False, None, None

    if formato_forcado in _FORMATOS_DATA:
        dt = _parse_data_com_formato(texto, formato_forcado)
        return (True, dt, formato_forcado) if dt is not None else (False, None, None)

    ordem = (
        ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y")
        if prefer_day_first
        else ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%m-%Y")
    )
    for fmt in ordem:
        dt = _parse_data_com_formato(texto, fmt)
        if dt is not None:
            return True, dt, fmt
    return False, None, None


def parse_datetime(
    valor: str,
    formato_forcado: str | None = None,
    prefer_day_first: bool = True,
) -> tuple[bool, datetime | None, str | None]:
    texto = (valor or "").strip()
    if not texto:
        return False, None, None

    if formato_forcado and formato_forcado in _FORMATOS_HORA:
        try:
            return True, datetime.strptime(texto, formato_forcado), formato_forcado
        except ValueError:
            pass

    for fmt in _FORMATOS_HORA:
        try:
            return True, datetime.strptime(texto, fmt), fmt
        except ValueError:
            continue

    # Suporta ISO-8601 com 'Z' ou offset de fuso horario (ex.: 2026-12-09T14:30:00Z)
    if ("T" in texto or " " in texto) and (texto.endswith("Z") or "+" in texto[10:] or "-" in texto[11:]):
        iso_norm = texto[:-1] + "+00:00" if texto.endswith("Z") else texto
        try:
            return True, datetime.fromisoformat(iso_norm), "iso8601"
        except ValueError:
            pass

    ok_d, d_val, fmt_d = parse_date(
        texto,
        formato_forcado=formato_forcado if formato_forcado in _FORMATOS_DATA else None,
        prefer_day_first=prefer_day_first,
    )
    if ok_d and d_val is not None:
        return True, datetime(d_val.year, d_val.month, d_val.day), fmt_d

    return False, None, None


def pode_parsear_como(
    valor: str,
    tipo: str,
    formato: str | None,
    config: SniffConfig,
) -> bool:
    if eh_nulo(valor, config.null_tokens):
        return True
    if tipo == "boolean":
        return parse_boolean(valor)[0]
    if tipo == "integer":
        return parse_integer(valor)[0]
    if tipo == "decimal":
        return parse_decimal(valor, formato_forcado=formato)[0]
    if tipo == "date":
        return parse_date(valor, formato_forcado=formato, prefer_day_first=config.prefer_day_first)[0]
    if tipo == "datetime":
        return parse_datetime(valor, formato_forcado=formato, prefer_day_first=config.prefer_day_first)[0]
    return True


def _converter_celula(
    valor: str,
    tipo: str,
    formato: str | None,
    config: SniffConfig,
) -> tuple[bool, Any, str | None]:
    if eh_nulo(valor, config.null_tokens):
        return True, None, None

    if tipo == "boolean":
        ok, val, _ = parse_boolean(valor)
        return ok, val, (None if ok else "token_booleano_invalido")
    if tipo == "integer":
        ok, val = parse_integer(valor)
        return ok, val, (None if ok else "inteiro_invalido_ou_zero_a_esquerda")
    if tipo == "decimal":
        ok, val, _ = parse_decimal(valor, formato_forcado=formato)
        return ok, val, (None if ok else "decimal_invalido")
    if tipo == "date":
        ok, val, _ = parse_date(
            valor,
            formato_forcado=formato,
            prefer_day_first=config.prefer_day_first,
        )
        return ok, val, (None if ok else "data_invalida")
    if tipo == "datetime":
        ok, val, _ = parse_datetime(
            valor,
            formato_forcado=formato,
            prefer_day_first=config.prefer_day_first,
        )
        return ok, val, (None if ok else "datetime_invalido")

    return True, valor, None


def inferir_coluna_amostra(
    valores_amostra: list[str],
    config: SniffConfig,
) -> tuple[str, str | None, list[CandidateElimination]]:
    """Infere o tipo fisico da coluna na amostra por eliminacao de candidatos."""
    nao_nulos = [
        (idx, val)
        for idx, val in enumerate(valores_amostra)
        if not eh_nulo(val, config.null_tokens)
    ]
    if not nao_nulos:
        return "string", None, []

    ativos = list(CANDIDATE_TYPES)
    eliminacoes: list[CandidateElimination] = []
    viu_token_bool_textual = False
    formatos_dec: list[str] = []
    formato_data_pref = _desambiguar_barras(
        [v for _, v in nao_nulos],
        config.prefer_day_first,
    )

    for idx, val in nao_nulos:
        novos_ativos: list[str] = []
        for cand in ativos:
            if cand == "boolean":
                ok, _, eh_textual = parse_boolean(val)
                if ok:
                    if eh_textual:
                        viu_token_bool_textual = True
                    novos_ativos.append(cand)
                else:
                    eliminacoes.append(
                        CandidateElimination(
                            candidate_type="boolean",
                            row_index=idx,
                            sample_value=val,
                            reason="valor_nao_booleano",
                        )
                    )
            elif cand == "integer":
                ok, _ = parse_integer(val)
                if ok:
                    novos_ativos.append(cand)
                else:
                    eliminacoes.append(
                        CandidateElimination(
                            candidate_type="integer",
                            row_index=idx,
                            sample_value=val,
                            reason="nao_inteiro_ou_zero_a_esquerda",
                        )
                    )
            elif cand == "decimal":
                ok, _, fmt_dec = parse_decimal(val)
                if ok:
                    if fmt_dec:
                        formatos_dec.append(fmt_dec)
                    novos_ativos.append(cand)
                else:
                    eliminacoes.append(
                        CandidateElimination(
                            candidate_type="decimal",
                            row_index=idx,
                            sample_value=val,
                            reason="nao_decimal",
                        )
                    )
            elif cand == "date":
                ok, _, fmt_d = parse_date(
                    val,
                    prefer_day_first=config.prefer_day_first,
                )
                if ok:
                    novos_ativos.append(cand)
                else:
                    eliminacoes.append(
                        CandidateElimination(
                            candidate_type="date",
                            row_index=idx,
                            sample_value=val,
                            reason="nao_data",
                        )
                    )
            elif cand == "datetime":
                ok, _, _ = parse_datetime(
                    val,
                    prefer_day_first=config.prefer_day_first,
                )
                if ok:
                    novos_ativos.append(cand)
                else:
                    eliminacoes.append(
                        CandidateElimination(
                            candidate_type="datetime",
                            row_index=idx,
                            sample_value=val,
                            reason="nao_datetime",
                        )
                    )
            else:
                novos_ativos.append("string")
        ativos = novos_ativos

    if "boolean" in ativos and "integer" in ativos and not viu_token_bool_textual:
        ativos.remove("boolean")
        eliminacoes.append(
            CandidateElimination(
                candidate_type="boolean",
                row_index=nao_nulos[0][0],
                sample_value=nao_nulos[0][1],
                reason="apenas_digitos_binarios_preferir_integer",
            )
        )

    tipo_escolhido = ativos[0] if ativos else "string"
    detected_format: str | None = None
    valores_validos_dec: list[str] = []
    valores_validos_data: list[str] = []
    valores_validos_dt: list[str] = []

    # Tolerancia a anomalias isoladas na amostra quando nao estiver em modo estrito
    if tipo_escolhido == "string" and not config.strict_types and len(nao_nulos) >= 5:
        total_nn = len(nao_nulos)
        for cand in ("boolean", "integer", "decimal", "date", "datetime"):
            ok_count = 0
            cand_bool_textual = False
            cand_fmts_dec: list[str] = []
            cand_vals_data: list[str] = []
            cand_fmts_dt: list[str] = []

            for _, v in nao_nulos:
                if cand == "boolean":
                    ok, _, eh_txt = parse_boolean(v)
                    if ok:
                        ok_count += 1
                        if eh_txt:
                            cand_bool_textual = True
                elif cand == "integer":
                    if parse_integer(v)[0]:
                        ok_count += 1
                elif cand == "decimal":
                    ok, _, fmt_d = parse_decimal(v)
                    if ok:
                        ok_count += 1
                        if fmt_d:
                            cand_fmts_dec.append(fmt_d)
                elif cand == "date":
                    if parse_date(v, prefer_day_first=config.prefer_day_first)[0]:
                        ok_count += 1
                        cand_vals_data.append(v)
                elif cand == "datetime":
                    ok, _, fmt_dt = parse_datetime(v, prefer_day_first=config.prefer_day_first)
                    if ok:
                        ok_count += 1
                        if fmt_dt:
                            cand_fmts_dt.append(fmt_dt)

            if cand == "boolean" and not cand_bool_textual:
                continue

            error_rate = (total_nn - ok_count) / total_nn
            if ok_count > 0 and error_rate <= config.error_tolerance_ratio:
                tipo_escolhido = cand
                valores_validos_dec = cand_fmts_dec
                valores_validos_data = cand_vals_data
                valores_validos_dt = cand_fmts_dt
                eliminacoes = [
                    e for e in eliminacoes if e.candidate_type != tipo_escolhido
                ]
                break

    if tipo_escolhido == "decimal":
        fmts_uso = valores_validos_dec or formatos_dec
        if fmts_uso:
            if "br_decimal" in fmts_uso and "us_decimal" not in fmts_uso:
                detected_format = "br_decimal"
            elif "us_decimal" in fmts_uso and "br_decimal" not in fmts_uso:
                detected_format = "us_decimal"
            else:
                detected_format = fmts_uso[0]
    elif tipo_escolhido == "date":
        vals_data_uso = valores_validos_data or [v for _, v in nao_nulos]
        detected_format = (
            detectar_formato_data_coluna(
                vals_data_uso,
                config.null_tokens,
                config.prefer_day_first,
            )
            or formato_data_pref
        )
    elif tipo_escolhido == "datetime":
        if valores_validos_dt:
            for fmt_dt in valores_validos_dt:
                if fmt_dt in _FORMATOS_HORA + ("iso8601",):
                    detected_format = fmt_dt
                    break
        else:
            for _, v in nao_nulos:
                ok_dt, _, fmt_dt = parse_datetime(v, prefer_day_first=config.prefer_day_first)
                if ok_dt and fmt_dt and fmt_dt in _FORMATOS_HORA + ("iso8601",):
                    detected_format = fmt_dt
                    break

    return tipo_escolhido, detected_format, eliminacoes


def _tentar_promocao_compativel(
    tipo_atual: str,
    valor: str,
    config: SniffConfig,
) -> tuple[str | None, str | None, str | None]:
    if tipo_atual == "integer":
        ok_dec, _, fmt_dec = parse_decimal(valor)
        if ok_dec:
            return "decimal", fmt_dec, "valor_tardio_decimal_em_coluna_integer"
    elif tipo_atual == "date":
        ok_dt, _, fmt_dt = parse_datetime(valor, prefer_day_first=config.prefer_day_first)
        if ok_dt:
            return "datetime", fmt_dt, "valor_tardio_datetime_em_coluna_date"
    elif tipo_atual == "boolean":
        ok_int, _ = parse_integer(valor)
        if ok_int:
            return "integer", None, "valor_tardio_inteiro_em_coluna_boolean"
    return None, None, None


def refinar_e_converter_tabela(
    linhas_dados: list[list[str]],
    mappings: tuple[ColumnMapping, ...],
    sample_rows_count: int,
    config: SniffConfig,
) -> tuple[
    tuple[dict[str, Any], ...],
    tuple[dict[str, str], ...],
    tuple[ColumnProfile, ...],
    tuple[ParseAnomaly, ...],
]:
    """Executa inferencia na amostra e refinamento/conversao em todas as linhas."""
    num_linhas = len(linhas_dados)
    num_colunas = len(mappings)

    raw_rows_mut: list[dict[str, str]] = [{} for _ in range(num_linhas)]
    typed_rows_mut: list[dict[str, Any]] = [{} for _ in range(num_linhas)]

    for row_idx, row in enumerate(linhas_dados):
        for col_idx, mapping in enumerate(mappings):
            val = row[col_idx] if col_idx < len(row) else ""
            raw_rows_mut[row_idx][mapping.sanitized_name] = val

    profiles: list[ColumnProfile] = []
    todas_anomalias: list[ParseAnomaly] = []

    for col_idx, mapping in enumerate(mappings):
        col_name = mapping.sanitized_name
        valores_col = [
            linhas_dados[r][col_idx] if col_idx < len(linhas_dados[r]) else ""
            for r in range(num_linhas)
        ]

        null_count = sum(1 for v in valores_col if eh_nulo(v, config.null_tokens))
        non_null_count = num_linhas - null_count
        all_null = non_null_count == 0

        override_tipo = config.type_overrides.get(col_name) or config.type_overrides.get(
            mapping.original_name
        )
        tem_override = override_tipo is not None

        if tem_override:
            tipo_atual = override_tipo
            formato_atual: str | None = None
            eliminacoes: list[CandidateElimination] = []
        else:
            amostra_col = valores_col[: max(1, sample_rows_count)]
            tipo_atual, formato_atual, eliminacoes = inferir_coluna_amostra(amostra_col, config)

        promocoes: list[TypePromotion] = []
        anomalias_col: list[ParseAnomaly] = []
        valores_convertidos: list[Any] = [None] * num_linhas

        # Varredura completa com possibilidade de promocao compativel tardia
        row_idx = 0
        while row_idx < num_linhas:
            raw_val = valores_col[row_idx]
            ok, conv_val, err_reason = _converter_celula(
                raw_val,
                tipo_atual,
                formato_atual,
                config,
            )
            if ok:
                valores_convertidos[row_idx] = conv_val
                row_idx += 1
                continue

            if not tem_override:
                novo_tipo, novo_fmt, promo_reason = _tentar_promocao_compativel(
                    tipo_atual,
                    raw_val,
                    config,
                )
                if novo_tipo is not None and promo_reason is not None:
                    promocoes.append(
                        TypePromotion(
                            column_name=col_name,
                            from_type=tipo_atual,
                            to_type=novo_tipo,
                            row_index=row_idx,
                            trigger_value=raw_val,
                            reason=promo_reason,
                        )
                    )
                    tipo_atual = novo_tipo
                    formato_atual = novo_fmt
                    anomalias_col.clear()
                    # Re-converte do inicio da coluna com o novo tipo promovido
                    row_idx = 0
                    continue

            anomalias_col.append(
                ParseAnomaly(
                    row_index=row_idx,
                    column_name=col_name,
                    raw_value=raw_val,
                    expected_type=tipo_atual,
                    reason=err_reason or "falha_conversao",
                )
            )
            valores_convertidos[row_idx] = None
            row_idx += 1

        # Avalia tolerancia a anomalias vs promocao final para string
        if anomalias_col and not tem_override and tipo_atual != "string":
            error_rate = len(anomalias_col) / max(1, non_null_count)
            deve_promover_string = (
                config.strict_types
                or non_null_count < 10
                or error_rate > config.error_tolerance_ratio
            )
            if deve_promover_string:
                primeira_anomalia = anomalias_col[0]
                motivo_promo = (
                    "modo_estrito"
                    if config.strict_types
                    else "taxa_erro_acima_tolerancia"
                )
                promocoes.append(
                    TypePromotion(
                        column_name=col_name,
                        from_type=tipo_atual,
                        to_type="string",
                        row_index=primeira_anomalia.row_index,
                        trigger_value=primeira_anomalia.raw_value,
                        reason=motivo_promo,
                    )
                )
                tipo_atual = "string"
                formato_atual = None
                anomalias_col.clear()
                for r_i, raw_v in enumerate(valores_col):
                    valores_convertidos[r_i] = (
                        None if eh_nulo(raw_v, config.null_tokens) else raw_v
                    )

        for r_i in range(num_linhas):
            typed_rows_mut[r_i][col_name] = valores_convertidos[r_i]

        todas_anomalias.extend(anomalias_col)
        profiles.append(
            ColumnProfile(
                index=col_idx,
                original_name=mapping.original_name,
                sanitized_name=col_name,
                inferred_type=tipo_atual,
                detected_format=formato_atual,
                nullable=null_count > 0,
                null_count=null_count,
                non_null_count=non_null_count,
                all_null=all_null,
                eliminated_candidates=tuple(eliminacoes),
                promotions=tuple(promocoes),
                conversion_errors=len(anomalias_col),
            )
        )

    return (
        tuple(typed_rows_mut),
        tuple(raw_rows_mut),
        tuple(profiles),
        tuple(todas_anomalias),
    )
