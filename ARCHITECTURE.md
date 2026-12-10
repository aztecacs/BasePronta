# Arquitetura do Sistema

Documentação técnica da arquitetura em 3 camadas, contratos de dados e invariantes garantidos pelos testes automatizados.

---

## 1. Princípios Arquiteturais e Invariantes

1. **Zero dependências externas no núcleo:** `src/sniffer/` e `src/analitica/` usam exclusivamente Python stdlib.
2. **Desacoplamento estrito ao domínio:** `src/sniffer/` e `src/analitica/` não podem referenciar regras, nomes de colunas ou vocabulário de domínios de negócio específicos. Testes estáticos em [tests/test_sniffer_types.py](tests/test_sniffer_types.py) e [tests/test_analitica_bi.py](tests/test_analitica_bi.py) validam essa fronteira automaticamente.
3. **Imutabilidade dos contratos:** os dados entre estágios trafegam em `@dataclass(frozen=True)` (`SniffReport`, `TypedTable`, `DatasetProfile`).
4. **Determinismo e rastreabilidade:** toda decisão automática fica registrada em `SniffReport` (candidatos de dialeto avaliados/podados, motivo do cabeçalho, eliminação de tipos, promoções tardias e anomalias).

---

## 2. Camada 1 — Ingestão Física (`src/sniffer/`)

Orquestrada por [src/sniffer/__init__.py](src/sniffer/__init__.py) (`sniff_csv_bytes`, `sniff_csv_text`, `sniff_csv_file`) e exposta via fachada em [src/leitor.py](src/leitor.py):

1. **Decodificação e ruído ([decoder.py](src/sniffer/decoder.py)):**
   - Tenta `utf-8-sig`, `utf-8`, `cp1252` e `latin-1`.
   - Normaliza `\r\n`, `\r` e `\n` para `\n` preservando `original_newline`.
   - Descarta linhas vazias, comentários (`#`, `//`), blocos `/* ... */` e títulos iniciais sem estrutura tabular (`skip_rows`).
2. **Detecção de dialeto em 2 fases ([dialect.py](src/sniffer/dialect.py)):**
   - Avalia combinações de `delimiter` (`,`, `;`, `\t`, `|`), `quotechar` (`"`, `'`, `None`), `escapechar` (`None`, `\`), `doublequote` e `null_padding` sobre amostra controlada (`sample_size=200`, `max_sample_chars=65536`).
   - Fase 1 calcula `pattern_score` (estabilidade da contagem de colunas, plausibilidade > 1 coluna, ausência de linhas malformadas).
   - Fase 2 calcula `type_score` (coerência de tipos por célula) apenas para candidatos viáveis, usando poda *branch-and-bound* (`use_type_score_pruning=True`). Respeita `SniffConfig` overrides.
3. **Cabeçalho e sanitização ([header.py](src/sniffer/header.py)):**
   - Compara o perfil da 1ª linha contra as seguintes (contraste textual vs. tipos fortes e heurística *all-string*).
   - Sanitiza nomes vazios (`col_0`) e deduplica repetidos (`nome_2`), mantendo `ColumnMapping`.
4. **Inferência por eliminação e refinamento ([types.py](src/sniffer/types.py)):**
   - Cadeia ordenada: `boolean -> integer -> decimal -> date -> datetime -> string`.
   - Preserva strings com zero à esquerda (`"00412"`) como `string`.
   - Suporta formatos numéricos BR/US, moedas (`R$`, `US$`) e tokens nulos configuráveis.
   - Com `strict_types=False`, tolera até `10%` (`error_tolerance_ratio`) de desvios mantendo o tipo predominante e gravando `ParseAnomaly`.
   - Executa refinamento em todas as linhas registrando `TypePromotion` (ex.: `integer -> decimal`, `date -> datetime`) quando valores tardios exigem alargamento.
5. **Padronização RFC-4180 ([standardize.py](src/sniffer/standardize.py)):**
   - Reescreve `raw_rows` em CSV universal (`delimiter=","`, `QUOTE_MINIMAL`, UTF-8 BOM) sem alterar os valores originais.

---

## 3. Camada 2 — Perfilamento Estrutural & BI Agnóstico (`src/analitica/`)

1. **Classificação de papéis ([profiler.py](src/analitica/profiler.py)):**
   - `temporal`: colunas `date` ou `datetime`.
   - `identifier`: sequências inteiras únicas crescentes/decrescentes ou strings curtas de alta unicidade (≥ 90%, ou ≥ 80% com dígitos).
   - `dimension`: booleanos, strings de baixa cardinalidade (`<= 50` distintos e baixa unicidade), strings de média cardinalidade em bases grandes (`total >= 500`, `<= 500` distintos, unicidade `<= 1%`, `avg_len <= 100`) e códigos inteiros de baixa unicidade (`<= 5%`) com largura modal fixa `>= 4` dígitos.
   - `metric`: `decimal` e demais `integer` contínuos.
   - `free_text` / `empty`: demais textos não nulos ou colunas 100% nulas.
2. **Métricas e qualidade ([profiler.py](src/analitica/profiler.py)):**
   - Calcula `min`, `max`, `sum`, `mean`, `median`, `stdev` apenas em `metric`.
   - Detecta outliers por `1.5 * IQR` (ou `3 * stdev` quando `IQR == 0`), mantendo `outlier_count` exato e exportando os `MAX_OUTLIER_SIGNALS_PER_COLUMN = 200` mais extremos + `OUTLIER_SUMMARY`.
   - Detecta linhas duplicadas exatas (`MAX_DUPLICATE_SIGNALS = 200`), colunas vazias (`EMPTY_COLUMN`) e alta nulidade (`>= 30%`).
   - Em `gerar_linhas_exportacao_agnostica`: faz `strip()` em strings e classifica cada linha em **`CRITICO`** (`PARSE_ERROR`, `EXTRA_COLUMNS`, `NULL_PADDING`), **`ALERTA`** (`DUPLICATE_ROW`, `NULL_VALUES`, `OUTLIER` extremos) ou **`OK`**.
3. **Persistência SQLite e CSVs BI ([bi_exporter.py](src/analitica/bi_exporter.py)):**
   - Tabelas SQLite: `sniffer_execucoes`, `sniffer_colunas`, `sniffer_dimensoes`, `sniffer_qualidade`.
   - Exporta `bi_catalogo_execucoes.csv`, `bi_perfil_colunas.csv`, `bi_dimensoes_resumo.csv`, `bi_qualidade_ocorrencias.csv` com coluna `eh_ultima_execucao` (`SIM` / `NAO`). `excluir_execucao_analitica` suporta `compactar=True` (`VACUUM`).

---

## 4. Camada 3 — Domínio Opcional, Privacidade e Orquestração

- **Detecção de perfil ([validador.py](src/validador.py)):**
  - `tentar_detectar_perfil_dominio` bloqueia com `ValueError` qualquer planilha contendo `COLUNAS_RESERVADAS_SAIDA` (guarda anti-reprocessamento).
  - Ativa **`condominios`** quando todas as 18 colunas de `COLUNAS_CONDOMINIOS` existem (`id`, `data_entrada`, `prazo_limite`, `condominio`, `cnpj`, `sindico`, `cpf_sindico`, `administradora`, `etapa_esteira`, `status_crm`, `ata_eleicao_valida`, `convencao_condominio`, `cnpj_cartao_ok`, `comprovante_bancario_ok`, `qtd_unidades`, `valor_taxa_media`, `ultimo_contato`, `observacao_crm`).
  - Ativa **`lancamentos`** quando todas as 6 colunas de `COLUNAS_LANCAMENTOS` existem (`id`, `data`, `descricao`, `categoria`, `valor`, `documento`).
  - Qualquer outra planilha segue para o fluxo agnóstico.
- **Validação e parecer ([validador.py](src/validador.py), [ia_parecer.py](src/ia_parecer.py), [banco.py](src/banco.py)):**
  - Valida CPF/CNPJ com dígito verificador módulo 11, duplicidade no lote, SLA (`data_conclusao` opcional), estagnação de `ultimo_contato` (> `MAX_DIAS_SEM_CONTATO = 5`) e prioridades (`Critico`, `Atencao`, `Em Coleta`, `Normal`).
  - Aplica mascaramento LGPD antes de chamar a API OpenAI (`origem_parecer` = `api` | `local` | `fallback_erro_api` | `sem_pendencias`).
- **Interfaces ([app.py](src/app.py), [src/ui/](src/ui/), [main.py](src/main.py), [config.py](src/config.py)):**
  - `src/app.py` concentra entrada, barra lateral, cache por SHA-256 + configuração e orquestração em modo local ou `MODO_NUVEM`.
  - `src/ui/` separa constantes e traduções visuais (`labels.py`), utilitários de sessão/download (`helpers.py`) e renderização das abas (`tabs.py`).
  - Aplica prévia de `2.000` linhas (`MAX_PREVIEW_ROWS`) e gravação em disco para `> 50.000` linhas (`LARGE_DATASET_THRESHOLD`) no modo local.
