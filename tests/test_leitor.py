from pathlib import Path
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from leitor import decodificar_bytes_csv, detectar_delimitador, ler_csv, ler_csv_bytes


class TestLeitor(unittest.TestCase):
    def test_decodificacao_e_delimitador_cp1252_ponto_e_virgula(self) -> None:
        conteudo = "id;condominio;observacao_crm\n1;Condomínio Ação;Sem pendência\n\n"
        dados_bytes = conteudo.encode("cp1252")

        texto = decodificar_bytes_csv(dados_bytes)
        self.assertEqual(detectar_delimitador(texto), ";")

        colunas, registros = ler_csv_bytes(dados_bytes)
        self.assertEqual(colunas, ["id", "condominio", "observacao_crm"])
        self.assertEqual(len(registros), 1)
        self.assertEqual(registros[0]["condominio"], "Condomínio Ação")

    def test_delimitador_virgula_preserva_ponto_e_virgula_interno(self) -> None:
        conteudo = (
            "id,condominio,observacao_crm\n"
            "COND-002,Edificio Barigui,Ata vencida; solicitado novo registro; aguardar\n"
        )
        dados_bytes = conteudo.encode("utf-8-sig")

        colunas, registros = ler_csv_bytes(dados_bytes)
        self.assertEqual(colunas, ["id", "condominio", "observacao_crm"])
        self.assertEqual(
            registros[0]["observacao_crm"],
            "Ata vencida; solicitado novo registro; aguardar",
        )

    def test_ler_csv_arquivo_inexistente_lanca_erro(self) -> None:
        with self.assertRaises(FileNotFoundError):
            ler_csv(BASE_DIR / "data" / "entrada" / "nao_existe_12345.csv")

    def test_ler_csv_em_disco_ignora_linhas_vazias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "teste.csv"
            caminho.write_text(
                "id,nome\n1,  Ana  \n   ,   \n2,Bruno\n",
                encoding="utf-8-sig",
            )
            registros = ler_csv(caminho)
            self.assertEqual(registros, [{"id": "1", "nome": "Ana"}, {"id": "2", "nome": "Bruno"}])


if __name__ == "__main__":
    unittest.main()
