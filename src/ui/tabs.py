from dataclasses import asdict
import json
import streamlit as st

from analitica import gerar_linhas_exportacao_agnostica
from config import PASTA_SAIDA
from sniffer import padronizar_csv_rfc4180_bytes
from validador import PERFIL_CONDOMINIOS

from .helpers import (
    dicts_para_csv_bytes,
    escrever_dicts_em_disco,
    obter_bytes_em_cache,
    renderizar_dataframe_com_limite,
    renderizar_download_sob_demanda,
)
from .labels import (
    LARGE_DATASET_THRESHOLD,
    NOMES_CATEGORIA_QUALIDADE,
    NOMES_DELIMITADOR_LEGIVEL,
    NOMES_PAPEL_LEGIVEL,
    NOMES_SEVERIDADE_LEGIVEL,
    NOMES_TIPO_LEGIVEL,
    formatar_inteiro_br,
)


def renderizar_aba_dados_agnosticos(
    tabela,
    perfil_dados,
    arquivo_nome: str,
    assinatura_arquivo: str,
    estado: dict,
    modo_nuvem: bool = False,
) -> None:
    """Renderiza a aba principal de planilha limpa para Power BI."""
    st.caption(
        "Este é o arquivo principal para levar ao Power BI: textos limpos, números e datas padronizados "
        "e o status de qualidade em cada linha."
    )

    linhas_tratadas = estado.get("linhas_tratadas")
    if linhas_tratadas is None:
        linhas_tratadas = gerar_linhas_exportacao_agnostica(tabela, perfil_dados)
        estado["linhas_tratadas"] = linhas_tratadas

    total = len(linhas_tratadas)
    criticos = sum(1 for r in linhas_tratadas if r["status_qualidade"] == "CRITICO")
    alertas = sum(1 for r in linhas_tratadas if r["status_qualidade"] == "ALERTA")
    ok = total - criticos - alertas

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric(
        "Total de linhas",
        formatar_inteiro_br(total),
        help="Quantidade total de registros lidos da sua planilha.",
    )
    c2.metric(
        "Linhas OK",
        formatar_inteiro_br(ok),
        help="Registros limpos, sem erros nem avisos.",
    )
    c3.metric(
        "Com alerta",
        formatar_inteiro_br(alertas),
        help="Linhas válidas, mas com algum ponto de atenção (campo vazio, linha repetida ou valor muito fora da média).",
    )
    c4.metric(
        "Críticas",
        formatar_inteiro_br(criticos),
        help="Linhas com problema real de leitura ou formato quebrado (data/número inválido ou colunas deslocadas). Vale conferir antes de usar.",
    )
    c5.metric(
        "Preenchimento",
        f"{perfil_dados.completeness_rate:.1%}",
        help="Percentual de células preenchidas em toda a planilha. Quanto mais perto de 100%, menos campos vazios.",
    )

    filtro = st.radio(
        "Mostrar linhas na prévia:",
        ["Todas", "Apenas críticas", "Apenas com alerta", "Apenas OK"],
        horizontal=True,
        key=f"filtro_ag_{assinatura_arquivo}",
        help="Filtra apenas a prévia abaixo. O arquivo exportado sempre inclui todas as linhas da planilha.",
    )
    exibir = linhas_tratadas
    if filtro == "Apenas críticas":
        exibir = [r for r in linhas_tratadas if r["status_qualidade"] == "CRITICO"]
    elif filtro == "Apenas com alerta":
        exibir = [r for r in linhas_tratadas if r["status_qualidade"] == "ALERTA"]
    elif filtro == "Apenas OK":
        exibir = [r for r in linhas_tratadas if r["status_qualidade"] == "OK"]

    renderizar_dataframe_com_limite(exibir, label="linhas")

    if total <= LARGE_DATASET_THRESHOLD:
        st.download_button(
            label="Baixar planilha limpa para Power BI (CSV)",
            type="primary",
            data=obter_bytes_em_cache(
                estado, "tratado_csv", lambda: dicts_para_csv_bytes(linhas_tratadas)
            ),
            file_name=f"tratado_{arquivo_nome}",
            mime="text/csv",
            key=f"dl_tratado_{assinatura_arquivo}",
            help="Arquivo principal recomendado para importar no Power BI, com dados limpos e status por linha.",
        )
    elif modo_nuvem:
        st.caption(
            "Planilha grande no modo nuvem: gere o arquivo abaixo para baixar pelo navegador "
            "(para arquivos acima de 50 MB, recomendamos executar localmente)."
        )
        renderizar_download_sob_demanda(
            flag_key=f"prep_dl_tratado_{assinatura_arquivo}",
            btn_label="Preparar download pelo navegador",
            btn_key=f"btn_prep_trat_{assinatura_arquivo}",
            btn_help="Prepara o arquivo para baixar pela barra do navegador (pode levar alguns segundos em planilhas grandes).",
            dl_label="Baixar planilha limpa para Power BI (CSV)",
            dl_key=f"dl_tratado_{assinatura_arquivo}",
            dl_help="Arquivo principal recomendado para importar no Power BI, com dados limpos e status por linha.",
            file_name=f"tratado_{arquivo_nome}",
            mime="text/csv",
            construtor_bytes=lambda: dicts_para_csv_bytes(linhas_tratadas),
            estado=estado,
            cache_key="tratado_csv",
            btn_type="primary",
            dl_type="primary",
        )
    else:
        st.caption(
            "Como esta planilha é grande, recomendamos salvar direto na pasta data/saida/ "
            "para evitar lentidão no navegador."
        )
        col_disk, col_dl = st.columns(2)
        with col_disk:
            if st.button(
                "Salvar planilha limpa em data/saida/ (recomendado)",
                type="primary",
                key=f"save_tratado_{assinatura_arquivo}",
                help="Grava o arquivo completo direto na pasta data/saida/ do computador sem sobrecarregar o navegador.",
            ):
                destino = escrever_dicts_em_disco(
                    PASTA_SAIDA / f"tratado_{arquivo_nome}",
                    linhas_tratadas,
                )
                tamanho_mb = destino.stat().st_size / (1024 * 1024)
                st.success(f"Arquivo salvo em `{destino}` ({tamanho_mb:.2f} MB).")
        with col_dl:
            renderizar_download_sob_demanda(
                flag_key=f"prep_dl_tratado_{assinatura_arquivo}",
                btn_label="Preparar download pelo navegador",
                btn_key=f"btn_prep_trat_{assinatura_arquivo}",
                btn_help="Prepara o arquivo para baixar pela barra do navegador (pode levar alguns segundos em planilhas grandes).",
                dl_label="Baixar planilha limpa para Power BI (CSV)",
                dl_key=f"dl_tratado_{assinatura_arquivo}",
                dl_help="Arquivo principal recomendado para importar no Power BI, com dados limpos e status por linha.",
                file_name=f"tratado_{arquivo_nome}",
                mime="text/csv",
                construtor_bytes=lambda: dicts_para_csv_bytes(linhas_tratadas),
                estado=estado,
                cache_key="tratado_csv",
                dl_type="primary",
            )


def renderizar_aba_sniffer(
    tabela,
    arquivo_nome: str,
    assinatura_arquivo: str,
    modo_nuvem: bool = False,
    estado: dict | None = None,
) -> None:
    """Renderiza a aba opcional de detalhes tecnicos da leitura fisica."""
    st.caption(
        "Esta aba mostra como a ferramenta leu o arquivo por dentro. "
        "Você não precisa usar nada daqui para o Power BI — ela serve apenas para conferência técnica ou suporte."
    )

    report = tabela.report
    dialect = report.dialect
    delim_label = "\\t" if dialect.delimiter == "\t" else dialect.delimiter
    delim_legivel = NOMES_DELIMITADOR_LEGIVEL.get(dialect.delimiter, delim_label)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric(
        "Acentos (encoding)",
        dialect.encoding,
        help="Padrão de caracteres detectado para ler acentos e cedilha.",
    )
    c2.metric(
        "Separador",
        delim_legivel,
        help="Símbolo detectado entre uma coluna e outra.",
    )
    c3.metric(
        "Confiança da leitura",
        f"{dialect.confidence:.0%}",
        help="Nível de certeza da detecção automática da estrutura da planilha.",
    )
    c4.metric(
        "1ª linha é título?",
        "Sim" if report.has_header else "Não",
        help="Indica se a primeira linha foi reconhecida como nome das colunas.",
    )
    c5.metric(
        "Linhas lidas",
        formatar_inteiro_br(report.total_rows_read),
        help="Total de linhas de dados lidas após pular comentários ou linhas vazias no topo.",
    )

    st.caption(
        f"Quebra de linha: `{repr(dialect.original_newline)}` | "
        f"Aspas: `{dialect.quotechar or 'Nenhuma'}` | "
        f"Linhas puladas no topo: `{dialect.skip_rows}`"
    )

    if dialect.overrides_applied:
        st.info("Ajustes manuais aplicados: " + ", ".join(dialect.overrides_applied))

    if report.warnings:
        with st.expander(f"Avisos durante a leitura ({len(report.warnings)})", expanded=False):
            for aviso in report.warnings:
                st.warning(aviso)

    st.subheader("Tipos detectados por coluna")
    linhas_tipos = [
        {
            "Posição": col.index + 1,
            "Nome original": col.original_name,
            "Nome padronizado": col.sanitized_name,
            "Tipo detectado": NOMES_TIPO_LEGIVEL.get(col.inferred_type, col.inferred_type),
            "Formato": col.detected_format or "-",
            "Vazios": formatar_inteiro_br(col.null_count),
            "Erros de formato": formatar_inteiro_br(col.conversion_errors),
        }
        for col in report.columns
    ]
    st.dataframe(linhas_tipos, width="stretch")

    if report.anomalies:
        st.subheader(f"Erros de conversão encontrados ({formatar_inteiro_br(len(report.anomalies))})")
        anomalias_exibicao = [
            {
                "Linha do dado": a.row_index + 1,
                "Coluna": a.column_name,
                "Tipo esperado": NOMES_TIPO_LEGIVEL.get(a.expected_type, a.expected_type),
                "Valor original": a.raw_value,
                "Motivo": a.reason,
            }
            for a in report.anomalies
        ]
        renderizar_dataframe_com_limite(anomalias_exibicao, label="anomalias")

    col_json, col_rfc = st.columns(2)
    with col_json:
        st.download_button(
            label="Baixar relatório técnico da leitura (JSON)",
            data=obter_bytes_em_cache(
                estado,
                "sniff_json",
                lambda: json.dumps(
                    report.to_dict(), indent=2, default=str, ensure_ascii=False
                ).encode("utf-8"),
            ),
            file_name=f"sniff_report_{arquivo_nome}.json",
            mime="application/json",
            key=f"dl_json_{assinatura_arquivo}",
            help="Arquivo técnico em JSON com detalhes da detecção e anomalias, útil para auditoria ou suporte.",
        )
    with col_rfc:
        if report.total_rows_read <= LARGE_DATASET_THRESHOLD:
            st.download_button(
                label="Baixar cópia padronizada sem alterar textos (CSV)",
                data=obter_bytes_em_cache(
                    estado,
                    "rfc4180_csv",
                    lambda: padronizar_csv_rfc4180_bytes(tabela, incluir_cabecalho=True),
                ),
                file_name=f"padronizado_{arquivo_nome}",
                mime="text/csv",
                key=f"dl_rfc_{assinatura_arquivo}",
                help="Reescreve a planilha original no padrão universal CSV (RFC-4180), mantendo os textos originais sem colunas extras de status.",
            )
        else:
            if not modo_nuvem and st.button(
                "Salvar cópia padronizada em data/saida/",
                key=f"save_rfc_{assinatura_arquivo}",
                help="Grava uma cópia limpa no padrão CSV universal (RFC-4180) direto na pasta data/saida/, mantendo os textos originais.",
            ):
                destino_rfc = PASTA_SAIDA / f"padronizado_{arquivo_nome}"
                destino_rfc.parent.mkdir(parents=True, exist_ok=True)
                destino_rfc.write_bytes(
                    obter_bytes_em_cache(
                        estado,
                        "rfc4180_csv",
                        lambda: padronizar_csv_rfc4180_bytes(tabela, incluir_cabecalho=True),
                    )
                )
                tamanho_mb = destino_rfc.stat().st_size / (1024 * 1024)
                st.success(f"Arquivo salvo em `{destino_rfc}` ({tamanho_mb:.2f} MB).")
            renderizar_download_sob_demanda(
                flag_key=f"prep_dl_rfc_{assinatura_arquivo}",
                btn_label="Preparar download da cópia padronizada pelo navegador",
                btn_key=f"btn_prep_rfc_{assinatura_arquivo}",
                btn_help="Prepara a cópia padronizada (RFC-4180) para baixar pelo navegador.",
                dl_label="Baixar cópia padronizada sem alterar textos (CSV)",
                dl_key=f"dl_rfc_{assinatura_arquivo}",
                dl_help="Reescreve a planilha original no padrão universal CSV (RFC-4180), mantendo os textos originais sem colunas extras de status.",
                file_name=f"padronizado_{arquivo_nome}",
                mime="text/csv",
                construtor_bytes=lambda: padronizar_csv_rfc4180_bytes(tabela, incluir_cabecalho=True),
                estado=estado,
                cache_key="rfc4180_csv",
            )


def renderizar_aba_analitica(
    perfil_dados,
    arquivo_nome: str,
    estado: dict | None = None,
) -> None:
    """Renderiza a aba de resumo de colunas, categorias e alertas de qualidade."""
    st.caption(
        "Resumo automático para entender suas colunas, os valores mais frequentes e onde estão os erros da planilha."
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Preenchimento geral",
        f"{perfil_dados.completeness_rate:.1%}",
        help="Percentual de células preenchidas em toda a planilha.",
    )
    c2.metric(
        "Colunas",
        formatar_inteiro_br(perfil_dados.total_columns),
        help="Total de colunas identificadas na planilha.",
    )
    c3.metric(
        "Linhas repetidas",
        formatar_inteiro_br(perfil_dados.duplicate_row_count),
        help="Quantidade de linhas exatamente iguais a outra linha da planilha.",
    )
    c4.metric(
        "Alertas encontrados",
        formatar_inteiro_br(len(perfil_dados.quality_signals)),
        help="Total de ocorrências de qualidade registradas (erros de formato, valores fora da média, linhas repetidas, etc.).",
    )

    st.subheader("O que cada coluna contém")
    linhas_perf = [
        {
            "Coluna": col.sanitized_name,
            "Tipo de dado": NOMES_TIPO_LEGIVEL.get(col.inferred_type, col.inferred_type),
            "Uso sugerido no BI": NOMES_PAPEL_LEGIVEL.get(col.analytical_role, col.analytical_role),
            "Vazios": formatar_inteiro_br(col.null_count),
            "% vazios": f"{col.null_rate:.1%}",
            "Valores únicos": formatar_inteiro_br(col.distinct_count),
            "Mínimo": col.min_value,
            "Máximo": col.max_value,
            "Média": col.mean_value,
            "Mediana": col.median_value,
            "Fora da média": formatar_inteiro_br(col.outlier_count),
        }
        for col in perfil_dados.columns
    ]
    st.dataframe(linhas_perf, width="stretch")
    perfis_csv = [
        {
            **asdict(col),
            "eliminated_candidates": " | ".join(col.eliminated_candidates),
        }
        for col in perfil_dados.columns
    ]
    st.download_button(
        label="Baixar resumo das colunas (CSV)",
        data=obter_bytes_em_cache(
            estado, "perfil_colunas_csv", lambda: dicts_para_csv_bytes(perfis_csv)
        ),
        file_name=f"perfil_colunas_{arquivo_nome}",
        mime="text/csv",
        key=f"dl_perfil_col_{arquivo_nome}",
        help="Tabela complementar para o Power BI com resumo estatístico de cada coluna.",
    )

    if perfil_dados.dimension_summaries:
        st.subheader("Principais categorias (para filtros no Power BI)")
        dims_dicts = [asdict(d) for d in perfil_dados.dimension_summaries]
        dims_exibicao = [
            {
                "Coluna": d.column_name,
                "Categoria": d.category_value,
                "Quantidade": formatar_inteiro_br(d.count),
                "% do total": f"{d.percentage:.2f}%",
                "Posição": d.rank,
            }
            for d in perfil_dados.dimension_summaries
        ]
        st.dataframe(dims_exibicao, width="stretch")
        st.download_button(
            label="Baixar resumo das categorias (CSV)",
            data=obter_bytes_em_cache(
                estado, "dimensoes_csv", lambda: dicts_para_csv_bytes(dims_dicts)
            ),
            file_name=f"dimensoes_{arquivo_nome}",
            mime="text/csv",
            key=f"dl_dims_{arquivo_nome}",
            help="Top 15 valores mais frequentes de cada categoria, pronto para gráficos e filtros no Power BI.",
        )

    if perfil_dados.quality_signals:
        st.subheader("Lista de erros e alertas encontrados")
        offset_planilha = perfil_dados.sniff_report.dialect.skip_rows + (
            2 if perfil_dados.sniff_report.has_header else 1
        )
        sinais_dicts = [
            {
                "linha_registro": "" if q.row_index is None else q.row_index + 1,
                "linha_planilha": "" if q.row_index is None else q.row_index + offset_planilha,
                "coluna": q.column_name,
                "categoria": q.category,
                "severidade": q.severity,
                "valor_bruto": q.raw_value,
                "detalhe": q.detail,
            }
            for q in perfil_dados.quality_signals
        ]
        sinais_exibicao = [
            {
                "Linha do dado": "" if q.row_index is None else formatar_inteiro_br(q.row_index + 1),
                "Linha no arquivo": "" if q.row_index is None else formatar_inteiro_br(q.row_index + offset_planilha),
                "Coluna": q.column_name,
                "Tipo de aviso": NOMES_CATEGORIA_QUALIDADE.get(q.category, q.category),
                "Gravidade": NOMES_SEVERIDADE_LEGIVEL.get(q.severity, q.severity),
                "Valor original": q.raw_value,
                "Descrição": q.detail,
            }
            for q in perfil_dados.quality_signals
        ]
        renderizar_dataframe_com_limite(sinais_exibicao, label="ocorrências")
        st.download_button(
            label="Baixar lista de erros e alertas (CSV)",
            data=obter_bytes_em_cache(
                estado, "qualidade_csv", lambda: dicts_para_csv_bytes(sinais_dicts)
            ),
            file_name=f"qualidade_{arquivo_nome}",
            mime="text/csv",
            key=f"dl_qual_{arquivo_nome}",
            help="Relatório com o número exato da linha e o motivo de cada erro ou alerta encontrado.",
        )


def renderizar_aba_dominio(
    resultados: list[dict],
    perfil_salvo: str,
    arquivo_nome: str,
    assinatura_arquivo: str,
    estado: dict | None = None,
) -> None:
    """Renderiza a aba de triagem e pareceres para schemas de dominio cadastrados."""
    total = len(resultados)
    pendentes = sum(1 for r in resultados if r["status"] == "PENDENTE")
    ok = total - pendentes
    criticos = sum(1 for r in resultados if r.get("prioridade") == "Critico")

    if perfil_salvo == PERFIL_CONDOMINIOS:
        atrasados = sum(1 for r in resultados if r.get("sla_status") == "Atrasado")
        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric(
            "Total analisado",
            formatar_inteiro_br(total),
            help="Quantidade total de registros avaliados.",
        )
        col2.metric(
            "Registros OK",
            formatar_inteiro_br(ok),
            help="Registros sem pendências impeditivas.",
        )
        col3.metric(
            "Pendentes",
            formatar_inteiro_br(pendentes),
            help="Registros com alguma pendência para tratar.",
        )
        col4.metric(
            "Prazo atrasado",
            formatar_inteiro_br(atrasados),
            help="Registros com SLA vencido na esteira.",
        )
        col5.metric(
            "Críticos",
            formatar_inteiro_br(criticos),
            help="Registros prioritários que pedem ação imediata.",
        )
        opcoes_filtro = [
            "Todos",
            "Apenas Crítico",
            "Apenas PENDENTE",
            "Apenas OK",
            "Apenas SLA Atrasado",
        ]
    else:
        col1, col2, col3, col4 = st.columns(4)
        col1.metric(
            "Total analisado",
            formatar_inteiro_br(total),
            help="Quantidade total de registros avaliados.",
        )
        col2.metric(
            "Registros OK",
            formatar_inteiro_br(ok),
            help="Registros sem pendências impeditivas.",
        )
        col3.metric(
            "Pendentes",
            formatar_inteiro_br(pendentes),
            help="Registros com alguma pendência para tratar.",
        )
        col4.metric(
            "Críticos",
            formatar_inteiro_br(criticos),
            help="Registros prioritários que pedem ação imediata.",
        )
        opcoes_filtro = [
            "Todos",
            "Apenas Crítico",
            "Apenas PENDENTE",
            "Apenas OK",
        ]

    filtro = st.radio(
        "Filtrar visualização:",
        opcoes_filtro,
        horizontal=True,
        key=f"filtro_{assinatura_arquivo}",
    )
    exibir = resultados
    if filtro == "Apenas Crítico":
        exibir = [r for r in resultados if r.get("prioridade") == "Critico"]
    elif filtro == "Apenas PENDENTE":
        exibir = [r for r in resultados if r["status"] == "PENDENTE"]
    elif filtro == "Apenas OK":
        exibir = [r for r in resultados if r["status"] == "OK"]
    elif filtro == "Apenas SLA Atrasado":
        exibir = [r for r in resultados if r.get("sla_status") == "Atrasado"]

    renderizar_dataframe_com_limite(exibir, label="registros")

    st.download_button(
        label="Baixar planilha validada com pareceres (CSV)",
        type="primary",
        data=obter_bytes_em_cache(
            estado,
            "validado_csv",
            lambda: dicts_para_csv_bytes(resultados),
        ),
        file_name=f"validado_{arquivo_nome}",
        mime="text/csv",
        help="Baixa a planilha completa com o status, prioridade e parecer de cada registro.",
    )
