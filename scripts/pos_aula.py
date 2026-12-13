# -*- coding: utf-8 -*-
"""Pós-aula (WSL), chamado pelo atalho `./piano` DEPOIS que `aula encerrar` terminou no Windows.

memória (sincronizar) → resumo da aula → índice da busca, cada um com o seu flag em config.json.
Nunca impede o encerramento: a aula já está encerrada quando isto roda; qualquer falha vai para
logs/pos-aula.log e o próximo passo segue. Tempo limitado (índice: --limite-indice s). Só lê gravacoes/.
Não fala com a página nem com o MIDI.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))


def _log(raiz: Path, msg: str):
    (raiz / "logs").mkdir(exist_ok=True)
    with open(raiz / "logs" / "pos-aula.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def python_busca(raiz: Path) -> Path | None:
    p = raiz / ".venv-busca" / "bin" / "python"
    return p if p.exists() else None


def rodar(raiz: Path, limite_indice: float = 45.0, aula_arquivo: str | None = None) -> dict:
    cfg = {}
    try:
        cfg = json.loads((raiz / "config.json").read_text(encoding="utf-8"))
    except Exception as x:
        _log(raiz, f"config.json ilegível ({x}); usando padrões")
    out = {"memoria": None, "resumo": None, "indice": None, "erros": []}
    con = None
    t0 = time.time()
    if cfg.get("memoria", True):
        try:
            import memoria as M
            con = M.conectar(raiz / "memoria.db")
            st = M.sincronizar(con, raiz)
            out["memoria"] = f"{st['validas']} execuções válidas, {st['novas']} novas, {st['divergencias']} divergência(s)"
        except Exception:
            out["erros"].append("memória")
            _log(raiz, "memória falhou:\n" + traceback.format_exc())
    else:
        out["memoria"] = "desligada (config.json)"
    if cfg.get("resumo_aula", True) and con is not None:
        try:
            import resumo_aula as R
            r = R.gerar(con, raiz, aula_arquivo=aula_arquivo)
            f = R.salvar(con, raiz, r)
            out["resumo"] = f.relative_to(raiz).as_posix()
        except Exception:
            out["erros"].append("resumo")
            _log(raiz, "resumo falhou:\n" + traceback.format_exc())
    elif not cfg.get("resumo_aula", True):
        out["resumo"] = "desligado (config.json)"
    if cfg.get("busca", True):
        py = python_busca(raiz)
        if py is None:
            out["indice"] = "busca não instalada (.venv-busca)"
        else:
            try:
                r = subprocess.run([str(py), str(AQUI / "busca.py"), "indexar", "--raiz", str(raiz),
                                    "--limite", str(limite_indice)], capture_output=True, text=True,
                                   timeout=limite_indice + 20)
                out["indice"] = (r.stdout.strip().splitlines() or ["?"])[-1]
                if r.returncode != 0:
                    out["erros"].append("índice")
                    _log(raiz, f"índice saiu com {r.returncode}:\n{r.stdout}\n{r.stderr}")
            except subprocess.TimeoutExpired:
                out["erros"].append("índice")
                out["indice"] = "interrompido pelo limite de tempo (continua na próxima vez, é incremental)"
                _log(raiz, "índice: limite de tempo estourado")
            except Exception:
                out["erros"].append("índice")
                _log(raiz, "índice falhou:\n" + traceback.format_exc())
    else:
        out["indice"] = "desligado (config.json)"
    out["segundos"] = round(time.time() - t0, 1)
    _log(raiz, "ok " + json.dumps(out, ensure_ascii=False))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", default=str(AQUI.parent))
    ap.add_argument("--limite-indice", type=float, default=45.0)
    ap.add_argument("--aula")
    a = ap.parse_args()
    raiz = Path(a.raiz).resolve()
    try:
        o = rodar(raiz, a.limite_indice, a.aula)
        print(f"Pós-aula: memória {o['memoria']} · resumo {o['resumo'] or '—'} · índice {o['indice'] or '—'}"
              + (f" · falhou: {', '.join(o['erros'])} (ver logs/pos-aula.log)" if o["erros"] else ""))
    except Exception:
        _log(raiz, "pós-aula falhou:\n" + traceback.format_exc())
        print("Pós-aula falhou (ver logs/pos-aula.log); a aula já estava encerrada.")
    return 0                                    # nunca devolve erro: o encerramento já aconteceu


if __name__ == "__main__":
    sys.exit(main())
