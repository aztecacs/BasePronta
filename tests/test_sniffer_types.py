from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import sys
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from sniffer import SniffConfig, sniff_csv_text


class TestSnifferTypes(unittest.TestCase):
    def test_cadeia_eliminacao_e_tipos_fisicos(self) -> None:
        texto = (
            "ativo,flag_num,qtd,preco_br,preco_us,data_iso,data_br,criado_em,codigo_zero,obs\n"
            "sim,1,10,\"R$ 1.234,56\",\"1,234.56\",2026-12-01,01/12/2026,2026-12-01T10:15:00,00412,Texto A\n"
            "nao,0,25,\"R$ 99,90\",\"99.90\",2026-12-02,15/12/2026,2026-12-02 18:30:00,00413,NA\n"
            "true,1,30,\"250,00\",\"250.00\",2026-12-03,20/12/2026,2026-12-03T08:00:00Z,00414,-\n"
        )
        tabela = sniff_csv_text(texto)
        perfis = {c.sanitized_name: c for c in tabela.report.columns}

        self.assertEqual(perfis["ativo"].inferred_type, "boolean")
        self.assertEqual(perfis["flag_num"].inferred_type, "integer")
        self.assertEqual(perfis["qtd"].inferred_type, "integer")
        self.assertEqual(perfis["preco_br"].inferred_type, "decimal")
        self.assertEqual(perfis["preco_br"].detected_format, "br_decimal")
        self.assertEqual(perfis["preco_us"].inferred_type, "decimal")
        self.assertEqual(perfis["preco_us"].detected_format, "us_decimal")
        self.assertEqual(perfis["data_iso"].inferred_type, "date")
        self.assertEqual(perfis["data_br"].inferred_type, "date")
        self.assertEqual(perfis["data_br"].detected_format, "%d/%m/%Y")
        self.assertEqual(perfis["criado_em"].inferred_type, "datetime")
        self.assertEqual(perfis["codigo_zero"].inferred_type, "string")
        self.assertEqual(perfis["obs"].inferred_type, "string")

        # Verifica tipos convertidos reais na TypedTable
        r0 = tabela.typed_rows[0]
        self.assertIs(r0["ativo"], True)
        self.assertEqual(r0["flag_num"], 1)
        self.assertEqual(r0["preco_br"], Decimal("1234.56"))
        self.assertEqual(r0["preco_us"], Decimal("1234.56"))
        self.assertEqual(r0["data_iso"], date(2026, 12, 1))
        self.assertEqual(r0["data_br"], date(2026, 12, 1))
        self.assertIsInstance(r0["criado_em"], datetime)
        self.assertEqual(r0["codigo_zero"], "00412")
        self.assertIsNone(tabela.typed_rows[1]["obs"])
        self.assertIsNone(tabela.typed_rows[2]["obs"])

        # Verifica auditoria de candidatos eliminados
        eliminados_qtd = {e.candidate_type for e in perfis["qtd"].eliminated_candidates}
        self.assertIn("boolean", eliminados_qtd)

    def test_promocao_tardia_alem_da_amostra(self) -> None:
        linhas = ["id,medida,evento"]
        for i in range(1, 10):
            linhas.append(f"{i},{i * 10},2026-12-0{i}")
        # Linha 10 (fora de sample_size=5) exige integer -> decimal e date -> datetime
        linhas.append("10,12.50,2026-12-10 14:30:00")
        texto = "\n".join(linhas) + "\n"

        cfg = SniffConfig(sample_size=5, full_scan_threshold_rows=5)
        tabela = sniff_csv_text(texto, config=cfg)
        perfis = {c.sanitized_name: c for c in tabela.report.columns}

        self.assertEqual(perfis["medida"].inferred_type, "decimal")
        self.assertEqual(perfis["medida"].promotions[0].from_type, "integer")
        self.assertEqual(perfis["medida"].promotions[0].to_type, "decimal")
        self.assertEqual(tabela.typed_rows[9]["medida"], Decimal("12.50"))

        self.assertEqual(perfis["evento"].inferred_type, "datetime")
        self.assertEqual(perfis["evento"].promotions[0].from_type, "date")
        self.assertEqual(perfis["evento"].promotions[0].to_type, "datetime")
        self.assertIsInstance(tabela.typed_rows[9]["evento"], datetime)

    def test_anomalia_isolada_vs_strict_types(self) -> None:
        linhas = ["seq,valor"]
        for i in range(1, 25):
            linhas.append(f"{i},{i * 10}")
        linhas.append("25,ERRO_MANUAL")  # 1/25 = 4% <= 5%
        texto = "\n".join(linhas) + "\n"

        t_flex = sniff_csv_text(
            texto,
            config=SniffConfig(sample_size=20, full_scan_threshold_rows=20, strict_types=False),
        )
        perf_flex = {c.sanitized_name: c for c in t_flex.report.columns}
        self.assertEqual(perf_flex["valor"].inferred_type, "integer")
        self.assertEqual(perf_flex["valor"].conversion_errors, 1)
        self.assertIsNone(t_flex.typed_rows[24]["valor"])
        self.assertEqual(t_flex.raw_rows[24]["valor"], "ERRO_MANUAL")
        self.assertEqual(len(t_flex.report.anomalies), 1)
        self.assertEqual(t_flex.report.anomalies[0].row_index, 24)

        t_strict = sniff_csv_text(
            texto,
            config=SniffConfig(sample_size=20, full_scan_threshold_rows=20, strict_types=True),
        )
        perf_strict = {c.sanitized_name: c for c in t_strict.report.columns}
        self.assertEqual(perf_strict["valor"].inferred_type, "string")
        self.assertEqual(perf_strict["valor"].conversion_errors, 0)
        self.assertEqual(t_strict.typed_rows[24]["valor"], "ERRO_MANUAL")
        self.assertEqual(perf_strict["valor"].promotions[0].reason, "modo_estrito")

    def test_deteccao_cabecalho_sem_cabecalho_e_all_string_e_sanitizacao(self) -> None:
        sem_cab = (
            "101,Ana,150.00,2026-12-01\n"
            "102,Bruno,200.00,2026-12-02\n"
            "103,Carla,350.00,2026-12-03\n"
        )
        t_sem = sniff_csv_text(sem_cab)
        self.assertFalse(t_sem.report.has_header)
        self.assertEqual(t_sem.columns, ("col_0", "col_1", "col_2", "col_3"))
        self.assertEqual(len(t_sem.typed_rows), 3)

        all_str_com_cab = (
            "codigo_item,categoria,descricao_curta\n"
            "X1,Categoria A,Item de catalogo azul\n"
            "X2,Categoria B,Item de catalogo verde\n"
            "X3,Categoria A,Item de catalogo vermelho\n"
        )
        t_str_cab = sniff_csv_text(all_str_com_cab)
        self.assertTrue(t_str_cab.report.has_header)

        all_str_sem_cab = (
            "Ana,Curitiba,Ativo\n"
            "Bruno,Curitiba,Ativo\n"
            "Ana,Londrina,Inativo\n"
        )
        t_str_sem = sniff_csv_text(all_str_sem_cab)
        self.assertFalse(t_str_sem.report.has_header)

        nomes_duplicados = (
            ",valor,valor,valor_2\n"
            "A,10,20,30\n"
            "B,40,50,60\n"
        )
        t_san = sniff_csv_text(nomes_duplicados)
        self.assertEqual(t_san.columns, ("col_0", "valor", "valor_2", "valor_2_2"))
        self.assertTrue(t_san.report.column_mappings[0].was_generated)
        self.assertTrue(t_san.report.column_mappings[2].was_deduplicated)

    def test_moeda_us_com_milhar_em_coluna_predominante_br(self) -> None:
        texto = (
            "id;valor\n"
            '1;"1.250,80"\n'
            '2;"R$ 98.500,00"\n'
            '3;"US$ 4,500.90"\n'
            '4;"1.100,00"\n'
        )
        tabela = sniff_csv_text(texto)
        perf = {c.sanitized_name: c for c in tabela.report.columns}
        self.assertEqual(perf["valor"].inferred_type, "decimal")
        self.assertEqual(perf["valor"].conversion_errors, 0)
        self.assertEqual(tabela.typed_rows[2]["valor"], Decimal("4500.90"))

    def test_zero_acoplamento_dominio_em_sniffer(self) -> None:
        termos_proibidos = (
            "condominio",
            "sindico",
            "cnpj",
            "cpf",
            "lancamento",
            "validador",
            "administradora",
            "etapa_esteira",
        )
        sniffer_dir = BASE_DIR / "src" / "sniffer"
        for py_file in sniffer_dir.glob("*.py"):
            conteudo = py_file.read_text(encoding="utf-8").lower()
            for termo in termos_proibidos:
                self.assertNotIn(
                    termo,
                    conteudo,
                    f"Termo de dominio '{termo}' encontrado em {py_file.name}",
                )


if __name__ == "__main__":
    unittest.main()
