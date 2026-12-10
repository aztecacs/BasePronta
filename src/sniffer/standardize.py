import csv
import io

from .models import TypedTable


def padronizar_csv_rfc4180(
    tabela: TypedTable,
    incluir_cabecalho: bool = True,
) -> str:
    """Reescreve a tabela no padrao RFC-4180 puro sem colunas adicionais."""
    saida = io.StringIO(newline="")
    escritor = csv.writer(
        saida,
        delimiter=",",
        quotechar='"',
        doublequote=True,
        quoting=csv.QUOTE_MINIMAL,
        lineterminator="\r\n",
    )

    if incluir_cabecalho and tabela.columns:
        escritor.writerow(list(tabela.columns))

    for raw_row in tabela.raw_rows:
        escritor.writerow([raw_row.get(col, "") for col in tabela.columns])

    return saida.getvalue()


def padronizar_csv_rfc4180_bytes(
    tabela: TypedTable,
    incluir_cabecalho: bool = True,
) -> bytes:
    """Retorna o CSV padronizado RFC-4180 codificado em UTF-8 com BOM."""
    return padronizar_csv_rfc4180(
        tabela,
        incluir_cabecalho=incluir_cabecalho,
    ).encode("utf-8-sig")
