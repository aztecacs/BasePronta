from contextlib import closing
import csv
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from analitica import (
    excluir_execucao_analitica,
    exportar_csvs_bi_analitico,
    gerar_linhas_exportacao_agnostica,
    inicializar_banco_analitico,
    perfilar_tabela,
    salvar_perfil_analitico,
)
from sniffer import sniff_csv_text
from validador import tentar_detectar_perfil_dominio


class TestAnaliticaBI(unittest.TestCase):
    def test_papeis_estatisticas_outliers_duplicidade_e_nulos(self) -> None:
        linhas = [
            "codigo,data_ref,categoria,ativo,valor,observacao,vazia",
            "ID-001,2026-12-01,Norte,sim,100.00,Registro inicial,",
            "ID-002,2026-12-02,Sul,nao,105.00,Registro dois,",
            "ID-003,2026-12-03,Norte,sim,110.00,Registro tres,",
            "ID-004,2026-12-04,Leste,sim,102.00,Registro quatro,",
            "ID-005,2026-12-05,Norte,nao,108.00,,",
            "ID-006,2026-12-06,Sul,sim,98.00,,",
            "ID-007,2026-12-07,Oeste,nao,101.00,,",
            "ID-008,2026-12-08,Norte,sim,5000.00,,",  # outlier IQR
            "ID-001,2026-12-01,Norte,sim,100.00,Registro inicial,",  # linha duplicada exata
        ]
        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="amostra_generica.csv")
        perfil = perfilar_tabela(tabela)

        cols = {c.sanitized_name: c for c in perfil.columns}
        self.assertEqual(cols["codigo"].analytical_role, "identifier")
        self.assertEqual(cols["data_ref"].analytical_role, "temporal")
        self.assertEqual(cols["categoria"].analytical_role, "dimension")
        self.assertEqual(cols["ativo"].analytical_role, "dimension")
        self.assertEqual(cols["valor"].analytical_role, "metric")
        self.assertEqual(cols["observacao"].analytical_role, "free_text")
        self.assertEqual(cols["vazia"].analytical_role, "empty")

        self.assertEqual(perfil.duplicate_row_count, 1)
        self.assertEqual(cols["valor"].outlier_count, 1)
        self.assertAlmostEqual(cols["valor"].sum_value, 5824.0)
        self.assertAlmostEqual(cols["valor"].median_value, 102.0)
        self.assertGreater(cols["valor"].stdev_value, 0.0)
        self.assertEqual(cols["data_ref"].min_value, "2026-12-01")
        self.assertEqual(cols["data_ref"].max_value, "2026-12-08")

        categorias_sinais = {s.category for s in perfil.quality_signals}
        self.assertIn("OUTLIER", categorias_sinais)
        self.assertIn("DUPLICATE_ROW", categorias_sinais)
        self.assertIn("EMPTY_COLUMN", categorias_sinais)
        self.assertIn("HIGH_NULL_RATE", categorias_sinais)

    def test_top_n_dimensoes_agrupa_outros(self) -> None:
        linhas = ["item,grupo"]
        for i in range(1, 8):
            linhas.append(f"I-{i:02d},G{i % 4}")
        tabela = sniff_csv_text("\n".join(linhas) + "\n")
        perfil = perfilar_tabela(tabela, top_n_categories=2)

        dims = [d for d in perfil.dimension_summaries if d.column_name == "grupo"]
        self.assertEqual(len(dims), 3)
        self.assertEqual(dims[-1].category_value, "(Outros)")

    def test_banco_analitico_e_exportacao_bi_e_exclusao(self) -> None:
        tabela1 = sniff_csv_text(
            "id,cat,valor\n1,A,10\n2,B,20\n3,A,30\n",
            source_name="arq1.csv",
        )
        tabela2 = sniff_csv_text(
            "id,cat,valor\n1,X,100\n2,Y,200\n3,X,300\n",
            source_name="arq2.csv",
        )
        p1 = perfilar_tabela(tabela1)
        p2 = perfilar_tabela(tabela2)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "analitico.db"
            saida_bi = tmp_path / "saida"

            inicializar_banco_analitico(db_path)
            e1 = salvar_perfil_analitico(db_path, p1, modo_analise="generico", pasta_saida_bi=saida_bi)
            e2 = salvar_perfil_analitico(db_path, p2, modo_analise="generico", pasta_saida_bi=saida_bi)

            p_cat, p_cols, p_dims, p_qual = exportar_csvs_bi_analitico(db_path, pasta_saida=saida_bi)
            self.assertTrue(p_cat.exists())
            self.assertTrue(p_cols.exists())
            self.assertTrue(p_dims.exists())
            self.assertTrue(p_qual.exists())

            with p_cat.open(encoding="utf-8-sig", newline="") as f:
                cats = {int(r["execucao_id"]): r for r in csv.DictReader(f)}
            self.assertEqual(cats[e1]["eh_ultima_execucao"], "NAO")
            self.assertEqual(cats[e2]["eh_ultima_execucao"], "SIM")

            with p_cols.open(encoding="utf-8-sig", newline="") as f:
                cols_rows = list(csv.DictReader(f))
            self.assertEqual(len(cols_rows), 6)

            self.assertTrue(excluir_execucao_analitica(db_path, e2, exportar_bi=True, pasta_saida_bi=saida_bi))
            with p_cat.open(encoding="utf-8-sig", newline="") as f:
                cats_pos = {int(r["execucao_id"]): r for r in csv.DictReader(f)}
            self.assertNotIn(e2, cats_pos)
            self.assertEqual(cats_pos[e1]["eh_ultima_execucao"], "SIM")

            with closing(sqlite3.connect(db_path)) as conn:
                qtd = conn.execute("SELECT COUNT(*) FROM sniffer_execucoes").fetchone()[0]
            self.assertEqual(qtd, 1)

    def test_gerar_linhas_exportacao_agnostica_e_bloqueio_reprocessamento(self) -> None:
        linhas = [
            "cod;ativo;valor;data_reg",
            "00412;sim;100,00;2026-12-01",
            "00413;nao;105,00;2026-12-02",
            "00414;sim;102,00;2026-12-03",
            "00415;nao;99,00;2026-12-04",
            "00416;sim;5000,00;2026-12-05",
            "00417;nao;;2026-12-06",
            "00412;sim;100,00;2026-12-01",
        ]
        tabela = sniff_csv_text("\n".join(linhas) + "\n")
        perfil = perfilar_tabela(tabela)
        exportadas = gerar_linhas_exportacao_agnostica(tabela, perfil)

        self.assertEqual(len(exportadas), 7)
        self.assertEqual(exportadas[0]["cod"], "00412")
        self.assertEqual(exportadas[0]["ativo"], "true")
        self.assertEqual(exportadas[0]["valor"], "100.00")
        self.assertEqual(exportadas[0]["data_reg"], "2026-12-01")
        self.assertEqual(exportadas[0]["status_qualidade"], "OK")

        # Linha 4 tem outlier (5000.00)
        self.assertEqual(exportadas[4]["status_qualidade"], "ALERTA")
        self.assertIn("OUTLIER", exportadas[4]["sinais_qualidade"])

        # Linha 5 tem nulo (valor vazio)
        self.assertEqual(exportadas[5]["qtd_nulos_linha"], "1")
        self.assertEqual(exportadas[5]["status_qualidade"], "ALERTA")
        self.assertIn("NULL_VALUES (valor)", exportadas[5]["sinais_qualidade"])

        # Linha 6 e duplicada
        self.assertEqual(exportadas[6]["status_qualidade"], "ALERTA")
        self.assertIn("DUPLICATE_ROW", exportadas[6]["sinais_qualidade"])

        # Verifica que bi_qualidade_ocorrencias.csv grava linha 1-based (outlier na linha 5, duplicata na linha 7)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "qual.db"
            saida_bi = tmp_path / "saida"
            inicializar_banco_analitico(db_path)
            salvar_perfil_analitico(db_path, perfil, pasta_saida_bi=saida_bi)
            with (saida_bi / "bi_qualidade_ocorrencias.csv").open(encoding="utf-8-sig", newline="") as f:
                quals = list(csv.DictReader(f))
            linhas_outlier = [q["linha"] for q in quals if q["categoria_qualidade"] == "OUTLIER"]
            linhas_dup = [q["linha"] for q in quals if q["categoria_qualidade"] == "DUPLICATE_ROW"]
            self.assertEqual(linhas_outlier, ["5"])
            self.assertEqual(linhas_dup, ["7"])

        # CSV exportado nao pode ser reprocessado por conter colunas reservadas
        with self.assertRaises(ValueError):
            tentar_detectar_perfil_dominio(exportadas[0].keys())

    def test_codigos_inteiros_baixa_unicidade_viram_dimension_sem_outliers(self) -> None:
        linhas = ["cod_grupo,cod_unidade,valor_medida"]
        grupos = [20000, 26000, 36000]
        unidades = [110001, 110002, 110003, 110004, 110005]
        for i in range(100):
            val = 9999.0 if i == 99 else 10.0 + (i % 15) + (i * 0.01)
            linhas.append(f"{grupos[i % 3]},{unidades[i % 5]},{val:.2f}")

        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="codigos_categoricos.csv")
        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}

        for col_cod in ("cod_grupo", "cod_unidade"):
            self.assertEqual(cols[col_cod].inferred_type, "integer")
            self.assertEqual(cols[col_cod].analytical_role, "dimension")
            self.assertEqual(cols[col_cod].outlier_count, 0)
            self.assertIsNone(cols[col_cod].sum_value)
            self.assertTrue(any(d.column_name == col_cod for d in perfil.dimension_summaries))

        self.assertEqual(cols["valor_medida"].analytical_role, "metric")
        self.assertEqual(cols["valor_medida"].outlier_count, 1)

    def test_teto_sinais_outlier_e_resumo_preserva_contagem_total(self) -> None:
        linhas = ["valor"]
        for _ in range(30):
            linhas.append("10.00")
        extremos = [200, 300, 400, 500, 600, 700, 800, 9000, 10000, 11000]
        for v in extremos:
            linhas.append(f"{v}.00")

        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="muitos_outliers.csv")
        perfil = perfilar_tabela(tabela, max_outlier_signals_per_column=3)
        cols = {c.sanitized_name: c for c in perfil.columns}

        self.assertEqual(cols["valor"].outlier_count, 10)
        sinais_out = [s for s in perfil.quality_signals if s.category == "OUTLIER"]
        sinais_resumo = [s for s in perfil.quality_signals if s.category == "OUTLIER_SUMMARY"]
        self.assertEqual(len(sinais_out), 3)
        self.assertEqual([s.raw_value for s in sinais_out], ["9000.00", "10000.00", "11000.00"])
        self.assertEqual(len(sinais_resumo), 1)
        self.assertIsNone(sinais_resumo[0].row_index)
        self.assertEqual(sinais_resumo[0].raw_value, "10")

    def test_dimensao_media_cardinalidade_em_base_grande(self) -> None:
        linhas = ["categoria_media,medida"]
        for i in range(6000):
            linhas.append(f"Grupo_{i % 60:02d},{10 + (i % 5)}")

        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="base_grande.csv")
        perfil = perfilar_tabela(tabela)
        cols = {c.sanitized_name: c for c in perfil.columns}

        self.assertEqual(cols["categoria_media"].analytical_role, "dimension")
        dims = [d for d in perfil.dimension_summaries if d.column_name == "categoria_media"]
        self.assertEqual(len(dims), 16)
        self.assertEqual(dims[-1].category_value, "(Outros)")

    def test_exportacao_agnostica_trim_espacos_e_status_critico_vs_alerta(self) -> None:
        linhas = [
            "cod;texto;data_ref;valor",
            "  ABC-001  ;  Item Limpo   ;2026-12-01;10.00",
            "  ABC-002  ;  Com Nulo     ;2026-12-02;",
            "  ABC-003  ;  Data Quebrada;31/02/2026;20.00",
        ]
        for i in range(4, 13):
            linhas.append(f"  ABC-{i:03d}  ;  Item {i}   ;2026-12-{i:02d};15.00")
        tabela = sniff_csv_text("\n".join(linhas) + "\n", source_name="trim_e_status.csv")
        perfil = perfilar_tabela(tabela)
        exportadas = gerar_linhas_exportacao_agnostica(tabela, perfil)

        self.assertEqual(exportadas[0]["cod"], "ABC-001")
        self.assertEqual(exportadas[0]["texto"], "Item Limpo")
        self.assertEqual(exportadas[0]["status_qualidade"], "OK")
        self.assertEqual(exportadas[1]["status_qualidade"], "ALERTA")
        self.assertEqual(exportadas[2]["status_qualidade"], "CRITICO")
        self.assertEqual(exportadas[2]["texto"], "Data Quebrada")

    def test_zero_acoplamento_dominio_em_analitica(self) -> None:
        termos_proibidos = (
            "condominio",
            "sindico",
            "cnpj",
            "cpf",
            "lancamento",
            "administradora",
            "etapa_esteira",
            "show",
            "ingresso",
            "estadio",
            "cantor",
            "validador",
            "ia_parecer",
        )
        analitica_dir = BASE_DIR / "src" / "analitica"
        for py_file in analitica_dir.glob("*.py"):
            conteudo = py_file.read_text(encoding="utf-8").lower()
            for termo in termos_proibidos:
                self.assertNotIn(
                    termo,
                    conteudo,
                    f"Termo de dominio '{termo}' encontrado em {py_file.name}",
                )


if __name__ == "__main__":
    unittest.main()
