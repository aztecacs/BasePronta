import csv
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from banco import (
    classificar_tipo_pendencia,
    excluir_execucao,
    exportar_csvs_bi,
    inicializar_banco,
    salvar_execucao,
)


class TestBanco(unittest.TestCase):
    def test_migracao_banco_legado_preserva_dados(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legado.db"
            with closing(sqlite3.connect(db_path)) as conn:
                conn.execute(
                    """
                    CREATE TABLE execucoes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        executado_em TEXT NOT NULL,
                        arquivo_origem TEXT NOT NULL,
                        total_registros INTEGER NOT NULL,
                        total_ok INTEGER NOT NULL,
                        total_pendentes INTEGER NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE itens_validados (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        execucao_id INTEGER NOT NULL,
                        registro_id TEXT,
                        data_lancamento TEXT,
                        descricao TEXT,
                        categoria TEXT,
                        valor_bruto TEXT,
                        documento TEXT,
                        status TEXT NOT NULL,
                        pendencias TEXT
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO execucoes (executado_em, arquivo_origem, total_registros, total_ok, total_pendentes) "
                    "VALUES ('2026-12-01T10:00:00', 'antigo.csv', 1, 1, 0)"
                )
                conn.commit()

            inicializar_banco(db_path)
            with closing(sqlite3.connect(db_path)) as conn:
                cols_exec = {r[1] for r in conn.execute("PRAGMA table_info(execucoes)").fetchall()}
                cols_itens = {r[1] for r in conn.execute("PRAGMA table_info(itens_validados)").fetchall()}
                cols_cond = {r[1] for r in conn.execute("PRAGMA table_info(condominios_validados)").fetchall()}
                qtd_exec = conn.execute("SELECT COUNT(*) FROM execucoes").fetchone()[0]

            self.assertIn("tipo_processo", cols_exec)
            self.assertIn("prioridade", cols_itens)
            self.assertIn("origem_parecer", cols_itens)
            self.assertIn("prioridade", cols_cond)
            self.assertIn("origem_parecer", cols_cond)
            self.assertEqual(qtd_exec, 1)

    def test_salvar_exportar_bi_pendencias_ultima_execucao_e_excluir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "validador.db"
            saida_bi = tmp_path / "saida"
            inicializar_banco(db_path)

            lanc_res = [
                {
                    "id": "1",
                    "data": "2026-12-01",
                    "descricao": "Internet",
                    "categoria": "TI",
                    "valor": "100.00",
                    "documento": "11234567000149",
                    "prioridade": "Normal",
                    "status": "OK",
                    "pendencias": "",
                    "parecer_ia": "Sem pendencias.",
                    "origem_parecer": "sem_pendencias",
                }
            ]
            cond_1 = [
                {
                    "id": "COND-002",
                    "data_entrada": "2026-11-28",
                    "prazo_limite": "2026-12-06",
                    "condominio": "Edificio Parque Barigui",
                    "cnpj": "12469134000135",
                    "sindico": "Mariana",
                    "cpf_sindico": "10246913495",
                    "administradora": "Parana Admin",
                    "etapa_esteira": "Validacao Documental",
                    "status_crm": "Aguardando Pendencia",
                    "ata_eleicao_valida": "NAO",
                    "convencao_condominio": "SIM",
                    "cnpj_cartao_ok": "SIM",
                    "comprovante_bancario_ok": "SIM",
                    "qtd_unidades": "48",
                    "valor_taxa_media": "890.00",
                    "ultimo_contato": "2026-12-04",
                    "observacao_crm": "Ata vencida",
                    "sla_status": "Atrasado",
                    "prioridade": "Critico",
                    "status": "PENDENTE",
                    "pendencias": "Ata de eleicao invalida ou pendente. | SLA estourado ha 3 dia(s) (prazo: 2026-12-06).",
                    "parecer_ia": "[Modo local | Critico] Escalar cobranca.",
                    "origem_parecer": "local",
                }
            ]
            cond_2 = [dict(cond_1[0], id="COND-003")]

            e_lanc = salvar_execucao(db_path, "lanc.csv", lanc_res, pasta_saida_bi=saida_bi, tipo_processo="lancamentos")
            e_cond_1 = salvar_execucao(db_path, "cond1.csv", cond_1, pasta_saida_bi=saida_bi, tipo_processo="condominios")
            e_cond_2 = salvar_execucao(db_path, "cond2.csv", cond_2, pasta_saida_bi=saida_bi, tipo_processo="condominios")

            p_exec, _, _, p_pend = exportar_csvs_bi(db_path, pasta_saida=saida_bi)
            with p_exec.open(encoding="utf-8-sig", newline="") as f:
                execs = {int(r["id"]): r for r in csv.DictReader(f)}

            self.assertEqual(execs[e_lanc]["eh_ultima_execucao"], "SIM")
            self.assertEqual(execs[e_cond_1]["eh_ultima_execucao"], "NAO")
            self.assertEqual(execs[e_cond_2]["eh_ultima_execucao"], "SIM")

            with p_pend.open(encoding="utf-8-sig", newline="") as f:
                pendencias = list(csv.DictReader(f))
            # Cada execucao de condominio teve 2 pendencias separadas por ' | '
            self.assertEqual(len(pendencias), 4)
            tipos = {p["tipo_pendencia"] for p in pendencias}
            self.assertEqual(tipos, {"Documento: Ata de Eleicao", "SLA Estourado"})

            self.assertTrue(excluir_execucao(db_path, e_cond_2, exportar_bi=True, pasta_saida_bi=saida_bi))
            with p_exec.open(encoding="utf-8-sig", newline="") as f:
                execs_pos = {int(r["id"]): r for r in csv.DictReader(f)}
            self.assertNotIn(e_cond_2, execs_pos)
            self.assertEqual(execs_pos[e_cond_1]["eh_ultima_execucao"], "SIM")

    def test_classificar_tipo_pendencia(self) -> None:
        self.assertEqual(classificar_tipo_pendencia("Comprovante bancario ausente ou invalido."), "Documento: Comprovante Bancario")
        self.assertEqual(classificar_tipo_pendencia("Inconsistencia de CRM: status..."), "Inconsistencia de CRM")
        self.assertEqual(classificar_tipo_pendencia("CNPJ duplicado no lote: '123'."), "Duplicidade no Lote")


if __name__ == "__main__":
    unittest.main()
