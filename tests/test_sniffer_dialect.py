import csv
from decimal import Decimal
import io
from pathlib import Path
import sys
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from sniffer import SniffConfig, padronizar_csv_rfc4180, sniff_csv_bytes, sniff_csv_text


class TestSnifferDialect(unittest.TestCase):
    def test_detecta_delimitadores_basicos(self) -> None:
        casos = {
            ",": "id,nome,valor\n1,Item A,10.50\n2,Item B,20.00\n",
            ";": "id;nome;valor\n1;Item A;10,50\n2;Item B;20,00\n",
            "\t": "id\tnome\tvalor\n1\tItem A\t10.50\n2\tItem B\t20.00\n",
            "|": "id|nome|valor\n1|Item A|10.50\n2|Item B|20.00\n",
        }
        for delim, texto in casos.items():
            tabela = sniff_csv_text(texto)
            self.assertEqual(tabela.report.dialect.delimiter, delim)
            self.assertEqual(tabela.report.dialect.column_count, 3)
            self.assertEqual(len(tabela.typed_rows), 2)
            self.assertGreaterEqual(tabela.report.dialect.confidence, 0.85)

    def test_cp1252_e_normalizacao_quebras_linha(self) -> None:
        texto = "id;titulo;cidade\r\n1;Relatório Geral;São Paulo\r\n2;Ação Rápida;Curitiba\r\n"
        tabela = sniff_csv_bytes(texto.encode("cp1252"))
        self.assertEqual(tabela.report.dialect.encoding, "cp1252")
        self.assertEqual(tabela.report.dialect.original_newline, "\r\n")
        self.assertEqual(tabela.report.dialect.newline_normalized, "\n")
        self.assertEqual(tabela.typed_rows[0]["titulo"], "Relatório Geral")
        self.assertEqual(tabela.typed_rows[1]["titulo"], "Ação Rápida")

        texto_cr = "a,b\r1,x\r2,y\r"
        tabela_cr = sniff_csv_text(texto_cr)
        self.assertEqual(tabela_cr.report.dialect.original_newline, "\r")
        self.assertEqual(len(tabela_cr.typed_rows), 2)

    def test_descarta_comentarios_vazias_e_titulo_inicial(self) -> None:
        texto = (
            "\n"
            "# Exportado automaticamente pelo sistema\n"
            "// Versao 2.1\n"
            "Relatorio Mensal de Operacoes\n"
            "codigo;quantidade;status\n"
            "A1;10;ativo\n"
            "A2;20;inativo\n"
            "\n"
        )
        tabela = sniff_csv_text(texto)
        self.assertEqual(tabela.report.dialect.skip_rows, 4)
        self.assertEqual(tabela.report.dialect.delimiter, ";")
        self.assertEqual(tabela.columns, ("codigo", "quantidade", "status"))
        self.assertEqual(len(tabela.typed_rows), 2)
        self.assertTrue(len(tabela.report.warnings) >= 2)

    def test_aspas_simples_duplas_e_escapes(self) -> None:
        texto_doublequote = (
            'id,obs,valor\n'
            '1,"Texto com, virgula e ""aspas"" internas",15.5\n'
            '2,"Outra linha; normal",25.0\n'
        )
        t1 = sniff_csv_text(texto_doublequote)
        self.assertEqual(t1.report.dialect.quotechar, '"')
        self.assertTrue(t1.report.dialect.doublequote)
        self.assertEqual(
            t1.typed_rows[0]["obs"],
            'Texto com, virgula e "aspas" internas',
        )

        texto_backslash = (
            'id,obs,valor\n'
            '1,"Texto com \\"aspas\\" escapadas",15.5\n'
            '2,"Outro texto, valido",25.0\n'
        )
        t2 = sniff_csv_text(texto_backslash)
        self.assertEqual(t2.report.dialect.quotechar, '"')
        self.assertEqual(t2.report.dialect.escapechar, "\\")
        self.assertFalse(t2.report.dialect.doublequote)
        self.assertEqual(
            t2.typed_rows[0]["obs"],
            'Texto com "aspas" escapadas',
        )

        texto_simples = (
            "id;nome;nota\n"
            "1;'Silva; Joao';10\n"
            "2;'Souza; Maria';20\n"
        )
        t3 = sniff_csv_text(texto_simples)
        self.assertEqual(t3.report.dialect.delimiter, ";")
        self.assertEqual(t3.report.dialect.quotechar, "'")
        self.assertEqual(t3.typed_rows[0]["nome"], "Silva; Joao")

    def test_null_padding_em_linhas_truncadas(self) -> None:
        texto = (
            "id,col_a,col_b,col_c\n"
            "1,x,y,10\n"
            "2,z\n"
            "3,w,k,30\n"
        )
        tabela = sniff_csv_text(texto)
        self.assertTrue(tabela.report.dialect.null_padding)
        self.assertEqual(tabela.report.padded_rows_count, 1)
        self.assertIsNone(tabela.typed_rows[1]["col_b"])
        self.assertIsNone(tabela.typed_rows[1]["col_c"])

    def test_overrides_explicitos(self) -> None:
        texto = (
            "linha ignorada 1\n"
            "10|alpha|true\n"
            "20|beta|false\n"
        )
        cfg = SniffConfig(
            encoding="latin-1",
            delimiter="|",
            has_header=False,
            skip_rows=1,
            null_padding=False,
        )
        tabela = sniff_csv_bytes(texto.encode("latin-1"), config=cfg)
        self.assertEqual(tabela.report.dialect.encoding, "latin-1")
        self.assertEqual(tabela.report.dialect.delimiter, "|")
        self.assertEqual(tabela.report.dialect.skip_rows, 1)
        self.assertFalse(tabela.report.has_header)
        self.assertEqual(tabela.report.header_reason, "override_explicito")
        self.assertEqual(tabela.columns, ("col_0", "col_1", "col_2"))
        self.assertEqual(
            set(tabela.report.dialect.overrides_applied),
            {"encoding", "delimiter", "has_header", "skip_rows", "null_padding"},
        )

    def test_type_score_desempata_ponto_e_virgula_com_decimal_virgula(self) -> None:
        # Tanto ';' quanto ',' produzem 3 colunas com 100% de consistencia na amostra
        texto = (
            "cod;preco;desconto\n"
            "A1;100,50;12,30\n"
            "A2;250,75;15,00\n"
            "A3;310,00;20,40\n"
        )
        # No cabecalho nao ha virgula, entao ajustamos para caso onde ',' tem mesma contagem ou mais
        texto_empate = (
            "c1,a;c2,b;c3\n"
            "1;100,50;12,30\n"
            "2;250,75;15,00\n"
            "3;310,00;20,40\n"
        )
        tabela = sniff_csv_text(texto_empate)
        self.assertEqual(tabela.report.dialect.delimiter, ";")
        self.assertEqual(tabela.typed_rows[0]["c2,b"], Decimal("100.50"))
        self.assertEqual(tabela.typed_rows[0]["c3"], Decimal("12.30"))
        self.assertGreater(tabela.report.dialect.candidates_evaluated[0].type_score or 0.0, 0.7)

    def test_poda_candidatos_fracos_e_toggle_no_pruning(self) -> None:
        # ',' gera 2 colunas em 2 de 3 linhas (mode_cols=2, consistency=0.6667), enquanto ';' gera 3 colunas (1.0)
        texto = (
            "id;valor;obs\n"
            "1;10;texto,a\n"
            "2;20;texto,b\n"
            "3;30;simples\n"
        )
        cfg_pruned = SniffConfig(
            candidate_delimiters=(";", ","),
            candidate_quotechars=('"', None),
            candidate_escapechars=(None,),
            use_type_score_pruning=True,
        )
        t_pruned = sniff_csv_text(texto, config=cfg_pruned)
        self.assertEqual(t_pruned.report.dialect.delimiter, ";")
        cands_virgula = [c for c in t_pruned.report.dialect.candidates_evaluated if c.delimiter == ","]
        self.assertTrue(cands_virgula)
        self.assertTrue(all(c.pruned and c.type_score is None for c in cands_virgula))

        cfg_no_prune = SniffConfig(
            candidate_delimiters=(";", ","),
            candidate_quotechars=('"', None),
            candidate_escapechars=(None,),
            use_type_score_pruning=False,
        )
        t_no_prune = sniff_csv_text(texto, config=cfg_no_prune)
        cands_virgula_np = [c for c in t_no_prune.report.dialect.candidates_evaluated if c.delimiter == ","]
        self.assertTrue(any(not c.pruned and c.type_score is not None for c in cands_virgula_np))

    def test_max_sample_chars_limita_amostra(self) -> None:
        texto = (
            "id;descricao;valor\n"
            "1;" + ("X" * 80) + ";10,50\n"
            "2;" + ("Y" * 80) + ";20,50\n"
            "3;" + ("Z" * 80) + ";30,50\n"
            "4;" + ("W" * 80) + ";40,50\n"
        )
        tabela = sniff_csv_text(texto, config=SniffConfig(max_sample_chars=120))
        self.assertEqual(tabela.report.dialect.delimiter, ";")
        self.assertEqual(len(tabela.typed_rows), 4)

    def test_padronizar_csv_rfc4180_puro(self) -> None:
        texto = (
            "# Comentario inicial\n"
            'id;nome;valor\n'
            '1;"Item \\"Especial\\", Ação";10,50\n'
            '2;Simples\n'
        )
        tabela = sniff_csv_bytes(texto.encode("cp1252"))
        rfc_texto = padronizar_csv_rfc4180(tabela, incluir_cabecalho=True)

        self.assertIn("\r\n", rfc_texto)
        self.assertNotIn("status_qualidade", rfc_texto)
        self.assertNotIn("qtd_nulos_linha", rfc_texto)

        lido = list(
            csv.reader(
                io.StringIO(rfc_texto, newline=""),
                delimiter=",",
                quotechar='"',
                doublequote=True,
            )
        )
        self.assertEqual(lido[0], ["id", "nome", "valor"])
        self.assertEqual(lido[1], ["1", 'Item "Especial", Ação', "10,50"])
        self.assertEqual(lido[2], ["2", "Simples", ""])

    def test_descarta_comentario_bloco_e_titulo_com_delimitador_em_aspas(self) -> None:
        texto = (
            "/* Bloco de observacao inicial antes do cabecalho real */\n"
            "/* Bloco multilinha\n"
            "   segunda linha do bloco */\n"
            "Titulo Solto Antes Da Tabela\n"
            "id_registro;valor;obs\n"
            '1001;"10,50";"Entrega ok; sem ""aspas"" quebradas"\n'
            '1002;"20,00";"Normal"\n'
        )
        tabela = sniff_csv_text(texto)
        self.assertEqual(tabela.report.dialect.skip_rows, 4)
        self.assertEqual(tabela.columns, ("id_registro", "valor", "obs"))
        self.assertEqual(len(tabela.typed_rows), 2)
        self.assertEqual(
            tabela.typed_rows[0]["obs"],
            'Entrega ok; sem "aspas" quebradas',
        )


if __name__ == "__main__":
    unittest.main()
