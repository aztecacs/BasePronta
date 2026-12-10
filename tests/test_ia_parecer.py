import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

import ia_parecer
from ia_parecer import (
    PARECER_SEM_PENDENCIAS,
    enriquecer_com_ia,
    gerar_parecer_com_origem,
    gerar_parecer_local,
    mascarar_documento,
    mascarar_nome,
    montar_prompt_pendencia,
    sanitizar_texto_livre,
)


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class TestIAParecer(unittest.TestCase):
    def test_funcoes_de_mascaramento_lgpd(self) -> None:
        self.assertEqual(mascarar_documento(""), "[SEM_DOCUMENTO]")
        self.assertEqual(mascarar_documento("1234"), "****")
        self.assertEqual(mascarar_documento("11234567000149"), "**********0149")

        self.assertEqual(mascarar_nome(""), "[NAO_INFORMADO]")
        self.assertEqual(mascarar_nome("Carlos Eduardo Mendes"), "C. E. M.")

        obs = sanitizar_texto_livre("Sindico CPF 101.234.567-03 e CNPJ 11234567000149")
        self.assertNotIn("101.234.567-03", obs)
        self.assertNotIn("11234567000149", obs)
        self.assertIn("*******6703", obs)
        self.assertIn("**********0149", obs)

    def test_prompt_nao_vaza_dados_sensiveis(self) -> None:
        registro = {
            "id": "COND-002",
            "condominio": "Edificio Parque Barigui",
            "cnpj": "12469134000135",
            "sindico": "Mariana Costa Lima",
            "cpf_sindico": "10246913495",
            "administradora": "Parana Admin Ltda",
            "etapa_esteira": "Validacao Documental",
            "status_crm": "Aguardando Pendencia",
            "prioridade": "Critico",
            "prazo_limite": "2026-12-06",
            "sla_status": "Atrasado",
            "qtd_unidades": "48",
            "observacao_crm": "Contato via CPF 102.469.134-95",
            "pendencias": "Ata de eleicao invalida ou pendente.",
        }
        prompt = montar_prompt_pendencia(registro)
        self.assertNotIn("12469134000135", prompt)
        self.assertNotIn("10246913495", prompt)
        self.assertNotIn("102.469.134-95", prompt)
        self.assertNotIn("Mariana Costa Lima", prompt)
        self.assertIn("M. C. L.", prompt)
        self.assertIn("**********0135", prompt)
        self.assertIn("*******3495", prompt)
        self.assertIn("Prioridade: Critico", prompt)

        reg_lanc = {
            "id": "LANC-10",
            "data": "2026-12-01",
            "descricao": "Pagamento favorecido CPF 102.469.134-95",
            "categoria": "Servicos",
            "valor": "350.00",
            "prioridade": "Atencao",
            "documento": "10246913495",
            "pendencias": "Documento invalido.",
        }
        prompt_lanc = montar_prompt_pendencia(reg_lanc)
        self.assertNotIn("10246913495", prompt_lanc)
        self.assertNotIn("102.469.134-95", prompt_lanc)
        self.assertIn("*******3495", prompt_lanc)

    def test_gerar_parecer_local_contextualizado(self) -> None:
        reg_autogestao = {
            "id": "COND-003",
            "condominio": "Bosque das Flores",
            "cnpj": "13703701000139",
            "administradora": "",
            "prioridade": "Critico",
            "pendencias": "Convencao do condominio ausente ou pendente. | SLA estourado ha 1 dia(s).",
        }
        p_auto = gerar_parecer_local(reg_autogestao)
        self.assertIn("sindico (autogestao)", p_auto)
        self.assertIn("Escalar cobranca urgente", p_auto)
        self.assertNotEqual(p_auto, f"[Modo local sem API] Revisar: {reg_autogestao['pendencias']}")

        reg_crm = {
            "id": "COND-005",
            "condominio": "Torre Alto da XV",
            "cnpj": "16172835000169",
            "administradora": "Elite Condominial",
            "prioridade": "Critico",
            "pendencias": "Cartao CNPJ ausente ou desatualizado. | Inconsistencia de CRM: status 'Cadastro Finalizado' com pendencias ou etapa nao concluida.",
        }
        p_crm = gerar_parecer_local(reg_crm)
        self.assertIn("Reverter status no CRM", p_crm)
        self.assertIn("Elite Condominial", p_crm)

        reg_coleta = {
            "id": "COND-013",
            "condominio": "Residencial Sao Jose",
            "cnpj": "26049371000151",
            "administradora": "Parana Admin Ltda",
            "prioridade": "Em Coleta",
            "pendencias": "Ata de eleicao invalida ou pendente.",
        }
        p_coleta = gerar_parecer_local(reg_coleta)
        self.assertIn("Acompanhar envio inicial", p_coleta)

        reg_lanc = {
            "id": "3",
            "valor": "-200.00",
            "prioridade": "Atencao",
            "pendencias": "Valor deve ser numerico e maior que zero: '-200.00'.",
        }
        p_lanc = gerar_parecer_local(reg_lanc)
        self.assertIn("Corrigir valor/data", p_lanc)

    def test_enriquecer_com_ia_sem_api_key(self) -> None:
        itens = [
            {"id": "1", "condominio": "A", "status": "OK", "prioridade": "Normal", "pendencias": ""},
            {
                "id": "2",
                "condominio": "B",
                "status": "PENDENTE",
                "prioridade": "Atencao",
                "administradora": "",
                "pendencias": "Ata de eleicao invalida ou pendente.",
            },
        ]
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=False):
            saida = enriquecer_com_ia(itens)

        self.assertEqual(saida[0]["parecer_ia"], PARECER_SEM_PENDENCIAS)
        self.assertEqual(saida[0]["origem_parecer"], "sem_pendencias")
        self.assertEqual(saida[1]["origem_parecer"], "local")
        self.assertTrue(saida[1]["parecer_ia"].startswith("[Modo local | Atencao]"))

    def test_gerar_parecer_com_origem_api_mock_sucesso_e_erro(self) -> None:
        pendente = {
            "id": "COND-002",
            "condominio": "Edificio Barigui",
            "cnpj": "12469134000135",
            "cpf_sindico": "10246913495",
            "sindico": "Mariana Lima",
            "administradora": "Parana Admin",
            "prioridade": "Critico",
            "status": "PENDENTE",
            "pendencias": "Ata de eleicao invalida ou pendente.",
        }
        fake_resp = _FakeHTTPResponse(
            {"choices": [{"message": {"content": "Impacto no SLA. Cobrar nova ata."}}]}
        )

        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-teste"}, clear=False):
            with mock.patch.object(ia_parecer.request, "urlopen", return_value=fake_resp):
                parecer, origem = gerar_parecer_com_origem(pendente)
                self.assertEqual(origem, "api")
                self.assertEqual(parecer, "Impacto no SLA. Cobrar nova ata.")

            with mock.patch.object(ia_parecer.request, "urlopen", side_effect=RuntimeError("timeout")):
                parecer_err, origem_err = gerar_parecer_com_origem(pendente)
                self.assertEqual(origem_err, "fallback_erro_api")
                self.assertIn("Fallback local apos erro na API", parecer_err)
                self.assertIn("Solicitar regularizacao documental", parecer_err)


if __name__ == "__main__":
    unittest.main()
