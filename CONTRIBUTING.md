# Guia de Contribuição

Obrigado pelo interesse em contribuir com o projeto! Antes de abrir um Pull Request, observe as regras abaixo para preservar a estabilidade da arquitetura.

---

## Regras essenciais do repositório

1. **Núcleo 100% stdlib:** não adicione bibliotecas externas em `src/sniffer/` nem em `src/analitica/`.
2. **Zero acoplamento ao domínio no núcleo:** não use nomes de colunas, entidades ou regras de negócio específicas dentro de `src/sniffer/` ou `src/analitica/`. Os testes estáticos da suíte verificam isso automaticamente.
3. **Compatibilidade dos CSVs de BI:** preserve as colunas existentes de `bi_catalogo_execucoes.csv`, `bi_perfil_colunas.csv`, `bi_dimensoes_resumo.csv`, `bi_qualidade_ocorrencias.csv` e dos CSVs de domínio para não quebrar painéis já configurados no Power BI.
4. **Testes auto-contidos:** novos testes devem usar fixtures em memória e diretórios temporários (`tempfile.TemporaryDirectory`), sem depender de arquivos locais em `data/`.
5. **Segurança e dados:** nunca envie arquivos `.env`, bancos `*.db`, planilhas reais ou dados pessoais em commits, PRs ou Issues.

---

## Fluxo local de validação

Antes de enviar suas alterações:

1. Verifique a compilação de todos os arquivos Python:
   ```powershell
   python -m compileall src tests
   ```
2. Execute toda a suíte de testes automatizados:
   ```powershell
   python -m unittest discover -s tests -v
   ```
3. Se alterar [src/app.py](src/app.py) ou [src/ui/](src/ui/), valide a renderização nos modos local e nuvem (`MODO_NUVEM=1`) usando `streamlit.testing.v1.AppTest`.
