from collections import Counter
from datetime import date, datetime
import math
import re
import unicodedata
from typing import Iterable

from config import MAX_DIAS_SEM_CONTATO

PERFIL_LANCAMENTOS = "lancamentos"
PERFIL_CONDOMINIOS = "condominios"

COLUNAS_LANCAMENTOS = {
    "id",
    "data",
    "descricao",
    "categoria",
    "valor",
    "documento",
}

COLUNAS_CONDOMINIOS = {
    "id",
    "data_entrada",
    "prazo_limite",
    "condominio",
    "cnpj",
    "sindico",
    "cpf_sindico",
    "administradora",
    "etapa_esteira",
    "status_crm",
    "ata_eleicao_valida",
    "convencao_condominio",
    "cnpj_cartao_ok",
    "comprovante_bancario_ok",
    "qtd_unidades",
    "valor_taxa_media",
    "ultimo_contato",
    "observacao_crm",
}

COLUNAS_RESERVADAS_SAIDA = {
    "categoria_qualidade",
    "eh_ultima_execucao",
    "execucao_id",
    "executado_em",
    "origem_parecer",
    "papel_analitico",
    "parecer_ia",
    "pendencias",
    "prioridade",
    "qtd_nulos_linha",
    "sinais_qualidade",
    "sla_status",
    "status",
    "status_qualidade",
    "taxa_completude",
}

VALORES_AFIRMATIVOS = {"sim", "s", "true", "1"}

CHECKLIST_CONDOMINIO = (
    ("ata_eleicao_valida", "Ata de eleicao invalida ou pendente."),
    ("convencao_condominio", "Convencao do condominio ausente ou pendente."),
    ("cnpj_cartao_ok", "Cartao CNPJ ausente ou desatualizado."),
    ("comprovante_bancario_ok", "Comprovante bancario ausente ou invalido."),
)

MENSAGENS_CHECKLIST = {msg for _, msg in CHECKLIST_CONDOMINIO}

_PADRAO_MILHAR_BR = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$")
_PADRAO_MILHAR_US = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_PADRAO_DECIMAL_VIRGULA = re.compile(r"^[+-]?\d+,\d+$")
_PADRAO_DECIMAL_PONTO = re.compile(r"^[+-]?\d+(\.\d+)?$")


def normalizar_texto(texto: str) -> str:
    """Remove acentos, espacos extras e normaliza para minusculas."""
    nfkd = unicodedata.normalize("NFKD", texto or "")
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    return " ".join(sem_acento.strip().lower().split())


def tentar_detectar_perfil_dominio(colunas: Iterable[str]) -> str | None:
    """Retorna o perfil de dominio conhecido ou None para processamento agnostico."""
    colunas_norm = {(c or "").strip() for c in colunas}
    reservadas = sorted(COLUNAS_RESERVADAS_SAIDA & colunas_norm)
    if reservadas:
        raise ValueError(
            "Arquivo parece ser uma saida ja validada ou exportada para BI "
            f"(colunas reservadas encontradas: {', '.join(reservadas)}). "
            "Envie apenas o CSV de entrada original."
        )

    if COLUNAS_CONDOMINIOS.issubset(colunas_norm):
        return PERFIL_CONDOMINIOS
    if COLUNAS_LANCAMENTOS.issubset(colunas_norm):
        return PERFIL_LANCAMENTOS
    return None


def detectar_perfil(colunas: Iterable[str]) -> str:
    """Identifica o perfil do CSV de entrada e bloqueia arquivos ja exportados."""
    colunas_norm = {(c or "").strip() for c in colunas}
    reservadas = sorted(COLUNAS_RESERVADAS_SAIDA & colunas_norm)
    if reservadas:
        raise ValueError(
            "Arquivo parece ser uma saida ja validada ou exportada para BI "
            f"(colunas reservadas encontradas: {', '.join(reservadas)}). "
            "Envie apenas o CSV de entrada original."
        )

    if COLUNAS_CONDOMINIOS.issubset(colunas_norm):
        return PERFIL_CONDOMINIOS
    if COLUNAS_LANCAMENTOS.issubset(colunas_norm):
        return PERFIL_LANCAMENTOS

    faltantes_cond = sorted(COLUNAS_CONDOMINIOS - colunas_norm)
    faltantes_lanc = sorted(COLUNAS_LANCAMENTOS - colunas_norm)
    if len(faltantes_cond) <= len(faltantes_lanc):
        raise ValueError(
            "Colunas obrigatorias ausentes para Esteira de Condominios: "
            + ", ".join(faltantes_cond)
        )
    raise ValueError(
        "Colunas obrigatorias ausentes para Lancamentos Financeiros: "
        + ", ".join(faltantes_lanc)
    )


def _parse_data_iso(data_str: str) -> date | None:
    if not data_str:
        return None
    try:
        return datetime.strptime(data_str.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def validar_data_iso(data_str: str) -> bool:
    return _parse_data_iso(data_str) is not None


def validar_valor_positivo(valor_str: str) -> tuple[bool, float | None]:
    """Valida valores monetarios positivos nos formatos BR e US (com R$ opcional)."""
    if not valor_str:
        return False, None

    texto = re.sub(r"^\s*r\$\s*", "", valor_str, flags=re.IGNORECASE).strip()
    if not texto:
        return False, None

    if _PADRAO_MILHAR_BR.match(texto):
        valor_normalizado = texto.replace(".", "").replace(",", ".")
    elif _PADRAO_MILHAR_US.match(texto):
        valor_normalizado = texto.replace(",", "")
    elif _PADRAO_DECIMAL_VIRGULA.match(texto):
        valor_normalizado = texto.replace(",", ".")
    elif _PADRAO_DECIMAL_PONTO.match(texto):
        valor_normalizado = texto
    else:
        return False, None

    try:
        numero = float(valor_normalizado)
    except ValueError:
        return False, None

    if not math.isfinite(numero) or numero <= 0:
        return False, numero if math.isfinite(numero) else None

    return True, numero


def validar_inteiro_positivo(valor_str: str) -> bool:
    if not valor_str:
        return False
    try:
        return int(valor_str.strip()) > 0
    except ValueError:
        return False


def limpar_documento(documento: str) -> tuple[str, bool]:
    """Remove mascara padrao ('.', '-', '/', ' ') e valida caracteres permitidos."""
    limpo = (documento or "").strip()
    if not limpo:
        return "", True
    if re.search(r"[^\d.\-/ ]", limpo):
        return limpo, False
    digitos = re.sub(r"\D", "", limpo)
    if not digitos:
        return limpo, False
    return digitos, True


def validar_digitos_cpf(cpf: str) -> bool:
    """Valida CPF com 11 digitos usando algoritmo modulo 11."""
    if len(cpf) != 11 or not cpf.isdigit() or len(set(cpf)) == 1:
        return False

    digitos = [int(c) for c in cpf]
    soma1 = sum(digitos[i] * (10 - i) for i in range(9))
    dv1 = (soma1 * 10) % 11
    dv1 = 0 if dv1 == 10 else dv1
    if digitos[9] != dv1:
        return False

    soma2 = sum(digitos[i] * (11 - i) for i in range(10))
    dv2 = (soma2 * 10) % 11
    dv2 = 0 if dv2 == 10 else dv2
    return digitos[10] == dv2


def validar_digitos_cnpj(cnpj: str) -> bool:
    """Valida CNPJ com 14 digitos usando algoritmo modulo 11."""
    if len(cnpj) != 14 or not cnpj.isdigit() or len(set(cnpj)) == 1:
        return False

    digitos = [int(c) for c in cnpj]
    pesos1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    resto1 = sum(digitos[i] * pesos1[i] for i in range(12)) % 11
    dv1 = 0 if resto1 < 2 else 11 - resto1
    if digitos[12] != dv1:
        return False

    pesos2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    resto2 = sum(digitos[i] * pesos2[i] for i in range(13)) % 11
    dv2 = 0 if resto2 < 2 else 11 - resto2
    return digitos[13] == dv2


def validar_tamanho_documento(documento: str) -> bool:
    return len(documento) in (11, 14)


def validar_documento_exato(documento: str, tamanho: int, rotulo: str) -> str | None:
    """Valida presenca, mascara, tamanho exato e digito verificador de CPF/CNPJ."""
    digitos, formato_ok = limpar_documento(documento)
    if not digitos:
        return f"{rotulo} ausente."
    if not formato_ok:
        return f"{rotulo} deve conter apenas numeros ou mascara padrao."
    if len(digitos) != tamanho:
        return f"{rotulo} deve ter {tamanho} digitos: '{digitos}' ({len(digitos)} digitos)."
    if tamanho == 11 and not validar_digitos_cpf(digitos):
        return f"{rotulo} com digito verificador invalido: '{digitos}'."
    if tamanho == 14 and not validar_digitos_cnpj(digitos):
        return f"{rotulo} com digito verificador invalido: '{digitos}'."
    return None


def classificar_prioridade_lancamento(pendencias: list[str]) -> str:
    """Classifica a prioridade operacional de um lancamento financeiro."""
    if not pendencias:
        return "Normal"
    if len(pendencias) >= 2 or any("duplicado" in p.lower() for p in pendencias):
        return "Critico"
    return "Atencao"


def classificar_prioridade_condominio(
    registro: dict,
    sla_status: str,
    pendencias: list[str],
) -> str:
    """Classifica a prioridade operacional de um registro da esteira de condominios."""
    if not pendencias:
        return "Normal"

    prefixos_criticos = (
        "Inconsistencia de CRM:",
        "ID duplicado",
        "CNPJ duplicado",
        "Sem atualizacao de contato",
    )
    if sla_status == "Atrasado" or any(p.startswith(prefixos_criticos) for p in pendencias):
        return "Critico"

    if (
        normalizar_texto(registro.get("etapa_esteira", "")) == "analise inicial"
        and normalizar_texto(registro.get("status_crm", "")) == "novo lead"
        and sla_status == "No Prazo"
        and all(p in MENSAGENS_CHECKLIST for p in pendencias)
    ):
        return "Em Coleta"

    return "Atencao"


def validar_registro(
    registro: dict,
    ids_duplicados: set[str] | None = None,
) -> dict:
    """Valida um registro do perfil de lancamentos financeiros."""
    pendencias = []

    registro_id = registro.get("id", "").strip()
    if ids_duplicados and registro_id and registro_id.upper() in ids_duplicados:
        pendencias.append(f"ID duplicado no lote: '{registro_id}'.")

    if not registro.get("descricao", "").strip():
        pendencias.append("Descricao obrigatoria ausente.")

    if not registro.get("categoria", "").strip():
        pendencias.append("Categoria obrigatoria ausente.")

    if not validar_data_iso(registro.get("data", "")):
        pendencias.append(
            f"Data invalida ou fora do padrao AAAA-MM-DD: '{registro.get('data', '')}'."
        )

    valor_ok, _ = validar_valor_positivo(registro.get("valor", ""))
    if not valor_ok:
        pendencias.append(
            f"Valor deve ser numerico e maior que zero: '{registro.get('valor', '')}'."
        )

    digitos, formato_ok = limpar_documento(registro.get("documento", ""))
    if not digitos:
        pendencias.append("Documento ausente.")
    elif not formato_ok:
        pendencias.append("Documento deve conter apenas numeros ou mascara padrao.")
    elif not validar_tamanho_documento(digitos):
        pendencias.append(
            f"Documento deve ter 11 digitos (CPF) ou 14 digitos (CNPJ): '{digitos}' ({len(digitos)} digitos)."
        )
    elif len(digitos) == 11 and not validar_digitos_cpf(digitos):
        pendencias.append(f"Documento (CPF) com digito verificador invalido: '{digitos}'.")
    elif len(digitos) == 14 and not validar_digitos_cnpj(digitos):
        pendencias.append(f"Documento (CNPJ) com digito verificador invalido: '{digitos}'.")

    return {
        **registro,
        "prioridade": classificar_prioridade_lancamento(pendencias),
        "status": "OK" if not pendencias else "PENDENTE",
        "pendencias": " | ".join(pendencias),
    }


def validar_registro_condominio(
    registro: dict,
    data_referencia: date | None = None,
    max_dias_sem_contato: int = MAX_DIAS_SEM_CONTATO,
    ids_duplicados: set[str] | None = None,
    cnpjs_duplicados: set[str] | None = None,
) -> dict:
    """Valida um registro da esteira documental de condominios."""
    hoje = data_referencia or date.today()
    pendencias = []

    registro_id = registro.get("id", "").strip()
    if ids_duplicados and registro_id and registro_id.upper() in ids_duplicados:
        pendencias.append(f"ID duplicado no lote: '{registro_id}'.")

    if not registro.get("condominio", "").strip():
        pendencias.append("Nome do condominio ausente.")

    if not registro.get("sindico", "").strip():
        pendencias.append("Nome do sindico ausente.")

    erro_cnpj = validar_documento_exato(registro.get("cnpj", ""), 14, "CNPJ do condominio")
    if erro_cnpj:
        pendencias.append(erro_cnpj)

    cnpj_digitos, cnpj_fmt_ok = limpar_documento(registro.get("cnpj", ""))
    if cnpjs_duplicados and cnpj_fmt_ok and len(cnpj_digitos) == 14 and cnpj_digitos in cnpjs_duplicados:
        pendencias.append(f"CNPJ duplicado no lote: '{cnpj_digitos}'.")

    erro_cpf = validar_documento_exato(registro.get("cpf_sindico", ""), 11, "CPF do sindico")
    if erro_cpf:
        pendencias.append(erro_cpf)

    data_entrada_str = registro.get("data_entrada", "")
    prazo_str = registro.get("prazo_limite", "")
    ultimo_contato_str = registro.get("ultimo_contato", "")

    data_entrada_dt = _parse_data_iso(data_entrada_str)
    if data_entrada_dt is None:
        pendencias.append(
            f"Data de entrada invalida ou fora do padrao AAAA-MM-DD: '{data_entrada_str}'."
        )

    prazo_dt = _parse_data_iso(prazo_str)
    if prazo_dt is None:
        pendencias.append(
            f"Prazo limite invalido ou fora do padrao AAAA-MM-DD: '{prazo_str}'."
        )

    ultimo_contato_dt = _parse_data_iso(ultimo_contato_str)
    if ultimo_contato_dt is None:
        pendencias.append(
            f"Ultimo contato invalido ou fora do padrao AAAA-MM-DD: '{ultimo_contato_str}'."
        )

    if data_entrada_dt is not None and prazo_dt is not None and prazo_dt < data_entrada_dt:
        pendencias.append(
            f"Prazo limite ({prazo_str}) anterior a data de entrada ({data_entrada_str})."
        )

    for campo, mensagem in CHECKLIST_CONDOMINIO:
        if normalizar_texto(registro.get(campo, "")) not in VALORES_AFIRMATIVOS:
            pendencias.append(mensagem)

    qtd_unidades_str = registro.get("qtd_unidades", "")
    if not validar_inteiro_positivo(qtd_unidades_str):
        pendencias.append(
            f"Quantidade de unidades deve ser inteira e maior que zero: '{qtd_unidades_str}'."
        )

    valor_taxa_str = registro.get("valor_taxa_media", "")
    taxa_ok, _ = validar_valor_positivo(valor_taxa_str)
    if not taxa_ok:
        pendencias.append(
            f"Valor de taxa media deve ser numerico e maior que zero: '{valor_taxa_str}'."
        )

    concluido = normalizar_texto(registro.get("etapa_esteira", "")) == "concluido"

    if ultimo_contato_dt is not None:
        if data_entrada_dt is not None and ultimo_contato_dt < data_entrada_dt:
            pendencias.append(
                f"Ultimo contato ({ultimo_contato_str}) anterior a data de entrada ({data_entrada_str})."
            )
        if ultimo_contato_dt > hoje:
            pendencias.append(
                f"Ultimo contato ({ultimo_contato_str}) em data futura (referencia: {hoje.isoformat()})."
            )
        elif not concluido and (hoje - ultimo_contato_dt).days > max_dias_sem_contato:
            dias_sem_contato = (hoje - ultimo_contato_dt).days
            pendencias.append(
                f"Sem atualizacao de contato ha {dias_sem_contato} dia(s) (ultimo contato: {ultimo_contato_str})."
            )

    if concluido:
        data_conclusao_str = registro.get("data_conclusao", "").strip()
        if data_conclusao_str:
            data_conclusao_dt = _parse_data_iso(data_conclusao_str)
            if data_conclusao_dt is None:
                pendencias.append(
                    f"Data de conclusao invalida ou fora do padrao AAAA-MM-DD: '{data_conclusao_str}'."
                )
                sla_status = "Concluido"
            else:
                if data_entrada_dt is not None and data_conclusao_dt < data_entrada_dt:
                    pendencias.append(
                        f"Data de conclusao ({data_conclusao_str}) anterior a data de entrada ({data_entrada_str})."
                    )
                if prazo_dt is not None and data_conclusao_dt > prazo_dt:
                    sla_status = "Concluido com Atraso"
                elif prazo_dt is not None:
                    sla_status = "Concluido no Prazo"
                else:
                    sla_status = "Concluido"
        else:
            sla_status = "Concluido"
    elif prazo_dt is not None and prazo_dt < hoje:
        sla_status = "Atrasado"
        dias_atraso = (hoje - prazo_dt).days
        pendencias.append(f"SLA estourado ha {dias_atraso} dia(s) (prazo: {prazo_str}).")
    elif prazo_dt is not None:
        sla_status = "No Prazo"
    else:
        sla_status = "Sem Prazo Valido"

    status_crm = normalizar_texto(registro.get("status_crm", ""))
    if status_crm == "cadastro finalizado" and (not concluido or bool(pendencias)):
        pendencias.append(
            "Inconsistencia de CRM: status 'Cadastro Finalizado' com pendencias ou etapa nao concluida."
        )

    return {
        **registro,
        "sla_status": sla_status,
        "prioridade": classificar_prioridade_condominio(registro, sla_status, pendencias),
        "status": "OK" if not pendencias else "PENDENTE",
        "pendencias": " | ".join(pendencias),
    }


def validar_lote(
    registros: list[dict],
    perfil: str | None = None,
    data_referencia: date | None = None,
    max_dias_sem_contato: int = MAX_DIAS_SEM_CONTATO,
) -> list[dict]:
    """Valida um lote completo de registros detectando duplicidades internas."""
    if not registros:
        return []

    perfil_efetivo = perfil or detectar_perfil(registros[0].keys())

    cont_ids = Counter(
        item.get("id", "").strip().upper()
        for item in registros
        if item.get("id", "").strip()
    )
    ids_duplicados = {chave for chave, qtd in cont_ids.items() if qtd > 1}

    if perfil_efetivo == PERFIL_CONDOMINIOS:
        cont_cnpjs: Counter[str] = Counter()
        for item in registros:
            cnpj_digitos, cnpj_fmt_ok = limpar_documento(item.get("cnpj", ""))
            if cnpj_fmt_ok and len(cnpj_digitos) == 14:
                cont_cnpjs[cnpj_digitos] += 1
        cnpjs_duplicados = {chave for chave, qtd in cont_cnpjs.items() if qtd > 1}

        return [
            validar_registro_condominio(
                item,
                data_referencia=data_referencia,
                max_dias_sem_contato=max_dias_sem_contato,
                ids_duplicados=ids_duplicados,
                cnpjs_duplicados=cnpjs_duplicados,
            )
            for item in registros
        ]

    if perfil_efetivo == PERFIL_LANCAMENTOS:
        return [
            validar_registro(item, ids_duplicados=ids_duplicados)
            for item in registros
        ]

    raise ValueError(f"Perfil de validacao desconhecido: '{perfil_efetivo}'.")
