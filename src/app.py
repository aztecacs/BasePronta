import hashlib
import streamlit as st

from analitica import inicializar_banco_analitico, perfilar_tabela, salvar_perfil_analitico
from banco import inicializar_banco, salvar_execucao
from config import BANCO_DB
from ia_parecer import enriquecer_com_ia
from leitor import ler_bytes_com_sniff
from sniffer import SniffConfig
from ui.helpers import (
    detectar_modo_nuvem,
    limpar_sessao_analise,
    resetar_ajustes_leitura,
)
from ui.labels import (
    MAPA_ACENTOS,
    MAPA_CABECALHO,
    MAPA_SEPARADOR,
    NOMES_DELIMITADOR_LEGIVEL,
    NOMES_PERFIL,
    OPCAO_AUTO,
    OPCAO_RIGIDEZ_FLEXIVEL,
    OPCAO_RIGIDEZ_RIGIDO,
    formatar_inteiro_br,
)
from ui.tabs import (
    renderizar_aba_analitica,
    renderizar_aba_dados_agnosticos,
    renderizar_aba_dominio,
    renderizar_aba_sniffer,
)
from validador import tentar_detectar_perfil_dominio, validar_lote

MODO_NUVEM = detectar_modo_nuvem()

st.set_page_config(
    page_title="Preparador de Planilhas para Power BI",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.title("Preparador e Validador de Planilhas")
st.caption(
    "Envie sua planilha CSV para limpar os dados, identificar erros e gerar arquivos prontos para o Power BI."
)

if MODO_NUVEM:
    st.info(
        "**Modo Nuvem (sessão temporária):** seus arquivos ficam apenas na sua sessão em memória "
        "e não são salvos no servidor nem compartilhados com outros usuários. "
        "Para planilhas confidenciais (LGPD) ou muito grandes (+50 MB), recomendamos rodar localmente."
    )
else:
    inicializar_banco(BANCO_DB)
    inicializar_banco_analitico(BANCO_DB)

st.session_state.setdefault("cfg_separador", OPCAO_AUTO)
st.session_state.setdefault("cfg_acentos", OPCAO_AUTO)
st.session_state.setdefault("cfg_cabecalho", OPCAO_AUTO)
st.session_state.setdefault("cfg_rigidez", OPCAO_RIGIDEZ_FLEXIVEL)

with st.sidebar:
    st.header("Ajustes da leitura")
    st.caption(
        "O automático já resolve quase todas as planilhas. "
        "Só altere se alguma coluna ou acento aparecer fora do lugar."
    )
    delim_opt = st.selectbox(
        "Separador de colunas",
        list(MAPA_SEPARADOR.keys()),
        key="cfg_separador",
        help=(
            "Símbolo que separa uma coluna da outra na planilha. "
            "No Excel em português, o mais comum é ponto e vírgula (;). "
            "No automático, a ferramenta descobre sozinha."
        ),
    )
    enc_opt = st.selectbox(
        "Acentos e caracteres",
        list(MAPA_ACENTOS.keys()),
        key="cfg_acentos",
        help=(
            "Define como acentos e cedilha são lidos. "
            "Se aparecerem símbolos estranhos no texto (como 'Ã§' ou 'Ã£'), "
            "teste trocar entre Excel / Windows e UTF-8."
        ),
    )
    hdr_opt = st.selectbox(
        "Primeira linha tem os nomes das colunas?",
        list(MAPA_CABECALHO.keys()),
        key="cfg_cabecalho",
        help=(
            "Escolha 'Sim' se a 1ª linha tiver os títulos das colunas "
            "(ex.: Nome, Data, Valor). Escolha 'Não' se a 1ª linha já começar direto com os dados."
        ),
    )
    rigidez_opt = st.radio(
        "Rigidez na leitura de números e datas",
        [OPCAO_RIGIDEZ_FLEXIVEL, OPCAO_RIGIDEZ_RIGIDO],
        key="cfg_rigidez",
        help=(
            "No modo Flexível, a ferramenta aproveita números e datas mesmo com erros pontuais "
            "e avisa quais linhas falharam. No Rígido, qualquer valor fora do padrão faz a coluna virar texto."
        ),
    )

    strict_opt = rigidez_opt == OPCAO_RIGIDEZ_RIGIDO
    sniff_cfg = SniffConfig(
        delimiter=MAPA_SEPARADOR[delim_opt],
        encoding=MAPA_ACENTOS[enc_opt],
        has_header=MAPA_CABECALHO[hdr_opt],
        strict_types=strict_opt,
    )

    ajustes_ativos: list[str] = []
    if delim_opt != OPCAO_AUTO:
        ajustes_ativos.append(f"Separador: {delim_opt}")
    if enc_opt != OPCAO_AUTO:
        ajustes_ativos.append(f"Acentos: {enc_opt}")
    if hdr_opt != OPCAO_AUTO:
        ajustes_ativos.append(f"1ª linha com nomes: {hdr_opt}")
    if strict_opt:
        ajustes_ativos.append(f"Rigidez: {rigidez_opt}")

    if ajustes_ativos:
        st.divider()
        st.button(
            "Voltar para o automático",
            key="btn_reset_sidebar",
            on_click=resetar_ajustes_leitura,
            width="stretch",
            help="Desfaz os ajustes manuais e volta a detectar tudo automaticamente.",
        )

if ajustes_ativos:
    col_aviso, col_reset = st.columns([4, 1], vertical_alignment="center")
    with col_aviso:
        st.warning(
            "**Ajustes manuais ativos na leitura:** " + " · ".join(ajustes_ativos)
        )
    with col_reset:
        st.button(
            "Voltar para o automático",
            key="btn_reset_main",
            on_click=resetar_ajustes_leitura,
            width="stretch",
            help="Desfaz os ajustes manuais da barra lateral e volta a detectar tudo automaticamente.",
        )

arquivo_upload = st.file_uploader(
    "Envie sua planilha (.csv)",
    type=["csv"],
    help=(
        "Aceita arquivos CSV de até 500 MB. "
        "Você pode arrastar e soltar o arquivo aqui ou clicar para escolher no computador."
    ),
)

if arquivo_upload is None:
    st.divider()
    p1, p2, p3 = st.columns(3)
    with p1:
        st.markdown("**1. Envie o CSV**")
        st.caption("Separador, acentos, títulos e formatos são reconhecidos automaticamente.")
    with p2:
        st.markdown("**2. Veja os alertas**")
        st.caption("Linhas quebradas, campos vazios e valores fora do padrão ficam destacados.")
    with p3:
        st.markdown("**3. Leve ao Power BI**")
        st.caption("Baixe a planilha limpa e as tabelas de resumo prontas para o seu painel.")
else:
    conteudo_bytes = arquivo_upload.getvalue()
    assinatura_cfg = f"{delim_opt}:{enc_opt}:{hdr_opt}:{rigidez_opt}"
    assinatura_arquivo = (
        f"{arquivo_upload.name}:{len(conteudo_bytes)}:"
        f"{hashlib.sha256(conteudo_bytes).hexdigest()}:{assinatura_cfg}"
    )

    cache_sniff = st.session_state.get("ultimo_sniff_cache")
    if cache_sniff and cache_sniff.get("assinatura") == assinatura_arquivo:
        tabela = cache_sniff["tabela"]
        perfil_dominio = cache_sniff["perfil_dominio"]
        erro_layout = cache_sniff["erro_layout"]
        perfil_dados = cache_sniff["perfil_dados"]
    else:
        area_carregamento = st.empty()
        with area_carregamento.container():
            with st.status("Lendo sua planilha e verificando as colunas...", expanded=True) as status_leitura:
                barra = st.progress(10, text="Identificando separador, acentos e formato das colunas...")
                tabela = ler_bytes_com_sniff(
                    conteudo_bytes,
                    source_name=arquivo_upload.name,
                    config=sniff_cfg,
                )
                erro_layout = None
                perfil_dominio = None
                perfil_dados = None
                try:
                    perfil_dominio = tentar_detectar_perfil_dominio(tabela.columns)
                except ValueError as erro:
                    erro_layout = str(erro)
                else:
                    if tabela.raw_rows:
                        barra.progress(65, text="Verificando estrutura e qualidade dos dados...")
                        perfil_dados = perfilar_tabela(tabela)
                barra.progress(100, text="Leitura concluída!")
                status_leitura.update(label="Leitura concluída!", state="complete", expanded=False)
        area_carregamento.empty()
        st.session_state["ultimo_sniff_cache"] = {
            "assinatura": assinatura_arquivo,
            "tabela": tabela,
            "perfil_dominio": perfil_dominio,
            "erro_layout": erro_layout,
            "perfil_dados": perfil_dados,
        }

    if erro_layout is not None:
        st.error(f"Não foi possível usar este arquivo: {erro_layout}")
    elif not tabela.raw_rows:
        st.warning("A planilha enviada não possui linhas de dados.")
    else:
        modo_label = (
            NOMES_PERFIL[perfil_dominio]
            if perfil_dominio is not None
            else "Análise geral para Power BI"
        )
        delim_raw = tabela.report.dialect.delimiter
        delim_legivel = NOMES_DELIMITADOR_LEGIVEL.get(delim_raw, delim_raw)
        st.info(
            f"Planilha carregada: **{arquivo_upload.name}** — "
            f"**{formatar_inteiro_br(perfil_dados.total_rows)} linhas** e "
            f"**{formatar_inteiro_br(perfil_dados.total_columns)} colunas** "
            f"(separador: **{delim_legivel}**) · Tipo de análise: **{modo_label}**"
        )

        if st.button(
            "Analisar e preparar arquivos",
            type="primary",
            help="Processa a planilha e libera os arquivos tratados e prontos para o Power BI.",
        ):
            area_processamento = st.empty()
            with area_processamento.container():
                with st.status(
                    "Analisando os dados e preparando os arquivos para o Power BI...",
                    expanded=True,
                ) as status_proc:
                    analitica_id = None
                    resultados_dominio = None
                    execucao_id = None

                    if MODO_NUVEM:
                        barra_proc = st.progress(
                            35,
                            text="Preparando resumo das colunas e alertas na sua sessão...",
                        )
                    else:
                        barra_proc = st.progress(
                            20,
                            text="Salvando análise estrutural e atualizando tabelas de Power BI...",
                        )
                        analitica_id = salvar_perfil_analitico(
                            BANCO_DB,
                            perfil_dados,
                            modo_analise=perfil_dominio or "generico",
                        )

                    if perfil_dominio is not None:
                        barra_proc.progress(
                            65,
                            text="Aplicando regras de validação e gerando pareceres...",
                        )
                        registros = [dict(r) for r in tabela.raw_rows]
                        resultados_dominio = validar_lote(registros, perfil=perfil_dominio)
                        resultados_dominio = enriquecer_com_ia(resultados_dominio)
                        if not MODO_NUVEM:
                            barra_proc.progress(85, text="Salvando resultados da validação...")
                            execucao_id = salvar_execucao(
                                BANCO_DB,
                                arquivo_upload.name,
                                resultados_dominio,
                                tipo_processo=perfil_dominio,
                            )
                    barra_proc.progress(100, text="Arquivos prontos!")
                    status_proc.update(label="Arquivos prontos!", state="complete", expanded=False)
            area_processamento.empty()

            st.session_state["ultimo_resultado"] = {
                "assinatura_arquivo": assinatura_arquivo,
                "arquivo_nome": arquivo_upload.name,
                "perfil_dominio": perfil_dominio,
                "execucao_id": execucao_id,
                "analitica_id": analitica_id,
                "modo_nuvem": MODO_NUVEM,
                "resultados": resultados_dominio,
                "tabela": tabela,
                "perfil_dados": perfil_dados,
            }

        estado = st.session_state.get("ultimo_resultado")
        if estado and estado.get("assinatura_arquivo") == assinatura_arquivo:
            execucao_id = estado["execucao_id"]
            perfil_salvo = estado["perfil_dominio"]
            tabela_salva = estado["tabela"]
            perfil_dados_salvo = estado["perfil_dados"]
            modo_nuvem_estado = bool(estado.get("modo_nuvem", MODO_NUVEM))

            col_ok_msg, col_ok_clear = st.columns([4, 1], vertical_alignment="center")
            with col_ok_msg:
                if modo_nuvem_estado:
                    st.success("Planilha analisada com sucesso na sua sessão temporária!")
                    st.caption(
                        "Nenhum dado foi salvo no servidor. Baixe os arquivos pelas abas abaixo antes de fechar a página."
                    )
                elif execucao_id is not None:
                    st.success(
                        "Planilha analisada com sucesso! Os resultados e pareceres já estão prontos abaixo."
                    )
                    st.caption(
                        "As tabelas prontas para o Power BI também foram atualizadas na pasta `data/saida/`."
                    )
                else:
                    st.success(
                        "Planilha analisada com sucesso! Sua base limpa e os resumos para o Power BI já estão prontos abaixo."
                    )
                    st.caption(
                        "Comece pela aba **1. Planilha limpa (para Power BI)** para baixar o arquivo principal. "
                        "As tabelas de resumo também foram atualizadas em `data/saida/`."
                    )
            with col_ok_clear:
                st.button(
                    "Limpar dados da sessão",
                    key="btn_limpar_sessao",
                    on_click=limpar_sessao_analise,
                    width="stretch",
                    help="Apaga os dados analisados desta sessão da memória imediatamente.",
                )

            if perfil_salvo is not None and estado["resultados"] is not None:
                aba_dom, aba_analit, aba_sniff = st.tabs(
                    [
                        "1. Triagem e pareceres",
                        "2. Resumo das colunas e alertas",
                        "3. Detalhes técnicos (opcional)",
                    ]
                )
                with aba_dom:
                    renderizar_aba_dominio(
                        estado["resultados"],
                        perfil_salvo,
                        estado["arquivo_nome"],
                        assinatura_arquivo,
                        estado=estado,
                    )
                with aba_analit:
                    renderizar_aba_analitica(
                        perfil_dados_salvo, estado["arquivo_nome"], estado=estado
                    )
                with aba_sniff:
                    renderizar_aba_sniffer(
                        tabela_salva,
                        estado["arquivo_nome"],
                        assinatura_arquivo,
                        modo_nuvem=modo_nuvem_estado,
                        estado=estado,
                    )
            else:
                aba_dados, aba_analit, aba_sniff = st.tabs(
                    [
                        "1. Planilha limpa (para Power BI)",
                        "2. Resumo das colunas e alertas",
                        "3. Detalhes técnicos (opcional)",
                    ]
                )
                with aba_dados:
                    renderizar_aba_dados_agnosticos(
                        tabela_salva,
                        perfil_dados_salvo,
                        estado["arquivo_nome"],
                        assinatura_arquivo,
                        estado,
                        modo_nuvem=modo_nuvem_estado,
                    )
                with aba_analit:
                    renderizar_aba_analitica(
                        perfil_dados_salvo, estado["arquivo_nome"], estado=estado
                    )
                with aba_sniff:
                    renderizar_aba_sniffer(
                        tabela_salva,
                        estado["arquivo_nome"],
                        assinatura_arquivo,
                        modo_nuvem=modo_nuvem_estado,
                        estado=estado,
                    )
