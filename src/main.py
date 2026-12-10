from collections import Counter
import csv
import sys
from pathlib import Path

from analitica import (
    gerar_linhas_exportacao_agnostica,
    inicializar_banco_analitico,
    perfilar_tabela,
    salvar_perfil_analitico,
)
from banco import inicializar_banco, salvar_execucao
from config import ARQUIVO_ENTRADA_PADRAO, ARQUIVO_SAIDA_PADRAO, BANCO_DB, PASTA_SAIDA
from ia_parecer import enriquecer_com_ia
from leitor import ler_csv_com_sniff
from sniffer import padronizar_csv_rfc4180_bytes
from validador import tentar_detectar_perfil_dominio, validar_lote


def salvar_csv(caminho_arquivo: Path, linhas: list[dict]) -> None:
    caminho_arquivo.parent.mkdir(parents=True, exist_ok=True)
    if not linhas:
        return

    colunas = list(linhas[0].keys())
    with caminho_arquivo.open(mode="w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas)
        escritor.writeheader()
        escritor.writerows(linhas)


def main() -> None:
    args = sys.argv[1:]
    if any(a in ("-h", "--help") for a in args):
        print("Uso: python src/main.py <caminho_do_csv> [--standardize]")
        print("Exemplo: python src/main.py examples/vendas_loja_exemplo.csv")
        return

    padronizar = "--standardize" in args
    posicionais = [a for a in args if a != "--standardize"]

    if posicionais:
        caminho_entrada = Path(posicionais[0])
        if not caminho_entrada.is_absolute():
            caminho_entrada = (Path.cwd() / caminho_entrada).resolve()
        caminho_saida = PASTA_SAIDA / f"resultado_{caminho_entrada.stem}.csv"
    else:
        caminho_entrada = ARQUIVO_ENTRADA_PADRAO
        caminho_saida = ARQUIVO_SAIDA_PADRAO

    if not caminho_entrada.exists():
        print(f"Arquivo nao encontrado: {caminho_entrada}")
        print("Uso: python src/main.py <caminho_do_csv> [--standardize]")
        print("Exemplo: python src/main.py examples/vendas_loja_exemplo.csv")
        return

    inicializar_banco(BANCO_DB)
    inicializar_banco_analitico(BANCO_DB)

    tabela = ler_csv_com_sniff(caminho_entrada)
    if not tabela.raw_rows:
        print(f"Nenhum registro encontrado em: {caminho_entrada}")
        return

    perfil_dominio = tentar_detectar_perfil_dominio(tabela.columns)
    perfil_dados = perfilar_tabela(tabela)
    analitica_id = salvar_perfil_analitico(
        BANCO_DB,
        perfil_dados,
        modo_analise=perfil_dominio or "generico",
    )

    dialect = tabela.report.dialect
    delim_visivel = "\\t" if dialect.delimiter == "\t" else dialect.delimiter
    print(
        f"Sniffer -> encoding={dialect.encoding} | delimiter='{delim_visivel}' "
        f"| confianca={dialect.confidence:.2f} | header={tabela.report.has_header} "
        f"| linhas={perfil_dados.total_rows} | colunas={perfil_dados.total_columns}"
    )
    print(
        f"Perfilador Analitico #{analitica_id} -> completude={perfil_dados.completeness_rate:.2%} "
        f"| duplicadas={perfil_dados.duplicate_row_count} "
        f"| anomalias_parse={len(tabela.report.anomalies)} "
        f"| sinais_qualidade={len(perfil_dados.quality_signals)}"
    )

    if padronizar:
        caminho_rfc = PASTA_SAIDA / f"padronizado_{caminho_entrada.stem}.csv"
        caminho_rfc.parent.mkdir(parents=True, exist_ok=True)
        caminho_rfc.write_bytes(padronizar_csv_rfc4180_bytes(tabela, incluir_cabecalho=True))
        print(f"CSV padronizado RFC-4180 salvo em: {caminho_rfc}")

    if perfil_dominio is None:
        linhas_tratadas = gerar_linhas_exportacao_agnostica(tabela, perfil_dados)
        salvar_csv(caminho_saida, linhas_tratadas)
        print("Modo Agnostico concluido (sem schema de dominio especifico).")
        print(f"CSV tratado salvo em: {caminho_saida}")
        print(
            f"CSVs estruturais de BI atualizados em: {PASTA_SAIDA} "
            "(bi_catalogo_execucoes.csv, bi_perfil_colunas.csv, bi_dimensoes_resumo.csv, bi_qualidade_ocorrencias.csv)"
        )
        return

    registros = [dict(row) for row in tabela.raw_rows]
    resultados = validar_lote(registros, perfil=perfil_dominio)
    resultados = enriquecer_com_ia(resultados)

    salvar_csv(caminho_saida, resultados)
    execucao_id = salvar_execucao(
        BANCO_DB,
        caminho_entrada.name,
        resultados,
        tipo_processo=perfil_dominio,
    )

    total = len(resultados)
    pendentes = sum(1 for item in resultados if item["status"] == "PENDENTE")
    ok = total - pendentes
    cont_prioridades = Counter(item.get("prioridade", "") for item in resultados)
    cont_origens = Counter(item.get("origem_parecer", "") for item in resultados)

    print(f"Execucao #{execucao_id} ({perfil_dominio}) registrada no banco.")
    print(f"Processados: {total} | OK: {ok} | Pendentes: {pendentes}")
    print(
        "Prioridades: "
        f"Criticos={cont_prioridades.get('Critico', 0)} | "
        f"Atencao={cont_prioridades.get('Atencao', 0)} | "
        f"Em Coleta={cont_prioridades.get('Em Coleta', 0)} | "
        f"Normal={cont_prioridades.get('Normal', 0)}"
    )
    origens_fmt = ", ".join(f"{k}={v}" for k, v in sorted(cont_origens.items()) if k)
    print(f"Origem dos pareceres: {origens_fmt}")
    print(f"Relatorio salvo em: {caminho_saida}")


if __name__ == "__main__":
    main()
