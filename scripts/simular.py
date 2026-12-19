# -*- coding: utf-8 -*-
"""Gera performances MIDI simuladas (para testar o avaliador sem o piano).

Exemplo (gera um arquivo de captura que `./piano avaliar` entende):
  python3 simular.py "escala --tom C --maos MD --bpm 60" --erradas 3:66 --hesitacao 8:1.2 --saida /tmp/x.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def simular(ex, bpm_real=None, jitter_ms=12.0, atraso_ms=0.0, erradas=None, faltando=None, extras=None,
            hesitacao=None, vel=(70, 5), legato=1.0, staccato=0.4, assinc_me_ms=0.0, espalhamento_ms=0.0,
            atrasos_nota=None, vel_por_mao=None, vel_inclinacao=0.0, com_grade=True, latencia_ms=0.0, semente=1,
            duracoes=None):
    """Devolve (eventos, grade). Índices referem-se a ex['notas'] (ordem por b, altura).
    duracoes: {índice: tempos que a tecla fica presa} (o resto segue legato/staccato)."""
    rng = random.Random(semente)
    erradas, faltando = erradas or {}, set(faltando or [])
    atrasos_nota = atrasos_nota or {}
    spb_alvo = 60.0 / ex["bpm"]
    spb = 60.0 / (bpm_real or ex["bpm"])
    t0 = 2.0
    eventos = []
    pausa_acum = 0.0
    hes_i, hes_s = hesitacao if hesitacao else (None, 0.0)
    for i, n in enumerate(ex["notas"]):
        if hes_i is not None and i == hes_i:
            pausa_acum += hes_s
        if i in faltando:
            continue
        t = t0 + n["b"] * spb + pausa_acum + atraso_ms / 1000 + rng.gauss(0, jitter_ms / 1000) + latencia_ms / 1000
        t += atrasos_nota.get(i, 0) / 1000
        if n.get("mao") == "ME":
            t -= assinc_me_ms / 1000
        if espalhamento_ms:
            t += rng.uniform(0, espalhamento_ms) / 1000
        p = erradas.get(i, n["p"] if n["p"] is not None else 60)
        v = rng.gauss(*vel) + vel_inclinacao * n["b"]
        if vel_por_mao and n.get("mao") in vel_por_mao:
            v = rng.gauss(vel_por_mao[n["mao"]], vel[1])
        elif n.get("din") or ex.get("dinamicas"):
            for s in ex.get("dinamicas", []):
                if s["de_b"] <= n["b"] < s["ate_b"] and s.get("mao") in (None, n.get("mao")):
                    if s["tipo"] in ("pp", "p", "mp", "mf", "f", "ff"):
                        v = {"pp": 30, "p": 45, "mp": 58, "mf": 70, "f": 88, "ff": 105}[s["tipo"]] + rng.gauss(0, 3)
                    elif s["tipo"] in ("cresc", "dim"):
                        frac = (n["b"] - s["de_b"]) / max(1e-6, s["ate_b"] - s["de_b"])
                        v = (45 + 45 * frac if s["tipo"] == "cresc" else 90 - 45 * frac) + rng.gauss(0, 3)
        v = int(max(1, min(127, v)))
        razao = staccato if n.get("art") == "st" else legato
        dur = max(0.03, (duracoes or {}).get(i, n["d"] * razao) * spb)
        eventos.append({"t": round(t, 5), "tipo": "on", "nota": p, "vel": v, "canal": 0})
        eventos.append({"t": round(t + dur, 5), "tipo": "off", "nota": p, "vel": 0, "canal": 0})
    for b, p in extras or []:
        t = t0 + b * spb + rng.gauss(0, 0.01)
        eventos.append({"t": round(t, 5), "tipo": "on", "nota": p, "vel": 50, "canal": 0})
        eventos.append({"t": round(t + 0.1, 5), "tipo": "off", "nota": p, "vel": 0, "canal": 0})
    # numa tecla de verdade não dá para tocar de novo sem soltar: a nota repetida solta antes do novo ataque
    por_tecla = {}
    for e in eventos:
        por_tecla.setdefault(e["nota"], []).append(e)
    for evs in por_tecla.values():
        ons = sorted(e["t"] for e in evs if e["tipo"] == "on")
        pares = sorted(((a, b) for a, b in zip([e for e in evs if e["tipo"] == "on"], [e for e in evs if e["tipo"] == "off"])),
                       key=lambda x: x[0]["t"])
        for a, b in pares:
            seg = [t for t in ons if t > a["t"] + 1e-9]
            if seg and b["t"] > seg[0] - 0.02:
                b["t"] = round(max(a["t"] + 0.03, seg[0] - 0.02), 5)
    eventos.sort(key=lambda e: (e["t"], e["tipo"] == "on"))
    grade = {"t0": t0, "spb": spb_alvo, "latencia_s": latencia_ms / 1000, "clique": "simulado"} if com_grade else None
    return eventos, grade


def _par(txt, conv=int):
    out = {}
    for x in (txt or "").split(","):
        if x:
            a, b = x.split(":")
            out[int(a)] = conv(b)
    return out


def main():
    from piano import construir_parser, ex_acordes, ex_escala, ex_peca
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", help="ex.: \"escala --tom C --maos MD --bpm 60\" ou \"tocar ode-alegria-md\"")
    ap.add_argument("--bpm-real", type=float)
    ap.add_argument("--jitter", type=float, default=12)
    ap.add_argument("--erradas", help="i:midi,i:midi")
    ap.add_argument("--faltando", help="i,i")
    ap.add_argument("--hesitacao", help="i:segundos")
    ap.add_argument("--sem-grade", action="store_true", help="simula metrônomo do celular (sem clique do script)")
    ap.add_argument("--saida", required=True)
    a = ap.parse_args()
    sub = construir_parser().parse_args(shlex.split(a.comando))
    ex = {"escala": ex_escala, "acordes": ex_acordes, "tocar": ex_peca}[sub.cmd](sub)
    hes = None
    if a.hesitacao:
        i, s = a.hesitacao.split(":")
        hes = (int(i), float(s))
    ev, gr = simular(ex, bpm_real=a.bpm_real, jitter_ms=a.jitter, erradas=_par(a.erradas),
                     faltando={int(x) for x in (a.faltando or "").split(",") if x}, hesitacao=hes,
                     com_grade=not a.sem_grade)
    with open(a.saida, "w", encoding="utf-8") as f:
        json.dump({"tipo": ex.get("tipo"), "simulado": True, "exercicio": ex, "grade": gr, "eventos": ev}, f,
                  ensure_ascii=False, indent=1)
    print(a.saida)


if __name__ == "__main__":
    main()
