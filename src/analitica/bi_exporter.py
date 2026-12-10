from contextlib import closing
import csv
from datetime import datetime
from pathlib import Path
import sqlite3

from .models import DatasetProfile


def _conectar_db(caminho_db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(caminho_db)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _escrever_csv_bi(caminho: Path, colunas: list[str], linhas: list[tuple]) -> None:
    with caminho.open(mode="w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.writer(arquivo)
        escritor.writerow(colunas)
        escritor.writerows(
            ["" if valor is None else valor for valor in linha]
            for linha in linhas
        )


def inicializar_banco_analitico(caminho_db: Path) -> None:
    """Cria as tabelas agnosticas de perfilamento e qualidade no SQLite."""
    caminho_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sniffer_execucoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                executado_em TEXT NOT NULL,
                arquivo_origem TEXT NOT NULL,
                modo_analise TEXT NOT NULL,
                encoding TEXT NOT NULL,
                delimiter TEXT NOT NULL,
                quotechar TEXT,
                has_header INTEGER NOT NULL,
                dialect_confidence REAL NOT NULL,
                total_linhas INTEGER NOT NULL,
                total_colunas INTEGER NOT NULL,
                taxa_completude REAL NOT NULL,
                total_anomalias INTEGER NOT NULL,
                linhas_duplicadas INTEGER NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sniffer_colunas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                execucao_id INTEGER NOT NULL,
                col_index INTEGER NOT NULL,
                coluna_original TEXT,
                coluna_normalizada TEXT NOT NULL,
                tipo_fisico TEXT NOT NULL,
                formato_detectado TEXT,
                papel_analitico TEXT NOT NULL,
                total_linhas INTEGER NOT NULL,
                qtd_nulos INTEGER NOT NULL,
                taxa_nulos REAL NOT NULL,
                qtd_distintos INTEGER NOT NULL,
                taxa_unicidade REAL NOT NULL,
                valor_min TEXT,
                valor_max TEXT,
                soma REAL,
                media REAL,
                mediana REAL,
                desvio_padrao REAL,
                qtd_outliers INTEGER NOT NULL,
                qtd_anomalias_parse INTEGER NOT NULL,
                candidatos_eliminados TEXT,
                FOREIGN KEY (execucao_id) REFERENCES sniffer_execucoes (id)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sniffer_dimensoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                execucao_id INTEGER NOT NULL,
                coluna TEXT NOT NULL,
                valor_categoria TEXT NOT NULL,
                contagem INTEGER NOT NULL,
                percentual REAL NOT NULL,
                rank_categoria INTEGER NOT NULL,
                FOREIGN KEY (execucao_id) REFERENCES sniffer_execucoes (id)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sniffer_qualidade (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                execucao_id INTEGER NOT NULL,
                linha INTEGER,
                coluna TEXT NOT NULL,
                categoria_qualidade TEXT NOT NULL,
                severidade TEXT NOT NULL,
                valor_bruto TEXT,
                detalhe TEXT NOT NULL,
                FOREIGN KEY (execucao_id) REFERENCES sniffer_execucoes (id)
            )
        """)

        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_sniffer_colunas_execucao ON sniffer_colunas (execucao_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_sniffer_dimensoes_execucao ON sniffer_dimensoes (execucao_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_sniffer_qualidade_execucao ON sniffer_qualidade (execucao_id)"
        )

        conn.commit()


def exportar_csvs_bi_analitico(
    caminho_db: Path,
    pasta_saida: Path | None = None,
) -> tuple[Path, Path, Path, Path]:
    """Exporta os 4 CSVs estaveis e agnosticos prontos para o Power BI."""
    destino = pasta_saida if pasta_saida is not None else caminho_db.parent / "saida"
    destino.mkdir(parents=True, exist_ok=True)

    caminho_catalogo = destino / "bi_catalogo_execucoes.csv"
    caminho_colunas = destino / "bi_perfil_colunas.csv"
    caminho_dimensoes = destino / "bi_dimensoes_resumo.csv"
    caminho_qualidade = destino / "bi_qualidade_ocorrencias.csv"

    cols_catalogo = [
        "execucao_id",
        "executado_em",
        "arquivo_origem",
        "modo_analise",
        "encoding",
        "delimiter",
        "quotechar",
        "has_header",
        "dialect_confidence",
        "total_linhas",
        "total_colunas",
        "taxa_completude",
        "total_anomalias",
        "linhas_duplicadas",
        "eh_ultima_execucao",
    ]
    cols_colunas = [
        "execucao_id",
        "executado_em",
        "arquivo_origem",
        "eh_ultima_execucao",
        "col_index",
        "coluna_original",
        "coluna_normalizada",
        "tipo_fisico",
        "formato_detectado",
        "papel_analitico",
        "total_linhas",
        "qtd_nulos",
        "taxa_nulos",
        "qtd_distintos",
        "taxa_unicidade",
        "valor_min",
        "valor_max",
        "soma",
        "media",
        "mediana",
        "desvio_padrao",
        "qtd_outliers",
        "qtd_anomalias_parse",
        "candidatos_eliminados",
    ]
    cols_dimensoes = [
        "execucao_id",
        "executado_em",
        "arquivo_origem",
        "eh_ultima_execucao",
        "coluna",
        "valor_categoria",
        "contagem",
        "percentual",
        "rank_categoria",
    ]
    cols_qualidade = [
        "execucao_id",
        "executado_em",
        "arquivo_origem",
        "eh_ultima_execucao",
        "linha",
        "coluna",
        "categoria_qualidade",
        "severidade",
        "valor_bruto",
        "detalhe",
    ]

    expr_ultima = (
        "CASE WHEN e.id = (SELECT MAX(e2.id) FROM sniffer_execucoes e2) "
        "THEN 'SIM' ELSE 'NAO' END AS eh_ultima_execucao"
    )

    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()

        cursor.execute(
            f"""
            SELECT
                e.id,
                e.executado_em,
                e.arquivo_origem,
                e.modo_analise,
                e.encoding,
                e.delimiter,
                COALESCE(e.quotechar, 'NONE'),
                CASE WHEN e.has_header = 1 THEN 'SIM' ELSE 'NAO' END,
                e.dialect_confidence,
                e.total_linhas,
                e.total_colunas,
                e.taxa_completude,
                e.total_anomalias,
                e.linhas_duplicadas,
                {expr_ultima}
            FROM sniffer_execucoes e
            ORDER BY e.id
            """
        )
        linhas_catalogo = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT
                c.execucao_id,
                e.executado_em,
                e.arquivo_origem,
                {expr_ultima},
                c.col_index,
                COALESCE(c.coluna_original, ''),
                c.coluna_normalizada,
                c.tipo_fisico,
                COALESCE(c.formato_detectado, ''),
                c.papel_analitico,
                c.total_linhas,
                c.qtd_nulos,
                c.taxa_nulos,
                c.qtd_distintos,
                c.taxa_unicidade,
                c.valor_min,
                c.valor_max,
                c.soma,
                c.media,
                c.mediana,
                c.desvio_padrao,
                c.qtd_outliers,
                c.qtd_anomalias_parse,
                COALESCE(c.candidatos_eliminados, '')
            FROM sniffer_colunas c
            INNER JOIN sniffer_execucoes e ON e.id = c.execucao_id
            ORDER BY c.execucao_id, c.col_index
            """
        )
        linhas_colunas = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT
                d.execucao_id,
                e.executado_em,
                e.arquivo_origem,
                {expr_ultima},
                d.coluna,
                d.valor_categoria,
                d.contagem,
                d.percentual,
                d.rank_categoria
            FROM sniffer_dimensoes d
            INNER JOIN sniffer_execucoes e ON e.id = d.execucao_id
            ORDER BY d.execucao_id, d.coluna, d.rank_categoria
            """
        )
        linhas_dimensoes = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT
                q.execucao_id,
                e.executado_em,
                e.arquivo_origem,
                {expr_ultima},
                q.linha,
                q.coluna,
                q.categoria_qualidade,
                q.severidade,
                COALESCE(q.valor_bruto, ''),
                q.detalhe
            FROM sniffer_qualidade q
            INNER JOIN sniffer_execucoes e ON e.id = q.execucao_id
            ORDER BY q.execucao_id, q.id
            """
        )
        linhas_qualidade = cursor.fetchall()

    _escrever_csv_bi(caminho_catalogo, cols_catalogo, linhas_catalogo)
    _escrever_csv_bi(caminho_colunas, cols_colunas, linhas_colunas)
    _escrever_csv_bi(caminho_dimensoes, cols_dimensoes, linhas_dimensoes)
    _escrever_csv_bi(caminho_qualidade, cols_qualidade, linhas_qualidade)

    return caminho_catalogo, caminho_colunas, caminho_dimensoes, caminho_qualidade


def salvar_perfil_analitico(
    caminho_db: Path,
    perfil: DatasetProfile,
    modo_analise: str = "generico",
    exportar_bi: bool = True,
    pasta_saida_bi: Path | None = None,
) -> int:
    """Persiste o DatasetProfile no SQLite e atualiza os 4 CSVs agnosticos de BI."""
    executado_em = datetime.now().isoformat(timespec="seconds")
    dialect = perfil.sniff_report.dialect
    delim_repr = "\\t" if dialect.delimiter == "\t" else dialect.delimiter
    quote_repr = dialect.quotechar if dialect.quotechar is not None else "NONE"

    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT INTO sniffer_execucoes (
                executado_em, arquivo_origem, modo_analise, encoding, delimiter,
                quotechar, has_header, dialect_confidence, total_linhas, total_colunas,
                taxa_completude, total_anomalias, linhas_duplicadas
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                executado_em,
                perfil.source_name,
                modo_analise,
                dialect.encoding,
                delim_repr,
                quote_repr,
                1 if perfil.sniff_report.has_header else 0,
                dialect.confidence,
                perfil.total_rows,
                perfil.total_columns,
                perfil.completeness_rate,
                len(perfil.sniff_report.anomalies),
                perfil.duplicate_row_count,
            ),
        )
        execucao_id = int(cursor.lastrowid)

        linhas_colunas = [
            (
                execucao_id,
                col.index,
                col.original_name,
                col.sanitized_name,
                col.inferred_type,
                col.detected_format,
                col.analytical_role,
                col.total_rows,
                col.null_count,
                col.null_rate,
                col.distinct_count,
                col.uniqueness_rate,
                col.min_value,
                col.max_value,
                col.sum_value,
                col.mean_value,
                col.median_value,
                col.stdev_value,
                col.outlier_count,
                col.parse_anomaly_count,
                " | ".join(col.eliminated_candidates),
            )
            for col in perfil.columns
        ]
        if linhas_colunas:
            cursor.executemany(
                """
                INSERT INTO sniffer_colunas (
                    execucao_id, col_index, coluna_original, coluna_normalizada,
                    tipo_fisico, formato_detectado, papel_analitico, total_linhas,
                    qtd_nulos, taxa_nulos, qtd_distintos, taxa_unicidade,
                    valor_min, valor_max, soma, media, mediana, desvio_padrao,
                    qtd_outliers, qtd_anomalias_parse, candidatos_eliminados
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                linhas_colunas,
            )

        linhas_dimensoes = [
            (
                execucao_id,
                dim.column_name,
                dim.category_value,
                dim.count,
                dim.percentage,
                dim.rank,
            )
            for dim in perfil.dimension_summaries
        ]
        if linhas_dimensoes:
            cursor.executemany(
                """
                INSERT INTO sniffer_dimensoes (
                    execucao_id, coluna, valor_categoria, contagem, percentual, rank_categoria
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                linhas_dimensoes,
            )

        linhas_qualidade = [
            (
                execucao_id,
                (sig.row_index + 1) if sig.row_index is not None else None,
                sig.column_name,
                sig.category,
                sig.severity,
                sig.raw_value,
                sig.detail,
            )
            for sig in perfil.quality_signals
        ]
        if linhas_qualidade:
            cursor.executemany(
                """
                INSERT INTO sniffer_qualidade (
                    execucao_id, linha, coluna, categoria_qualidade, severidade, valor_bruto, detalhe
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                linhas_qualidade,
            )

        conn.commit()

    if exportar_bi:
        exportar_csvs_bi_analitico(caminho_db, pasta_saida_bi)

    return execucao_id


def excluir_execucao_analitica(
    caminho_db: Path,
    execucao_id: int,
    exportar_bi: bool = True,
    pasta_saida_bi: Path | None = None,
    compactar: bool = False,
) -> bool:
    """Remove uma execucao analitica e reexporta os CSVs agnosticos de BI."""
    with closing(_conectar_db(caminho_db)) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM sniffer_qualidade WHERE execucao_id = ?", (execucao_id,))
        cursor.execute("DELETE FROM sniffer_dimensoes WHERE execucao_id = ?", (execucao_id,))
        cursor.execute("DELETE FROM sniffer_colunas WHERE execucao_id = ?", (execucao_id,))
        cursor.execute("DELETE FROM sniffer_execucoes WHERE id = ?", (execucao_id,))
        excluido = cursor.rowcount > 0
        conn.commit()
        if excluido and compactar:
            conn.execute("VACUUM")

    if excluido and exportar_bi:
        exportar_csvs_bi_analitico(caminho_db, pasta_saida_bi)

    return bool(excluido)
