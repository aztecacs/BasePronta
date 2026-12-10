import csv
from pathlib import Path
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from analitica import (
    gerar_linhas_exportacao_agnostica,
    inicializar_banco_analitico,
    perfilar_tabela,
    salvar_perfil_analitico,
)
from sniffer import SniffConfig, sniff_csv_bytes, sniff_csv_text
from validador import (
    COLUNAS_CONDOMINIOS,
    PERFIL_CONDOMINIOS,
    PERFIL_LANCAMENTOS,
    tentar_detectar_perfil_dominio,
)


class TestMultiDominio(unittest.TestCase):
    def test_dominio_1_shows_bilheteria_cp1252_ponto_e_virgula(self) -> None:
        linhas = [
            "cod_ingresso;artista;setor;preco;data_show;vip",
            'ING-001;Banda Horizonte;Pista;"R$ 250,00";15/12/2026;sim',
            'ING-002;Orquestra Sul;VIP;"R$ 480,00";15/12/2026;sim',
            'ING-003;Banda Horizonte;Arquibancada;"R$ 180,00";16/12/2026;nao',
            'ING-004;Duo Acústico;Pista;"R$ 220,00";16/12/2026;nao',
            'ING-005;Orquestra Sul;Arquibancada;"R$ 190,00";17/12/2026;nao',
            'ING-006;Duo Acústico;Camarote;"R$ 9.500,00";17/12/2026;sim',
            "ING-007;Banda Horizonte;Pista;NA;18/12/2026;nao",
        ]
        conteudo_bytes = ("\r\n".join(linhas) + "\r\n").encode("cp1252")
        tabela = sniff_csv_bytes(conteudo_bytes, source_name="bilheteria_shows.csv")

        self.assertIsNone(tentar_detectar_perfil_dominio(tabela.columns))
        self.assertEqual(tabela.report.dialect.encoding, "cp1252")
        self.assertEqual(tabela.report.dialect.delimiter, ";")
        self.assertTrue(tabela.report.has_header)

        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}
        self.assertEqual(cols["cod_ingresso"].analytical_role, "identifier")
        self.assertEqual(cols["artista"].analytical_role, "dimension")
        self.assertEqual(cols["setor"].analytical_role, "dimension")
        self.assertEqual(cols["preco"].inferred_type, "decimal")
        self.assertEqual(cols["preco"].analytical_role, "metric")
        self.assertEqual(cols["preco"].outlier_count, 1)
        self.assertEqual(cols["data_show"].inferred_type, "date")
        self.assertEqual(cols["data_show"].analytical_role, "temporal")
        self.assertEqual(cols["vip"].inferred_type, "boolean")
        self.assertEqual(cols["vip"].analytical_role, "dimension")

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "multi.db"
            saida = Path(tmp) / "saida"
            inicializar_banco_analitico(db)
            eid = salvar_perfil_analitico(db, perfil, modo_analise="generico", pasta_saida_bi=saida)
            self.assertEqual(eid, 1)
            self.assertTrue((saida / "bi_catalogo_execucoes.csv").exists())

    def test_dominio_2_estadio_jogos_pipe_comentarios_e_promocao(self) -> None:
        linhas = [
            "# Relatorio de Portoes e Publico",
            "Exportacao Oficial Arena",
            "jogo_id|portao|horario_abertura|publico_estimado|receita_index",
            "JOG-01|Norte|2026-12-01T16:00:00|12000|10",
            "JOG-02|Sul|2026-12-02T16:00:00|14500|12",
            "JOG-03|Norte|2026-12-03T18:00:00|9800|11",
            "JOG-04|Leste|2026-12-04T19:00:00|11200|15",
            "JOG-05|Oeste|2026-12-05T20:00:00|8500",  # null_padding
            "JOG-06|Sul|2026-12-06T17:00:00|13100|14.75",  # promocao tardia integer -> decimal
        ]
        cfg = SniffConfig(sample_size=3, full_scan_threshold_rows=3)
        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="operacao_estadio.csv", config=cfg)

        self.assertIsNone(tentar_detectar_perfil_dominio(tabela.columns))
        self.assertEqual(tabela.report.dialect.skip_rows, 2)
        self.assertEqual(tabela.report.dialect.delimiter, "|")
        self.assertEqual(tabela.report.padded_rows_count, 1)

        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}
        self.assertEqual(cols["jogo_id"].analytical_role, "identifier")
        self.assertEqual(cols["portao"].analytical_role, "dimension")
        self.assertEqual(cols["horario_abertura"].analytical_role, "temporal")
        self.assertEqual(cols["publico_estimado"].analytical_role, "metric")
        self.assertEqual(cols["receita_index"].inferred_type, "decimal")
        self.assertIn("TYPE_PROMOTION", {s.category for s in perfil.quality_signals})
        self.assertIn("NULL_PADDING", {s.category for s in perfil.quality_signals})

    def test_dominio_3_operacoes_tab_sem_cabecalho_us_e_zero_esquerda(self) -> None:
        linhas = [
            '00412\t2026-12-01\t"1,250.75"\tSul',
            '00413\t2026-12-02\t"980.50"\tNorte',
            '00414\t2026-12-03\t"1,120.00"\tSul',
            '00412\t2026-12-01\t"1,250.75"\tSul',  # duplicada
        ]
        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="operacoes_raw.tsv")

        self.assertIsNone(tentar_detectar_perfil_dominio(tabela.columns))
        self.assertEqual(tabela.report.dialect.delimiter, "\t")
        self.assertFalse(tabela.report.has_header)
        self.assertEqual(tabela.columns, ("col_0", "col_1", "col_2", "col_3"))

        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}
        self.assertEqual(cols["col_0"].inferred_type, "string")
        self.assertEqual(tabela.typed_rows[0]["col_0"], "00412")
        self.assertEqual(cols["col_1"].analytical_role, "temporal")
        self.assertEqual(cols["col_2"].inferred_type, "decimal")
        self.assertEqual(cols["col_2"].analytical_role, "metric")
        self.assertEqual(cols["col_3"].analytical_role, "dimension")
        self.assertEqual(perfil.duplicate_row_count, 1)

    def test_dominio_4_catalogo_all_string_e_compatibilidade_dominio(self) -> None:
        linhas = [
            "sku,grupo,resumo_tecnico",
            "SKU-100,Eletronicos,Modulo de comunicacao sem fio com antena externa",
            "SKU-101,Cabos,Cabo blindado de alta durabilidade para uso industrial",
            "SKU-102,Eletronicos,Fonte chaveada estabilizada para painel de controle",
            "SKU-103,Cabos,Conector metalico reforcado com travamento rapido",
        ]
        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="catalogo.csv")
        self.assertIsNone(tentar_detectar_perfil_dominio(tabela.columns))
        self.assertTrue(tabela.report.has_header)

        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}
        self.assertEqual(cols["sku"].analytical_role, "identifier")
        self.assertEqual(cols["grupo"].analytical_role, "dimension")
        self.assertEqual(cols["resumo_tecnico"].analytical_role, "free_text")

        # Schemas de dominio conhecidos continuam sendo reconhecidos mesmo com Sniffer
        csv_cond = (
            "id,data_entrada,prazo_limite,condominio,cnpj,sindico,cpf_sindico,"
            "administradora,etapa_esteira,status_crm,ata_eleicao_valida,"
            "convencao_condominio,cnpj_cartao_ok,comprovante_bancario_ok,"
            "qtd_unidades,valor_taxa_media,ultimo_contato,observacao_crm\n"
            "COND-001,2026-11-25,2026-12-05,Residencial X,11234567000149,Ana,"
            "10123456703,Admin,Concluido,Cadastro Finalizado,SIM,SIM,SIM,SIM,10,500.00,2026-12-02,OK\n"
        )
        csv_lanc = (
            "id,data,descricao,categoria,valor,documento\n"
            "1,2026-12-01,Internet,TI,150.00,11234567000149\n"
        )
        t_cond = sniff_csv_text(csv_cond)
        t_lanc = sniff_csv_text(csv_lanc)
        self.assertEqual(tentar_detectar_perfil_dominio(t_cond.columns), PERFIL_CONDOMINIOS)
        self.assertEqual(tentar_detectar_perfil_dominio(t_lanc.columns), PERFIL_LANCAMENTOS)

        # CSVs exportados do BI (dominio ou agnostico) sao bloqueados
        cols_bi_dom = list(COLUNAS_CONDOMINIOS) + ["execucao_id", "status", "parecer_ia"]
        with self.assertRaises(ValueError):
            tentar_detectar_perfil_dominio(cols_bi_dom)

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "multi.db"
            saida = Path(tmp) / "saida"
            inicializar_banco_analitico(db)
            salvar_perfil_analitico(db, perfil, pasta_saida_bi=saida)
            with (saida / "bi_perfil_colunas.csv").open(encoding="utf-8-sig", newline="") as f:
                cols_bi_ag = csv.DictReader(f).fieldnames or []
            with self.assertRaises(ValueError):
                tentar_detectar_perfil_dominio(cols_bi_ag)

    def test_estresse_csv_super_sujo_anomalias_mistas(self) -> None:
        texto = (
            "# Exportacao de estresse\n"
            "// Gerado automaticamente\n"
            "\n"
            "id_registro;cod_externo;cod_externo;categoria_operacao;qtd_unidades;valor_unitario;data_evento;flag_ativo;observacao_livre\n"
            '1001;00105;00105;Logistica & Carga;12;"1.250,80";2026-11-03;sim;"Entrega ok; sem ""aspas"" quebradas"\n'
            "1002;00210;00210;Logistica & Carga;0;0,00;04/11/2026;nao;Lote zerado por chuva\n"
            '1003;00315;00999;Atendimento VIP;5;"R$ 98.500,00";2026/11/05;true;Outlier extremo de valor\n'
            "1004;00420;00420;Atendimento VIP;-3;-450,25;32/13/2026;false;Valor negativo e data invalida\n"
            "1005;00525;00525;Auditoria;NA;N/A;2026-11-07;1;Linha com campo vazio e N/A\n"
            '1001;00105;00105;Logistica & Carga;12;"1.250,80";2026-11-03;sim;"Entrega ok; sem ""aspas"" quebradas"\n'
            "1007;00735;00735;Operacao Campo;8;310.50;15/02/2025;0;Ponto decimal US misturado\n"
            '1008;00840;00840;Operacao Campo;25;"2.400,00";2026-11-09;sim;"Quebra de linha\ndentro de campo entre aspas"\n'
            "1009;00945;00945;Financeiro;4;1.890,10;2026-11-10;talvez;Valor booleano ambiguo\n"
            "1010;01050;01050;Financeiro;9;500,00\n"
            "1011;01155;01155;Auditoria;15;750,00;2026-11-12;sim;Extra;coluna_sobrando\n"
            "1012;01260;01260;;6;1.100,00;2026-11-13;nao;Categoria vazia no meio do lote\n"
        )
        tabela = sniff_csv_text(texto, source_name="csv_super_sujo_estresse.csv")
        self.assertEqual(tabela.report.dialect.skip_rows, 3)
        self.assertEqual(tabela.report.dialect.delimiter, ";")
        self.assertEqual(tabela.report.padded_row_indices, (9,))
        self.assertEqual(tabela.report.extra_columns_row_indices, (10,))

        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}

        # id_registro segue identifier mesmo com 1 linha duplicada
        self.assertEqual(cols["id_registro"].inferred_type, "integer")
        self.assertEqual(cols["id_registro"].analytical_role, "identifier")

        # data_evento e flag_ativo mantem tipo forte + registram PARSE_ERROR nas celulas ruins
        self.assertEqual(cols["data_evento"].inferred_type, "date")
        self.assertEqual(cols["data_evento"].analytical_role, "temporal")
        self.assertEqual(cols["data_evento"].parse_anomaly_count, 1)

        self.assertEqual(cols["flag_ativo"].inferred_type, "boolean")
        self.assertEqual(cols["flag_ativo"].analytical_role, "dimension")
        self.assertEqual(cols["flag_ativo"].parse_anomaly_count, 1)

        linhas_exp = gerar_linhas_exportacao_agnostica(tabela, perfil)
        # 1001 (idx 0) esta limpa -> OK
        self.assertEqual(linhas_exp[0]["status_qualidade"], "OK")

        # 1004 (idx 3) tem data invalida 32/13/2026 -> CRITICO
        self.assertEqual(linhas_exp[3]["status_qualidade"], "CRITICO")
        self.assertIn("PARSE_ERROR (data_evento)", linhas_exp[3]["sinais_qualidade"])
        self.assertEqual(linhas_exp[3]["data_evento"], "32/13/2026")

        # Duplicata (idx 5) referencia registro 1 (1-based) -> ALERTA
        self.assertEqual(linhas_exp[5]["status_qualidade"], "ALERTA")
        self.assertIn("registro 1", linhas_exp[5]["sinais_qualidade"])

        # 1009 (idx 8) tem booleano invalido 'talvez' -> CRITICO
        self.assertEqual(linhas_exp[8]["status_qualidade"], "CRITICO")
        self.assertIn("PARSE_ERROR (flag_ativo)", linhas_exp[8]["sinais_qualidade"])

        # 1010 (idx 9) tem menos colunas (NULL_PADDING) -> CRITICO
        self.assertEqual(linhas_exp[9]["status_qualidade"], "CRITICO")
        self.assertIn("NULL_PADDING", linhas_exp[9]["sinais_qualidade"])

        # 1011 (idx 10) tem coluna excedente -> CRITICO
        self.assertEqual(linhas_exp[10]["status_qualidade"], "CRITICO")
        self.assertIn("EXTRA_COLUMNS", linhas_exp[10]["sinais_qualidade"])


if __name__ == "__main__":
    unittest.main()
