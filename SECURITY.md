# Diretrizes de Segurança e Privacidade

Este documento descreve como os dados são tratados no **uso em nuvem (interface web)** e no **uso local**, de acordo com o comportamento real do código.

---

## 1. Qual modo escolher (Nuvem vs. Local)

| Cenário / Tipo de dado | Modo recomendado | Motivo técnico |
|---|---|---|
| Testes rápidos (`examples/`) ou bases públicas | **Nuvem** ou **Local** | Sem exposição de dados pessoais ou internos. |
| Planilhas com dados pessoais (LGPD) ou sigilo corporativo | **Local** (`iniciar.bat`, `iniciar.sh` ou CLI) | Os dados não saem da máquina do usuário. |
| Arquivos acima de **50 MB** (até 500 MB) ou acima de **50.000 linhas** | **Local** | Evita limite de RAM da nuvem gratuita (~1 GB) e libera gravação direta em `data/saida/`. |
| Histórico acumulado em SQLite para Power BI | **Local** | Mantém `data/validador.db` e `data/saida/bi_*.csv` persistidos entre execuções. |

---

## 2. Como o Modo Nuvem funciona (`src/app.py` e `MODO_NUVEM`)

Na interface web (`src/app.py`), o modo sem gravação em disco é ativado automaticamente quando `STREAMLIT_SHARING_MODE` está definido ou `/mount/src` existe, ou manualmente com `MODO_NUVEM=1` (e pode ser forçado para desligado com `MODO_NUVEM=0`):

1. **Zero gravação em disco compartilhado:** `src/app.py` não inicializa nem grava em `data/validador.db` ou `data/saida/` e oculta os botões de exportação para pasta local.
2. **Isolamento por sessão em memória:** o upload e os resultados permanecem apenas no `st.session_state` da sessão do navegador até expirarem ou a aba ser fechada.
3. **Descarte imediato:** o botão **"Limpar dados da sessão"** remove resultados, tabela tipada e caches de download da sessão imediatamente.
4. **Aviso na entrada:** sempre que `MODO_NUVEM` está ativo, a tela inicial informa que a sessão é temporária e recomenda uso local para dados sensíveis.

> **Importante:** `MODO_NUVEM` aplica-se apenas à interface web (`src/app.py`). A linha de comando (`src/main.py`) executa localmente e sempre grava em `data/validador.db` e `data/saida/`.

---

## 3. Proteção LGPD na camada opcional de IA (`src/ia_parecer.py`)

O núcleo de leitura e perfilamento (`src/sniffer/` e `src/analitica/`) não faz chamadas de rede nem envia dados externos.

Chamadas à API OpenAI ocorrem **somente** quando um layout de domínio conhecido (*Esteira de Condomínios* ou *Lançamentos Financeiros*) possui registros `PENDENTE` **e** `OPENAI_API_KEY` está preenchida no ambiente:

- **O que é mascarado antes do envio (`montar_prompt_pendencia`):**
  - `cnpj`, `cpf_sindico` e `documento`: ocultados por `mascarar_documento` (preserva apenas os 4 últimos dígitos).
  - `sindico`: convertido em iniciais maiúsculas por `mascarar_nome` (ex.: `"M. C. L."`).
  - `observacao_crm` e `descricao`: passam por `sanitizar_texto_livre`, que mascara padrões numéricos de CPF e CNPJ (11 a 14 dígitos ou formatados).
- **O que vai sem mascaramento:**
  - Nomes de `condominio`, `administradora`, `categoria`, `etapa_esteira`, `status_crm`, `valor` e `prazo_limite`.
  - `sanitizar_texto_livre` mascara apenas padrões de CPF/CNPJ — **não** remove e-mails, telefones ou outros nomes eventualmente digitados dentro de texto livre.

Sempre que houver risco de outros dados pessoais em texto livre ou necessidade de confidencialidade total, mantenha `OPENAI_API_KEY` vazia (o sistema usa automaticamente `gerar_parecer_local` sem acesso externo).

---

## 4. Higiene do repositório

- O [.gitignore](.gitignore) bloqueia `.env`, `.env.*` (mantendo `.env.example`), `.streamlit/secrets.toml`, `*.db`, `*.sqlite*`, `data/entrada/*` e `data/saida/*` (preservando `.gitkeep`).
- Utilize apenas os arquivos fictícios de [examples/](examples/) em demonstrações, forks ou *Issues*.

---

## 5. Como reportar falhas de segurança

Abra uma **Issue** ou **Security Advisory** neste repositório descrevendo os passos de reprodução, sem anexar planilhas reais, chaves de API ou dados pessoais.
