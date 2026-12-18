# -*- coding: utf-8 -*-
"""Escrita segura dos arquivos que guardam estado (gravações, sessões, progresso, config, planos, catálogo).

Grava num temporário na mesma pasta e troca com `os.replace`: quem lê vê o arquivo antigo inteiro ou o novo
inteiro, nunca pela metade — nem se o processo cair no meio da escrita (página fechada, Ctrl+C, queda do
Python do Windows). Serve nos dois Pythons (Windows e WSL), que escrevem na mesma pasta.

Use sempre `gravar_texto`/`gravar_json` para arquivo que precisa sobreviver; `write_text` direto só para
arquivo descartável (o teste `t_escritas_persistentes_sao_atomicas` confere).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path


def gravar_texto(caminho, texto: str) -> Path:
    """Escreve `texto` (UTF-8, fim de linha "\\n") em `caminho` de forma atômica. Devolve o caminho."""
    caminho = Path(caminho)
    tmp = caminho.with_name(f".{caminho.name}.{os.getpid()}-{threading.get_ident()}-{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "x", encoding="utf-8", newline="\n") as f:
            f.write(texto)
        _trocar(tmp, caminho)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return caminho


def gravar_json(caminho, dados, indent: int | None = 1, final: str = "") -> Path:
    """JSON com acentos legíveis (ensure_ascii=False); `final="\\n"` para terminar com quebra de linha."""
    return gravar_texto(caminho, json.dumps(dados, ensure_ascii=False, indent=indent) + final)


def _trocar(tmp: Path, caminho: Path, tentativas: int = 5):
    # No Windows, os.replace falha (PermissionError) se outro processo está com o destino aberto naquele
    # instante (ex.: a página lendo enquanto o terminal grava): tenta de novo por alguns ms antes de desistir.
    for k in range(tentativas):
        try:
            os.replace(tmp, caminho)
            return
        except PermissionError:
            if k == tentativas - 1:
                raise
            time.sleep(0.02 * (k + 1))
