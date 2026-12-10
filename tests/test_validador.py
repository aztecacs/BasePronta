from collections import Counter
from datetime import date
from pathlib import Path
import sys
import unittest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from leitor import ler_csv_texto
from validador import (
    COLUNAS_CONDOMINIOS,
    COLUNAS_LANCAMENTOS,
    PERFIL_CONDOMINIOS,
    PERFIL_LANCAMENTOS,
    detectar_perfil,
    normalizar_texto,
    validar_lote,
    validar_registro,
    validar_registro_condominio,
    validar_valor_positivo,
)


FIXTURE_CONDOMINIOS_CSV = """id,data_entrada,prazo_limite,condominio,cnpj,sindico,cpf_sindico,administradora,etapa_esteira,status_crm,ata_eleicao_valida,convencao_condominio,cnpj_cartao_ok,comprovante_bancario_ok,qtd_unidades,valor_taxa_media,ultimo_contato,observacao_crm
COND-001,2026-11-25,2026-12-05,Residencial Araucaria,11234567000149,Carlos Eduardo Mendes,10123456703,Gestao Sul Condominios,Concluido,Cadastro Finalizado,SIM,SIM,SIM,SIM,84,650.00,2026-12-02,Documentacao completa e aprovada no sistema interno
COND-002,2026-11-28,2026-12-06,Edificio Parque Barigui,12469134000135,Mariana Costa Lima,10246913495,Parana Admin Ltda,Validacao Documental,Aguardando Pendencia,NAO,SIM,SIM,SIM,48,890.00,2026-12-04,Ata de eleicao vencida ha 2 meses; solicitado novo registro ao sindico
COND-003,2026-11-30,2026-12-08,Condominio Bosque das Flores,13703701000139,Roberto Alves Souza,10370370147,,Analise Inicial,Em Contato,SIM,NAO,SIM,NAO,32,480.00,2026-12-05,Autogestao sem administradora; faltam convencao e comprovante bancario
COND-004,2026-12-01,2026-12-07,Residencial Pinheirinho,14938268000183,Fernanda Oliveira,4567890123,Curitiba Predial,Validacao Documental,Em Analise,SIM,SIM,SIM,SIM,120,520.00,2026-12-06,CPF do sindico informado com 10 digitos; pendente correcao cadastral
COND-005,2026-12-02,2026-12-07,Torre Alto da XV,16172835000169,Ricardo Teixeira,10617283583,Elite Condominial,Cadastro Interno,Cadastro Finalizado,SIM,SIM,NAO,SIM,60,1150.00,2026-12-07,Status marcado como finalizado no CRM mas cartao CNPJ esta desatualizado
COND-006,2026-12-03,2026-12-12,Condominio Vista Alegre,17407402000108,Patrícia Gomes,10740740253,Gestao Sul Condominios,Concluido,Cadastro Finalizado,SIM,SIM,SIM,SIM,96,590.00,2026-12-08,Registro concluido dentro do SLA sem retrabalho
COND-007,2026-11-20,2026-11-30,Residencial Agua Verde,18641969000107,Julio Cesar Ramos,10864196938,Sulamericana Admin,Validacao Documental,Aguardando Pendencia,NAO,NAO,SIM,NAO,72,740.00,2026-12-01,Prazo da esteira estourado; administradora nao respondeu cobranca de documentos
COND-008,2026-12-04,2026-12-14,Edificio Solar do Iguacu,8901234500012,Luciana Martins,10987653628,Parana Admin Ltda,Validacao Documental,Em Analise,SIM,SIM,SIM,SIM,40,610.00,2026-12-08,CNPJ do condominio com 13 digitos na ficha enviada pelo parceiro
COND-009,2026-12-05,2026-12-15,Condominio Jardim Botanico,21111103000107,Andre Luiz Pereira,11111110301,Curitiba Predial,Cadastro Interno,Em Cadastro,SIM,SIM,SIM,SIM,150,780.00,2026-12-09,Documentacao validada; aguardando inclusao final dos representantes
COND-010,2026-12-06,2026-12-16,Residencial Santa Felicidade,22345670000182,,11234567040,Elite Condominial,Analise Inicial,Em Contato,SIM,SIM,SIM,NAO,54,670.00,2026-12-08,Nome do sindico ausente na ficha inicial e falta comprovante bancario
COND-011,2026-12-07,2026-12-17,Condominio Campo Comprido,23580237000194,Simone Rocha,11358023786,Gestao Sul Condominios,Concluido,Cadastro Finalizado,SIM,SIM,SIM,SIM,64,530.00,2026-12-09,Cadastro completo validado e sincronizado com CRM
COND-012,2026-11-29,2026-12-06,Edificio Batel Prime,24814804000192,Eduardo Nogueira,11481480430,Sulamericana Admin,Validacao Documental,Aguardando Pendencia,SIM,SIM,SIM,NAO,36,1420.00,2026-12-05,Conta bancaria informada esta em nome da administradora e nao do condominio
COND-013,2026-12-08,2026-12-18,Residencial Sao Jose,26049371000151,Camila Dias,11604937157,Parana Admin Ltda,Analise Inicial,Novo Lead,NAO,NAO,NAO,NAO,80,550.00,2026-12-09,Contato inicial realizado; checklist documental enviado ao sindico
COND-014,2026-12-03,2026-12-10,Condominio Portao Sul,27283938000112,Henrique Castro,11728393876,Curitiba Predial,Cadastro Interno,Cadastro Finalizado,SIM,SIM,SIM,SIM,0,620.00,2026-12-08,Quantidade de unidades zerada no cadastro interno; revisar ficha antes de ativar
COND-015,2026-12-09,2026-12-19,Residencial Centro Civico,28518505000161,Beatriz Moraes,11851850546,Gestao Sul Condominios,Validacao Documental,Em Analise,SIM,SIM,SIM,SIM,110,810.00,2026-12-09,Todos os documentos recebidos; em conferencia final de consistencia
"""

FIXTURE_LANCAMENTOS_CSV = """id,data,descricao,categoria,valor,documento
1,2026-12-01,Internet fibra escritorio,Despesas Operacionais,149.90,11234567000149
2,2026-12-02,Compra material limpeza,,85.50,12469134000135
3,2026-12-03,Pagamento fornecedor X,Despesas Operacionais,-200.00,13703701000139
4,31/02/2026,Servico manutencao,Manutencao,450.00,14938268000183
5,2026-12-05,Assinatura software,TI,0,
6,2026-12-06,Consultoria contabil,Servicos Terceiros,850.00,10123456703
7,2026-12-07,Reembolso transporte,Despesas Operacionais,62.40,123456789
"""


class TestValidador(unittest.TestCase):
    def setUp(self) -> None:
        _, self.condominios_base = ler_csv_texto(FIXTURE_CONDOMINIOS_CSV)
        _, self.lancamentos_base = ler_csv_texto(FIXTURE_LANCAMENTOS_CSV)

    def test_detectar_perfil_e_bloqueio_colunas_reservadas(self) -> None:
        self.assertEqual(detectar_perfil(COLUNAS_CONDOMINIOS), PERFIL_CONDOMINIOS)
        self.assertEqual(detectar_perfil(COLUNAS_LANCAMENTOS), PERFIL_LANCAMENTOS)

        with self.assertRaises(ValueError):
            detectar_perfil(["id", "descricao"])

        for col_reservada in (
            "execucao_id",
            "executado_em",
            "parecer_ia",
            "pendencias",
            "sla_status",
            "status",
            "prioridade",
            "origem_parecer",
        ):
            with self.assertRaises(ValueError):
                detectar_perfil(set(COLUNAS_CONDOMINIOS) | {col_reservada})

        cols_bi = list(COLUNAS_CONDOMINIOS) + [
            "execucao_id",
            "executado_em",
            "sla_status",
            "prioridade",
            "status",
            "pendencias",
            "parecer_ia",
            "origem_parecer",
        ]
        with self.assertRaises(ValueError):
            detectar_perfil(cols_bi)

    def test_normalizacao_acentos_e_afirmativos(self) -> None:
        self.assertEqual(normalizar_texto("  Concluído  "), "concluido")

        reg = dict(self.condominios_base[0])
        reg["etapa_esteira"] = "Concluído"
        reg["status_crm"] = "Cadastro Finalizado"
        reg["ata_eleicao_valida"] = "Sim"
        reg["convencao_condominio"] = "S"
        reg["cnpj_cartao_ok"] = "1"
        reg["comprovante_bancario_ok"] = "true"

        res = validar_registro_condominio(reg, data_referencia=date(2026, 12, 9))
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["sla_status"], "Concluido")
        self.assertEqual(res["prioridade"], "Normal")

    def test_mascara_e_modulo_11_cpf_cnpj(self) -> None:
        reg_ok = dict(self.condominios_base[0])
        reg_ok["cnpj"] = "11.234.567/0001-49"
        reg_ok["cpf_sindico"] = "101.234.567-03"
        res_ok = validar_registro_condominio(reg_ok, data_referencia=date(2026, 12, 9))
        self.assertEqual(res_ok["status"], "OK")

        for cnpj_bad in ("11234567000140", "11111111111111"):
            res = validar_registro_condominio(
                dict(self.condominios_base[0], cnpj=cnpj_bad),
                data_referencia=date(2026, 12, 9),
            )
            self.assertEqual(res["status"], "PENDENTE")
            self.assertIn("digito verificador invalido", res["pendencias"])

        for cpf_bad in ("10123456700", "11111111111"):
            res = validar_registro_condominio(
                dict(self.condominios_base[0], cpf_sindico=cpf_bad),
                data_referencia=date(2026, 12, 9),
            )
            self.assertEqual(res["status"], "PENDENTE")
            self.assertIn("digito verificador invalido", res["pendencias"])

        res_letra = validar_registro_condominio(
            dict(self.condominios_base[0], cnpj="11.234.567/000A-49"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertIn("mascara padrao", res_letra["pendencias"])

        lanc_mask = dict(self.lancamentos_base[0], documento="11.234.567/0001-49")
        self.assertEqual(validar_registro(lanc_mask)["status"], "OK")

    def test_validar_valor_positivo_br_e_us(self) -> None:
        for texto, esperado in (
            ("1.150,00", 1150.0),
            ("R$ 1.150,50", 1150.5),
            ("1,150.00", 1150.0),
            ("650.00", 650.0),
            ("480,25", 480.25),
        ):
            ok, num = validar_valor_positivo(texto)
            self.assertTrue(ok, texto)
            self.assertAlmostEqual(num, esperado)

        for invalido in ("0", "-10", "1.2.3,4", "nan", "inf", ""):
            ok, _ = validar_valor_positivo(invalido)
            self.assertFalse(ok, invalido)

    def test_duplicidade_ultimo_contato_e_data_conclusao(self) -> None:
        dup1 = dict(self.condominios_base[0])
        dup2 = dict(self.condominios_base[14], id="COND-001", cnpj="11.234.567/0001-49")
        res_dup = validar_lote([dup1, dup2], data_referencia=date(2026, 12, 9))
        for item in res_dup:
            self.assertIn("ID duplicado no lote", item["pendencias"])
            self.assertIn("CNPJ duplicado no lote", item["pendencias"])
            self.assertEqual(item["prioridade"], "Critico")

        res_ant = validar_registro_condominio(
            dict(self.condominios_base[8], ultimo_contato="2026-12-01"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertIn("anterior a data de entrada", res_ant["pendencias"])

        res_fut = validar_registro_condominio(
            dict(self.condominios_base[8], ultimo_contato="2026-12-10"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertIn("em data futura", res_fut["pendencias"])

        res_sem_contato = validar_registro_condominio(
            dict(self.condominios_base[8], ultimo_contato="2026-12-02"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertIn("Sem atualizacao de contato ha 7 dia(s)", res_sem_contato["pendencias"])
        self.assertEqual(res_sem_contato["prioridade"], "Critico")

        res_prazo = validar_registro_condominio(
            dict(self.condominios_base[0], data_conclusao="2026-12-05"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertEqual(res_prazo["sla_status"], "Concluido no Prazo")
        self.assertEqual(res_prazo["status"], "OK")

        res_atraso = validar_registro_condominio(
            dict(self.condominios_base[0], data_conclusao="2026-12-06"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertEqual(res_atraso["sla_status"], "Concluido com Atraso")
        self.assertEqual(res_atraso["status"], "OK")

        res_inv = validar_registro_condominio(
            dict(self.condominios_base[0], data_conclusao="06/12/2026"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertIn("Data de conclusao invalida", res_inv["pendencias"])

        res_conc_ant = validar_registro_condominio(
            dict(self.condominios_base[0], data_conclusao="2026-11-20"),
            data_referencia=date(2026, 12, 9),
        )
        self.assertIn("Data de conclusao (2026-11-20) anterior a data de entrada", res_conc_ant["pendencias"])

    def test_regressao_datasets_reais(self) -> None:
        cond_res = validar_lote(self.condominios_base, data_referencia=date(2026, 12, 9))
        self.assertEqual(sum(1 for r in cond_res if r["status"] == "OK"), 5)
        self.assertEqual(sum(1 for r in cond_res if r["status"] == "PENDENTE"), 10)

        dist = Counter(r["prioridade"] for r in cond_res)
        self.assertEqual(
            dict(dist),
            {"Critico": 7, "Atencao": 2, "Em Coleta": 1, "Normal": 5},
        )

        lanc_res = validar_lote(self.lancamentos_base)
        self.assertEqual(sum(1 for r in lanc_res if r["status"] == "OK"), 2)
        self.assertEqual(sum(1 for r in lanc_res if r["status"] == "PENDENTE"), 5)


if __name__ == "__main__":
    unittest.main()
