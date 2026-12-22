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


class IndiceJson:
    """Lê cada `pasta/*/*.json` uma vez só: guarda o que `extrair(dados)` devolve enquanto o arquivo não mudar (data
    e tamanho). Ler as gravações todas de novo custa segundos no Python do Windows (e cresce a cada aula); listar a
    pasta custa milissegundos. `serve(pasta, nome)` escolhe os arquivos pelo nome, sem abrir.
    Serve para várias threads: quem chega no meio da primeira leitura espera por ela."""

    def __init__(self, extrair, serve=lambda pasta, nome: True):
        self._extrair, self._serve = extrair, serve
        self._lidos: dict[str, dict] = {}                 # pasta → {arquivo: ((data, tamanho), valor)}
        self._lock = threading.Lock()

    def ler(self, pasta) -> list[tuple[Path, object]]:
        """[(arquivo, valor)] em ordem de nome. Arquivo ilegível fica de fora (e é tentado de novo na próxima)."""
        with self._lock:
            antes, agora = self._lidos.get(str(pasta), {}), {}
            for caminho, marca in self._listar(pasta):
                item = antes.get(caminho)
                if item is None or item[0] != marca:
                    try:
                        item = (marca, self._extrair(json.loads(Path(caminho).read_text(encoding="utf-8"))))
                    except (OSError, ValueError, TypeError, AttributeError, KeyError):
                        continue
                agora[caminho] = item
            self._lidos[str(pasta)] = agora
            return [(Path(c), agora[c][1]) for c in sorted(agora)]

    def _listar(self, pasta):
        try:
            dias = [d for d in os.scandir(pasta) if d.is_dir()]
        except OSError:
            return
        for d in dias:
            try:
                for f in os.scandir(d.path):
                    if f.name.endswith(".json") and self._serve(d.name, f.name):
                        st = f.stat()                     # no Windows já vem na listagem (não abre o arquivo)
                        yield f.path, (st.st_mtime_ns, st.st_size)
            except OSError:
                continue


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
