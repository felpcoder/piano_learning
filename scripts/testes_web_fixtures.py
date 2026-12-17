# -*- coding: utf-8 -*-
"""Exercícios reais (como a página recebe) para os testes do desenho: `node web/testes.js` chama este script."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import web as W  # noqa: E402

CASOS = {
    "escala_md": {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60"},
    "escala_me": {"modo": "tecnica", "comando": "escala --tom C --maos ME --figura e --bpm 60"},
    "escala_mj": {"modo": "tecnica", "comando": "escala --tom C --maos MJ --figura e --bpm 60"},
    "escala_mj_2oit": {"modo": "tecnica", "comando": "escala --tom G --oitavas 2 --maos MJ --figura e --bpm 72"},
    "cadencia_mj": {"modo": "tecnica", "comando": "acordes --tipo cadencia --progressao 'I IV V7 I' --tom C --maos MJ"},
    "penta_stacc": {"modo": "tecnica", "comando": "escala --tipo pentacorde --tom C --maos MD --articulacao staccato"},
    "din_pf": {"modo": "tecnica", "comando": "escala --tipo pentacorde --tom C --maos MD --figura q --dinamica p-f"},
    "din_cresc": {"modo": "tecnica", "comando": "escala --tom C --oitavas 2 --maos MD --figura q --dinamica cresc-dim"},
    "md_forte": {"modo": "tecnica", "comando": "escala --tipo pentacorde --tom C --maos MJ --figura q --dinamica md-forte"},
    "ode_trecho": {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "5-8"},
    "ode_md": {"modo": "peca", "nome": "ode-alegria-md"},
    "leitura": {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 2, "bpm": 60},
    "ritmo": {"modo": "ritmo", "nivel": 2, "bpm": 60},
    "teoria": {"modo": "teoria", "tipos": "passo,triade", "n": 4, "raizes": "E,D"},
    "notas_triplas": {"modo": "notas", "faixa": "sol-basica", "n": 4, "juntas": "3", "acidentes": "D"},
}

if __name__ == "__main__":
    import random
    out = {}
    for nome, par in CASOS.items():
        modo, ex = W.novo_exercicio(par, random.Random(7))
        out[nome] = W.ex_publico(ex, modo)
    print(json.dumps(out, ensure_ascii=False))
