import json
import os
import re
from urllib import request
from dotenv import load_dotenv

from config import OPENAI_MODEL_PADRAO, OPENAI_TIMEOUT_SEGUNDOS

load_dotenv()

PARECER_SEM_PENDENCIAS = "Sem pendencias. Pronto para seguir o fluxo."

_PADRAO_DOC_FORMATADO = re.compile(
    r"\b(?:\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11,14})\b"
)


def mascarar_documento(documento: str) -> str:
    """Mascara CPF/CNPJ preservando apenas os 4 ultimos digitos."""
    limpo = (documento or "").strip()
    if not limpo:
        return "[SEM_DOCUMENTO]"
    if len(limpo) <= 4:
        return "*" * len(limpo)
    return ("*" * (len(limpo) - 4)) + limpo[-4:]


def mascarar_nome(nome: str) -> str:
    """Converte um nome completo em iniciais maiusculas (LGPD)."""
    partes = [p for p in (nome or "").strip().split() if p]
    if not partes:
        return "[NAO_INFORMADO]"
    return " ".join(f"{parte[0].upper()}." for parte in partes)


def sanitizar_texto_livre(texto: str) -> str:
    """Mascara possiveis CPFs/CNPJs dentro de campos de observacao livre."""
    if not texto:
        return ""
    return _PADRAO_DOC_FORMATADO.sub(
        lambda m: mascarar_documento(re.sub(r"\D", "", m.group(0))),
        texto,
    )


def montar_prompt_pendencia(registro: dict) -> str:
    """Monta prompt sem dados pessoais completos para envio seguro a OpenAI."""
    if "condominio" in registro or "cnpj" in registro:
        cnpj_mascarado = mascarar_documento(registro.get("cnpj", ""))
        cpf_mascarado = mascarar_documento(registro.get("cpf_sindico", ""))
        sindico_iniciais = mascarar_nome(registro.get("sindico", ""))
        administradora = registro.get("administradora", "").strip() or "Autogestao / nao informada"
        observacao_segura = sanitizar_texto_livre(registro.get("observacao_crm", ""))
        return (
            "Voce e um assistente de operacoes, esteira documental e CRM de condominios.\n"
            "Analise o registro pendente abaixo e responda em portugues, de forma direta, "
            "em no maximo 2 frases curtas: (1) qual o impacto da pendencia na esteira/SLA e "
            "(2) qual acao pratica a equipe deve tomar.\n\n"
            f"- ID: {registro.get('id', '')}\n"
            f"- Condominio: {registro.get('condominio', '')}\n"
            f"- CNPJ (mascarado): {cnpj_mascarado}\n"
            f"- Sindico (iniciais): {sindico_iniciais}\n"
            f"- CPF do sindico (mascarado): {cpf_mascarado}\n"
            f"- Administradora: {administradora}\n"
            f"- Etapa da esteira: {registro.get('etapa_esteira', '')}\n"
            f"- Status CRM: {registro.get('status_crm', '')}\n"
            f"- Prioridade: {registro.get('prioridade', '')}\n"
            f"- Prazo limite: {registro.get('prazo_limite', '')} ({registro.get('sla_status', '')})\n"
            f"- Unidades: {registro.get('qtd_unidades', '')}\n"
            f"- Observacao CRM: {observacao_segura}\n"
            f"- Pendencias detectadas: {registro.get('pendencias', '')}\n"
        )

    doc_mascarado = mascarar_documento(registro.get("documento", ""))
    descricao_segura = sanitizar_texto_livre(registro.get("descricao", ""))
    return (
        "Voce e um assistente de conferencia financeira e fiscal.\n"
        "Analise o registro pendente abaixo e responda em portugues, de forma direta, "
        "em no maximo 2 frases curtas: (1) qual o impacto da pendencia e (2) qual acao "
        "pratica o analista deve tomar.\n\n"
        f"- ID: {registro.get('id', '')}\n"
        f"- Data: {registro.get('data', '')}\n"
        f"- Descricao: {descricao_segura}\n"
        f"- Categoria: {registro.get('categoria', '')}\n"
        f"- Valor: {registro.get('valor', '')}\n"
        f"- Prioridade: {registro.get('prioridade', '')}\n"
        f"- Documento (mascarado): {doc_mascarado}\n"
        f"- Pendencias detectadas: {registro.get('pendencias', '')}\n"
    )


def _adicionar_acao(acoes: list[str], nova_acao: str) -> None:
    if nova_acao not in acoes:
        acoes.append(nova_acao)


def gerar_parecer_local(registro: dict) -> str:
    """Gera recomendacao pratica contextualizada sem depender da API externa."""
    prioridade = registro.get("prioridade") or "Atencao"
    pendencias_txt = registro.get("pendencias", "")
    acoes: list[str] = []

    if "condominio" in registro or "cnpj" in registro:
        administradora = registro.get("administradora", "").strip()
        contato = f"administradora ({administradora})" if administradora else "sindico (autogestao)"

        if "Inconsistencia de CRM:" in pendencias_txt:
            _adicionar_acao(
                acoes,
                "Reverter status no CRM de 'Cadastro Finalizado' ate regularizar pendencias.",
            )
        if "duplicado no lote" in pendencias_txt:
            _adicionar_acao(
                acoes,
                "Deduplicar registro/CNPJ na planilha antes de prosseguir.",
            )
        if "SLA estourado" in pendencias_txt or "Sem atualizacao de contato" in pendencias_txt:
            _adicionar_acao(
                acoes,
                f"Escalar cobranca urgente junto a {contato} para recuperar o SLA.",
            )

        mapa_docs = (
            ("Ata de eleicao", "ata de eleicao"),
            ("Convencao do condominio", "convencao"),
            ("Cartao CNPJ", "cartao CNPJ"),
            ("Comprovante bancario", "comprovante bancario"),
        )
        docs = [rotulo for chave, rotulo in mapa_docs if chave in pendencias_txt]
        if docs:
            lista_docs = ", ".join(docs)
            if prioridade == "Em Coleta":
                _adicionar_acao(
                    acoes,
                    f"Acompanhar envio inicial dos documentos ({lista_docs}) com {contato} dentro do prazo.",
                )
            else:
                _adicionar_acao(
                    acoes,
                    f"Solicitar regularizacao documental ({lista_docs}) junto a {contato}.",
                )

        chaves_cadastrais = (
            "Nome do sindico",
            "Nome do condominio",
            "CNPJ do condominio",
            "CPF do sindico",
            "Quantidade de unidades",
            "Valor de taxa media",
            "Data",
            "Prazo limite",
            "Ultimo contato",
        )
        if any(chave in pendencias_txt for chave in chaves_cadastrais):
            _adicionar_acao(
                acoes,
                "Corrigir inconsistencias cadastrais na ficha antes de avancar de etapa.",
            )

        if not acoes:
            _adicionar_acao(
                acoes,
                "Revisar inconsistencias apontadas antes de liberar o cadastro.",
            )

        return f"[Modo local | {prioridade}] " + " ".join(acoes[:3])

    if "duplicado no lote" in pendencias_txt:
        _adicionar_acao(acoes, "Deduplicar lancamento na planilha antes da integracao.")
    if "Valor deve ser" in pendencias_txt or "Data invalida" in pendencias_txt:
        _adicionar_acao(acoes, "Corrigir valor/data do lancamento antes da contabilizacao.")
    if "Documento" in pendencias_txt:
        _adicionar_acao(acoes, "Ajustar CPF/CNPJ valido no cadastro do favorecido.")
    if "Descricao obrigatoria" in pendencias_txt or "Categoria obrigatoria" in pendencias_txt:
        _adicionar_acao(acoes, "Preencher descricao e categoria obrigatorias antes do pagamento.")
    if not acoes:
        _adicionar_acao(acoes, "Revisar dados obrigatorios do lancamento antes de aprovar.")

    return f"[Modo local | {prioridade}] " + " ".join(acoes[:3])


def gerar_parecer_com_origem(registro: dict) -> tuple[str, str]:
    """Gera parecer via API ou fallback local e retorna (parecer, origem_parecer)."""
    if registro.get("status") != "PENDENTE":
        return PARECER_SEM_PENDENCIAS, "sem_pendencias"

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return gerar_parecer_local(registro), "local"

    try:
        prompt = montar_prompt_pendencia(registro)
        payload = {
            "model": os.getenv("OPENAI_MODEL", OPENAI_MODEL_PADRAO),
            "messages": [
                {"role": "system", "content": "Seja objetivo, util e claro."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
        }

        req = request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

        with request.urlopen(req, timeout=OPENAI_TIMEOUT_SEGUNDOS) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
            return dados["choices"][0]["message"]["content"].strip(), "api"
    except Exception as erro:
        return (
            f"[Fallback local apos erro na API: {erro}] {gerar_parecer_local(registro)}",
            "fallback_erro_api",
        )


def enriquecer_com_ia(resultados: list[dict]) -> list[dict]:
    """Enriquece todos os registros com parecer_ia e origem_parecer."""
    enriquecidos = []
    for item in resultados:
        parecer, origem = gerar_parecer_com_origem(item)
        enriquecidos.append({
            **item,
            "parecer_ia": parecer,
            "origem_parecer": origem,
        })
    return enriquecidos
