import csv
import io
import os
from pathlib import Path
from typing import Callable
import streamlit as st

from .labels import (
    MAX_PREVIEW_ROWS,
    OPCAO_AUTO,
    OPCAO_RIGIDEZ_FLEXIVEL,
    formatar_inteiro_br,
)


def detectar_modo_nuvem() -> bool:
    """Ativa modo sem persistencia em disco quando rodando na nuvem ou via MODO_NUVEM=1."""
    valor_env = os.getenv("MODO_NUVEM", "").strip().lower()
    if valor_env in ("1", "true", "sim", "yes"):
        return True
    if valor_env in ("0", "false", "nao", "no"):
        return False
    return bool(os.getenv("STREAMLIT_SHARING_MODE")) or Path("/mount/src").exists()


def resetar_ajustes_leitura() -> None:
    """Restaura os ajustes manuais da barra lateral para o padrao automatico."""
    st.session_state["cfg_separador"] = OPCAO_AUTO
    st.session_state["cfg_acentos"] = OPCAO_AUTO
    st.session_state["cfg_cabecalho"] = OPCAO_AUTO
    st.session_state["cfg_rigidez"] = OPCAO_RIGIDEZ_FLEXIVEL


def limpar_sessao_analise() -> None:
    """Remove da sessao em memoria todos os dados carregados e caches de exportacao."""
    for chave in ("ultimo_resultado", "ultimo_sniff_cache"):
        st.session_state.pop(chave, None)
    for chave in list(st.session_state.keys()):
        if str(chave).startswith("prep_dl_"):
            st.session_state.pop(chave, None)


def dicts_para_csv_bytes(linhas: list[dict]) -> bytes:
    """Serializa uma lista de dicionarios em bytes CSV UTF-8 com BOM."""
    if not linhas:
        return b""
    saida_io = io.StringIO()
    escritor = csv.DictWriter(saida_io, fieldnames=list(linhas[0].keys()))
    escritor.writeheader()
    escritor.writerows(linhas)
    return saida_io.getvalue().encode("utf-8-sig")


def escrever_dicts_em_disco(caminho: Path, linhas: list[dict]) -> Path:
    """Grava uma lista de dicionarios como CSV UTF-8 com BOM no disco local."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if not linhas:
        caminho.write_bytes(b"")
        return caminho
    with caminho.open(mode="w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=list(linhas[0].keys()))
        escritor.writeheader()
        escritor.writerows(linhas)
    return caminho


def obter_bytes_em_cache(
    estado: dict | None,
    chave: str,
    construtor: Callable[[], bytes],
) -> bytes:
    """Evita re-serializar exports pesados a cada interacao de filtro ou troca de aba."""
    if estado is None:
        return construtor()
    cache = estado.setdefault("export_bytes_cache", {})
    if chave not in cache:
        cache[chave] = construtor()
    return cache[chave]


def renderizar_download_sob_demanda(
    *,
    flag_key: str,
    btn_label: str,
    btn_key: str,
    btn_help: str,
    dl_label: str,
    dl_key: str,
    dl_help: str,
    file_name: str,
    mime: str,
    construtor_bytes: Callable[[], bytes],
    estado: dict | None,
    cache_key: str,
    btn_type: str = "secondary",
    dl_type: str = "secondary",
) -> None:
    """Prepara e exibe botao de download pelo navegador apenas quando solicitado."""
    if st.button(btn_label, type=btn_type, key=btn_key, help=btn_help):
        st.session_state[flag_key] = True
    if st.session_state.get(flag_key):
        st.download_button(
            label=dl_label,
            type=dl_type,
            data=obter_bytes_em_cache(estado, cache_key, construtor_bytes),
            file_name=file_name,
            mime=mime,
            key=dl_key,
            help=dl_help,
        )


def renderizar_dataframe_com_limite(
    linhas: list[dict],
    max_rows: int = MAX_PREVIEW_ROWS,
    label: str = "registros",
) -> None:
    """Exibe previa limitada em bases grandes mantendo os arquivos baixados completos."""
    if len(linhas) > max_rows:
        st.caption(
            f"Exibindo prévia dos primeiros {formatar_inteiro_br(max_rows)} de "
            f"{formatar_inteiro_br(len(linhas))} {label} para manter a tela leve "
            "(os arquivos baixados contêm 100% dos dados)."
        )
        st.dataframe(linhas[:max_rows], width="stretch")
    else:
        st.dataframe(linhas, width="stretch")
