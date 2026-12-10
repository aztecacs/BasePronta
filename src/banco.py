import csv
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path


def _garantir_coluna(cursor: sqlite3.Cursor, tabela: str, coluna: str, definicao: str) -> None:
    cursor.execute(f"PRAGMA table_info({tabela})")
    colunas_existentes = {linha[1] for linha in cursor.fetchall()}
    if coluna not in colunas_existentes:
        cursor.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao}")


def _escrever_csv_bi(caminho: Path, colunas: list[str], linhas: list[tuple]) -> None:
    with caminho.open(mode="w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.writer(arquivo)
        escritor.writerow(colunas)
        escritor.writerows(
            ["" if valor is None else valor for valor in linha]
            for linha in linhas
        )


def classificar_tipo_pendencia(detalhe: str) -> str:
    """Agrupa o texto de uma pendencia individual em categoria padrao para BI."""
    texto = (detalhe or "").strip().lower()
    if "ata de eleicao" in texto:
        return "Documento: Ata de Eleicao"
    if "convencao do condominio" in texto:
        return "Documento: Convencao"
    if "cartao cnpj" in texto:
        return "Documento: Cartao CNPJ"
    if "comprovante bancario" in texto:
        return "Documento: Comprovante Bancario"
    if "sla estourado" in texto:
        return "SLA Estourado"
    if "sem atualizacao de contato" in texto:
        return "Sem Atualizacao de Contato"
    if "inconsistencia de crm" in texto:
        return "Inconsistencia de CRM"
    if "duplicado no lote" in texto:
        return "Duplicidade no Lote"
    if "cpf do sindico" in texto:
        return "Cadastro: CPF do Sindico"
    if "cnpj do condominio" in texto:
        return "Cadastro: CNPJ do Condominio"
    if any(
        chave in texto
        for chave in (
            "nome do sindico",
            "nome do condominio",
            "descricao obrigatoria",
            "categoria obrigatoria",
        )
    ):
        return "Cadastro: Dados Obrigatorios"
    if any(
        chave in texto
        for chave in (
            "quantidade de unidades",
            "valor de taxa media",
            "valor deve ser",
        )
    ):
        return "Cadastro: Valor ou Quantidade"
    if any(chave in texto for chave in ("data", "prazo limite", "ultimo contato")):
        return "Cadastro: Data Invalida"
    if "documento" in texto:
        return "Cadastro: Documento"
    return "Outros"


def _conectar_db(caminho_db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(caminho_db)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def inicializar_banco(caminho_db: Path) -> None:
    """Cria tabelas do SQLite e aplica migracoes de schema mantendo historico."""
    caminho_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS execucoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                executado_em TEXT NOT NULL,
                tipo_processo TEXT NOT NULL DEFAULT 'lancamentos',
                arquivo_origem TEXT NOT NULL,
                total_registros INTEGER NOT NULL,
                total_ok INTEGER NOT NULL,
                total_pendentes INTEGER NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS itens_validados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                execucao_id INTEGER NOT NULL,
                registro_id TEXT,
                data_lancamento TEXT,
                descricao TEXT,
                categoria TEXT,
                valor_bruto TEXT,
                documento TEXT,
                prioridade TEXT,
                status TEXT NOT NULL,
                pendencias TEXT,
                parecer_ia TEXT,
                origem_parecer TEXT,
                FOREIGN KEY (execucao_id) REFERENCES execucoes (id)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS condominios_validados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                execucao_id INTEGER NOT NULL,
                registro_id TEXT,
                data_entrada TEXT,
                prazo_limite TEXT,
                condominio TEXT,
                cnpj TEXT,
                sindico TEXT,
                cpf_sindico TEXT,
                administradora TEXT,
                etapa_esteira TEXT,
                status_crm TEXT,
                ata_eleicao_valida TEXT,
                convencao_condominio TEXT,
                cnpj_cartao_ok TEXT,
                comprovante_bancario_ok TEXT,
                qtd_unidades TEXT,
                valor_taxa_media TEXT,
                ultimo_contato TEXT,
                observacao_crm TEXT,
                sla_status TEXT,
                prioridade TEXT,
                status TEXT NOT NULL,
                pendencias TEXT,
                parecer_ia TEXT,
                origem_parecer TEXT,
                FOREIGN KEY (execucao_id) REFERENCES execucoes (id)
            )
        """)

        _garantir_coluna(cursor, "execucoes", "tipo_processo", "TEXT NOT NULL DEFAULT 'lancamentos'")
        _garantir_coluna(cursor, "itens_validados", "parecer_ia", "TEXT")
        _garantir_coluna(cursor, "itens_validados", "prioridade", "TEXT")
        _garantir_coluna(cursor, "itens_validados", "origem_parecer", "TEXT")
        _garantir_coluna(cursor, "condominios_validados", "prioridade", "TEXT")
        _garantir_coluna(cursor, "condominios_validados", "origem_parecer", "TEXT")

        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_itens_validados_execucao ON itens_validados (execucao_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_condominios_validados_execucao ON condominios_validados (execucao_id)"
        )

        conn.commit()


def exportar_csvs_bi(
    caminho_db: Path,
    pasta_saida: Path | None = None,
) -> tuple[Path, Path, Path, Path]:
    """Exporta os 4 CSVs consolidados para o Power BI (incluindo bi_pendencias.csv)."""
    destino = pasta_saida if pasta_saida is not None else caminho_db.parent / "saida"
    destino.mkdir(parents=True, exist_ok=True)

    caminho_execucoes = destino / "bi_execucoes.csv"
    caminho_itens = destino / "bi_itens.csv"
    caminho_condominios = destino / "bi_condominios.csv"
    caminho_pendencias = destino / "bi_pendencias.csv"

    colunas_execucoes = [
        "id",
        "executado_em",
        "tipo_processo",
        "arquivo_origem",
        "total_registros",
        "total_ok",
        "total_pendentes",
        "eh_ultima_execucao",
    ]
    colunas_itens = [
        "id",
        "execucao_id",
        "executado_em",
        "tipo_processo",
        "arquivo_origem",
        "eh_ultima_execucao",
        "registro_id",
        "data_lancamento",
        "descricao",
        "categoria",
        "valor_bruto",
        "documento",
        "prioridade",
        "status",
        "pendencias",
        "parecer_ia",
        "origem_parecer",
    ]
    colunas_condominios = [
        "id",
        "execucao_id",
        "executado_em",
        "arquivo_origem",
        "eh_ultima_execucao",
        "registro_id",
        "data_entrada",
        "prazo_limite",
        "condominio",
        "cnpj",
        "sindico",
        "cpf_sindico",
        "administradora",
        "etapa_esteira",
        "status_crm",
        "ata_eleicao_valida",
        "convencao_condominio",
        "cnpj_cartao_ok",
        "comprovante_bancario_ok",
        "qtd_unidades",
        "valor_taxa_media",
        "ultimo_contato",
        "observacao_crm",
        "sla_status",
        "prioridade",
        "status",
        "pendencias",
        "parecer_ia",
        "origem_parecer",
    ]
    colunas_pendencias = [
        "execucao_id",
        "executado_em",
        "tipo_processo",
        "arquivo_origem",
        "eh_ultima_execucao",
        "registro_id",
        "entidade",
        "prioridade",
        "sla_status",
        "tipo_pendencia",
        "detalhe_pendencia",
    ]

    expr_ultima_execucao = (
        "CASE WHEN e.id = ("
        "SELECT MAX(e2.id) FROM execucoes e2 WHERE e2.tipo_processo = e.tipo_processo"
        ") THEN 'SIM' ELSE 'NAO' END AS eh_ultima_execucao"
    )

    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()

        cursor.execute(
            f"""
            SELECT
                e.id,
                e.executado_em,
                e.tipo_processo,
                e.arquivo_origem,
                e.total_registros,
                e.total_ok,
                e.total_pendentes,
                {expr_ultima_execucao}
            FROM execucoes e
            ORDER BY e.id
            """
        )
        linhas_execucoes = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT
                i.id,
                i.execucao_id,
                e.executado_em,
                e.tipo_processo,
                e.arquivo_origem,
                {expr_ultima_execucao},
                i.registro_id,
                i.data_lancamento,
                i.descricao,
                i.categoria,
                i.valor_bruto,
                i.documento,
                COALESCE(i.prioridade, '') AS prioridade,
                i.status,
                COALESCE(i.pendencias, '') AS pendencias,
                COALESCE(i.parecer_ia, '') AS parecer_ia,
                COALESCE(i.origem_parecer, '') AS origem_parecer
            FROM itens_validados i
            INNER JOIN execucoes e ON e.id = i.execucao_id
            ORDER BY i.execucao_id, i.id
            """
        )
        linhas_itens = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT
                c.id,
                c.execucao_id,
                e.executado_em,
                e.arquivo_origem,
                {expr_ultima_execucao},
                c.registro_id,
                c.data_entrada,
                c.prazo_limite,
                c.condominio,
                c.cnpj,
                c.sindico,
                c.cpf_sindico,
                c.administradora,
                c.etapa_esteira,
                c.status_crm,
                c.ata_eleicao_valida,
                c.convencao_condominio,
                c.cnpj_cartao_ok,
                c.comprovante_bancario_ok,
                c.qtd_unidades,
                c.valor_taxa_media,
                c.ultimo_contato,
                c.observacao_crm,
                c.sla_status,
                COALESCE(c.prioridade, '') AS prioridade,
                c.status,
                COALESCE(c.pendencias, '') AS pendencias,
                COALESCE(c.parecer_ia, '') AS parecer_ia,
                COALESCE(c.origem_parecer, '') AS origem_parecer
            FROM condominios_validados c
            INNER JOIN execucoes e ON e.id = c.execucao_id
            ORDER BY c.execucao_id, c.id
            """
        )
        linhas_condominios = cursor.fetchall()

        linhas_pendencias: list[tuple] = []

        cursor.execute(
            f"""
            SELECT
                i.execucao_id,
                e.executado_em,
                e.tipo_processo,
                e.arquivo_origem,
                {expr_ultima_execucao},
                COALESCE(i.registro_id, '') AS registro_id,
                COALESCE(i.descricao, '') AS entidade,
                COALESCE(i.prioridade, '') AS prioridade,
                '' AS sla_status,
                i.pendencias
            FROM itens_validados i
            INNER JOIN execucoes e ON e.id = i.execucao_id
            WHERE e.tipo_processo = 'lancamentos'
              AND TRIM(COALESCE(i.pendencias, '')) != ''
            """
        )
        for row in cursor.fetchall():
            *cabecalho_item, pendencias_str = row
            for detalhe in pendencias_str.split(" | "):
                detalhe_limpo = detalhe.strip()
                if detalhe_limpo:
                    linhas_pendencias.append(
                        (
                            *cabecalho_item,
                            classificar_tipo_pendencia(detalhe_limpo),
                            detalhe_limpo,
                        )
                    )

        cursor.execute(
            f"""
            SELECT
                c.execucao_id,
                e.executado_em,
                e.tipo_processo,
                e.arquivo_origem,
                {expr_ultima_execucao},
                COALESCE(c.registro_id, '') AS registro_id,
                COALESCE(c.condominio, '') AS entidade,
                COALESCE(c.prioridade, '') AS prioridade,
                COALESCE(c.sla_status, '') AS sla_status,
                c.pendencias
            FROM condominios_validados c
            INNER JOIN execucoes e ON e.id = c.execucao_id
            WHERE TRIM(COALESCE(c.pendencias, '')) != ''
            """
        )
        for row in cursor.fetchall():
            *cabecalho_item, pendencias_str = row
            for detalhe in pendencias_str.split(" | "):
                detalhe_limpo = detalhe.strip()
                if detalhe_limpo:
                    linhas_pendencias.append(
                        (
                            *cabecalho_item,
                            classificar_tipo_pendencia(detalhe_limpo),
                            detalhe_limpo,
                        )
                    )

        linhas_pendencias.sort(key=lambda r: (r[0], r[5], r[9]))

    _escrever_csv_bi(caminho_execucoes, colunas_execucoes, linhas_execucoes)
    _escrever_csv_bi(caminho_itens, colunas_itens, linhas_itens)
    _escrever_csv_bi(caminho_condominios, colunas_condominios, linhas_condominios)
    _escrever_csv_bi(caminho_pendencias, colunas_pendencias, linhas_pendencias)

    return caminho_execucoes, caminho_itens, caminho_condominios, caminho_pendencias


def salvar_execucao(
    caminho_db: Path,
    arquivo_origem: str,
    resultados: list[dict],
    exportar_bi: bool = True,
    pasta_saida_bi: Path | None = None,
    tipo_processo: str | None = None,
) -> int:
    """Persiste uma execucao validada no SQLite e atualiza os CSVs de BI."""
    perfil = tipo_processo or (
        "condominios" if resultados and "condominio" in resultados[0] else "lancamentos"
    )
    total = len(resultados)
    pendentes = sum(1 for item in resultados if item.get("status") == "PENDENTE")
    ok = total - pendentes
    executado_em = datetime.now().isoformat(timespec="seconds")

    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT INTO execucoes (
                executado_em, tipo_processo, arquivo_origem, total_registros, total_ok, total_pendentes
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (executado_em, perfil, arquivo_origem, total, ok, pendentes),
        )
        execucao_id = cursor.lastrowid

        linhas_itens = []
        linhas_condominios = []
        for item in resultados:
            if perfil == "condominios":
                data_item = item.get("data_entrada", "")
                descricao_item = item.get("condominio", "")
                categoria_item = item.get("etapa_esteira", "")
                valor_item = item.get("valor_taxa_media", "")
                documento_item = item.get("cnpj", "")
                linhas_condominios.append(
                    (
                        execucao_id,
                        item.get("id", ""),
                        item.get("data_entrada", ""),
                        item.get("prazo_limite", ""),
                        item.get("condominio", ""),
                        item.get("cnpj", ""),
                        item.get("sindico", ""),
                        item.get("cpf_sindico", ""),
                        item.get("administradora", ""),
                        item.get("etapa_esteira", ""),
                        item.get("status_crm", ""),
                        item.get("ata_eleicao_valida", ""),
                        item.get("convencao_condominio", ""),
                        item.get("cnpj_cartao_ok", ""),
                        item.get("comprovante_bancario_ok", ""),
                        item.get("qtd_unidades", ""),
                        item.get("valor_taxa_media", ""),
                        item.get("ultimo_contato", ""),
                        item.get("observacao_crm", ""),
                        item.get("sla_status", ""),
                        item.get("prioridade", ""),
                        item.get("status", ""),
                        item.get("pendencias", ""),
                        item.get("parecer_ia", ""),
                        item.get("origem_parecer", ""),
                    )
                )
            else:
                data_item = item.get("data", "")
                descricao_item = item.get("descricao", "")
                categoria_item = item.get("categoria", "")
                valor_item = item.get("valor", "")
                documento_item = item.get("documento", "")

            linhas_itens.append(
                (
                    execucao_id,
                    item.get("id", ""),
                    data_item,
                    descricao_item,
                    categoria_item,
                    valor_item,
                    documento_item,
                    item.get("prioridade", ""),
                    item.get("status", ""),
                    item.get("pendencias", ""),
                    item.get("parecer_ia", ""),
                    item.get("origem_parecer", ""),
                )
            )

        if linhas_itens:
            cursor.executemany(
                """
                INSERT INTO itens_validados (
                    execucao_id, registro_id, data_lancamento, descricao,
                    categoria, valor_bruto, documento, prioridade,
                    status, pendencias, parecer_ia, origem_parecer
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                linhas_itens,
            )

        if linhas_condominios:
            cursor.executemany(
                """
                INSERT INTO condominios_validados (
                    execucao_id, registro_id, data_entrada, prazo_limite, condominio,
                    cnpj, sindico, cpf_sindico, administradora, etapa_esteira, status_crm,
                    ata_eleicao_valida, convencao_condominio, cnpj_cartao_ok,
                    comprovante_bancario_ok, qtd_unidades, valor_taxa_media,
                    ultimo_contato, observacao_crm, sla_status, prioridade,
                    status, pendencias, parecer_ia, origem_parecer
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                linhas_condominios,
            )

        conn.commit()

    if exportar_bi:
        exportar_csvs_bi(caminho_db, pasta_saida_bi)

    return execucao_id


def excluir_execucao(
    caminho_db: Path,
    execucao_id: int,
    exportar_bi: bool = True,
    pasta_saida_bi: Path | None = None,
) -> bool:
    """Remove uma execucao e seus registros associados do SQLite e reexporta o BI."""
    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM condominios_validados WHERE execucao_id = ?",
            (execucao_id,),
        )
        cursor.execute(
            "DELETE FROM itens_validados WHERE execucao_id = ?",
            (execucao_id,),
        )
        cursor.execute(
            "DELETE FROM execucoes WHERE id = ?",
            (execucao_id,),
        )
        excluido = cursor.rowcount > 0
        conn.commit()

    if excluido and exportar_bi:
        exportar_csvs_bi(caminho_db, pasta_saida_bi)

    return bool(excluido)
