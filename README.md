# Preparador e Validador de Planilhas para Power BI

Ferramenta em Python para ler arquivos CSV (inclusive com encoding legado, separadores variados ou linhas corrompidas), diagnosticar problemas estruturais e gerar bases limpas e tabelas prontas para o **Power BI**.

O núcleo de ingestão e análise estatística (`src/sniffer/` e `src/analitica/`) usa **100% Python stdlib** (sem `pandas`, `duckdb` ou `chardet`). As únicas dependências externas são `streamlit` (interface web) e `python-dotenv` (leitura opcional de `.env`).

---

## Como usar

Escolha o modo que melhor atende ao seu caso:

| Modo | Para quem é | Como iniciar | Onde os dados ficam |
|---|---|---|---|
| **Nuvem** *(Streamlit Cloud)* | Testes rápidos sem instalar nada | [baseprontabi.streamlit.app](https://baseprontabi.streamlit.app/) | Apenas na memória temporária da sessão (`MODO_NUVEM`) |
| **Local com 2 cliques** | Uso no computador sem mexer no terminal | Windows: `iniciar.bat` \| Mac/Linux: `./iniciar.sh` | 100% locais (`data/validador.db` e `data/saida/`) |
| **Manual / CLI** | Desenvolvedores e automações | `pip install -r requirements.txt` + `streamlit run src/app.py` ou `python src/main.py <csv>` | 100% locais (`data/validador.db` e `data/saida/`) |

### Opção 1 — Local com 2 cliques (Recomendado para dados reais)
1. Tenha o **Python 3.11+** instalado (no Windows, marque **"Add Python to PATH"** na instalação).
2. Baixe ou clone este repositório.
3. No Windows, dê dois cliques em [iniciar.bat](iniciar.bat). No macOS/Linux:
   ```bash
   chmod +x iniciar.sh
   ./iniciar.sh
   ```
   Na primeira execução, o script cria `.venv`, instala `requirements.txt` e abre `http://localhost:8501`.

### Opção 2 — Instalação manual e CLI
```powershell
git clone https://github.com/aztecacs/BasePronta.git
cd BasePronta
python -m pip install -r requirements.txt
streamlit run src/app.py
```

Para testar pela linha de comando usando os exemplos fictícios do repositório:
```powershell
python src/main.py examples/vendas_loja_exemplo.csv
python src/main.py examples/operacoes_sujo_exemplo.csv --standardize
```

Arquivos disponíveis em [examples/](examples/) para primeira execução:
- [vendas_loja_exemplo.csv](examples/vendas_loja_exemplo.csv): CSV limpo (12 linhas) com 1 outlier e 1 campo vazio.
- [operacoes_sujo_exemplo.csv](examples/operacoes_sujo_exemplo.csv): CSV com comentários no topo, coluna duplicada, zeros à esquerda, moedas BR/US mistas, quebra de linha controlada, data inválida, linha repetida, linha truncada e coluna excedente.

### Variáveis de ambiente opcionais (`.env`)
A ferramenta funciona integralmente sem chave de API. Para ativar pareceres via OpenAI em fluxos de domínio ou customizar o modelo/modo servidor:

```powershell
# Windows:
copy .env.example .env
```
```bash
# macOS / Linux:
cp .env.example .env
```

Variáveis suportadas:
- `OPENAI_API_KEY`: opcional; se vazia, usa geração local sem chamadas externas.
- `OPENAI_MODEL`: modelo usado quando há chave (padrão `gpt-4o-mini`).
- `MODO_NUVEM`: `1` força modo sem persistência em disco na interface web (`src/app.py`); `0` força modo local.

---

## Saídas e Guia Rápido para Power BI

### 1. Downloads na interface web (execução atual)
- **`tratado_<arquivo>.csv`** *(Aba 1 — arquivo principal para Power BI)*: dados tipados, espaços extras removidos das pontas de strings e 3 colunas de auditoria por linha (`qtd_nulos_linha`, `status_qualidade` = `OK` | `ALERTA` | `CRITICO`, `sinais_qualidade`).
- **`perfil_colunas_<arquivo>.csv`**, **`dimensoes_<arquivo>.csv`**, **`qualidade_<arquivo>.csv`** *(Aba 2)*: resumo estatístico das colunas, distribuição Top-15 + `(Outros)` e lista de erros/alertas com número de linha.
- **`padronizado_<arquivo>.csv`** e **`sniff_report_<arquivo>.csv.json`** *(Aba 3 — opcionais)*: cópia fiel reescrita no padrão RFC-4180 (sem alterar textos originais nem adicionar colunas) e log técnico da detecção.

### 2. Arquivos gravados em `data/saida/` (Modo Local e CLI)
- **`resultado_<nome>.csv`**: saída por linha gerada quando executado pela CLI (`src/main.py`).
- **Tabelas acumuladas de BI (histórico de execuções):** `bi_catalogo_execucoes.csv`, `bi_perfil_colunas.csv`, `bi_dimensoes_resumo.csv` e `bi_qualidade_ocorrencias.csv` (todas incluem `eh_ultima_execucao` = `SIM` | `NAO` para filtrar sempre a carga mais recente no Power BI sem quebrar painéis quando o CSV de origem muda).
- **Tabelas de domínio (opcionais):** quando o CSV corresponde aos layouts cadastrados (*Condomínios* ou *Lançamentos Financeiros*), também são atualizados `bi_execucoes.csv`, `bi_itens.csv`, `bi_condominios.csv` e `bi_pendencias.csv`.

**Ligação rápida no Power BI:**
1. Importe `tratado_<arquivo>.csv` como tabela fato principal e use `status_qualidade` para filtrar registros `CRITICO` ou `ALERTA`.
2. Para monitoramento contínuo local, conecte aos 4 `bi_*.csv` em `data/saida/` filtrando `eh_ultima_execucao = "SIM"`.

---

## Privacidade e Segurança

- **Dados pessoais (LGPD), sigilo corporativo ou arquivos > 50 MB:** execute **localmente** (`iniciar.bat`, `./iniciar.sh` ou CLI) — nada sai do seu computador.
- **Uso em Nuvem:** a interface web opera em sessão temporária em memória (zero gravação em `data/validador.db` ou `data/saida/`) e oferece o botão **"Limpar dados da sessão"**.

Veja detalhes de mascaramento LGPD e limites em [SECURITY.md](SECURITY.md).

---

## Limites conhecidos e Solução de Problemas

- **Formato suportado:** apenas `.csv` (não lê `.xlsx` ou `.parquet` diretamente).
- **Tamanho e memória:** interface local aceita upload de até `500 MB` ([config.toml](.streamlit/config.toml)); na nuvem gratuita (~1 GB RAM), recomenda-se até ~50 MB.
- **Responsividade em bases grandes:** a prévia na tela exibe até `2.000` linhas; acima de `50.000` linhas, o modo local prioriza gravação direta em `data/saida/`. No log detalhado de qualidade, cada coluna exporta os **200 outliers mais extremos** + `OUTLIER_SUMMARY` (preservando a contagem total real em `outlier_count`).
- **Bloqueio anti-reprocessamento:** por segurança, arquivos já tratados ou exportados para BI (que contêm colunas reservadas como `status_qualidade`, `eh_ultima_execucao`, `execucao_id`, etc.) são recusados caso reenviados como entrada.

| Sintoma | Causa provável | Como resolver |
|---|---|---|
| `Python nao encontrado` no `iniciar.bat` | Python ausente ou sem PATH | Instale Python 3.11+ marcando **"Add Python to PATH"**. |
| Acentos aparecem como `Ã§` / `Ã£` | Encoding legado detectado errado | Abra **"Ajustes da leitura"** na barra lateral e altere **Acentos e caracteres** para **Padrão Excel / Windows (CP1252)**. |
| Colunas todas juntas numa só | Separador diferente do inferido | Em **"Ajustes da leitura"**, selecione explicitamente `;`, `,`, `Tab` ou `\|`. |
| Erro `Layout de CSV nao suportado` ao subir CSV | Tentativa de reprocessar um arquivo de saída (`tratado_*` ou `bi_*`) | Envie sempre a planilha original de entrada, não o arquivo já processado. |
| Navegador lento em CSV de +50k linhas | Download via memória do browser | Use o botão **Salvar planilha limpa em data/saida/** no modo local. |

---

## Arquitetura e Testes

```text
[CLI (src/main.py) / Interface Web (src/app.py + src/ui/)]
                        │
                        ▼ (Fachada: src/leitor.py)
┌────────────────────────────────────────────────────────┐
│ 1. Ingestão Física — src/sniffer/                      │
│    decoder → dialect → header → types → standardize    │
└────────────────────────────────────────────────────────┘
                        │
         ┌──────────────┴──────────────┐
         ▼                             ▼
┌────────────────────────────┐ ┌─────────────────────────┐
│ 2. Analítica & BI          │ │ 3. Domínio & IA         │
│    src/analitica/          │ │    (Opcional)           │
│    profiler + bi_exporter  │ │    validador / ia / db  │
└────────────────────────────┘ └─────────────────────────┘
```

Detalhes técnicos dos modelos, heurísticas, schemas de domínio e invariantes estão em [ARCHITECTURE.md](ARCHITECTURE.md). Regras para contribuir estão em [CONTRIBUTING.md](CONTRIBUTING.md).

Execute toda a suíte de testes automatizados (49 testes):
```powershell
python -m unittest discover -s tests -v
```

---

## Licença

Distribuído sob a licença **MIT**. Consulte [LICENSE](LICENSE).
