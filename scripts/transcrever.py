# -*- coding: utf-8 -*-
"""Criar a peça tocando: captura COM clique → JSON na mini-linguagem (DSL) de exercicios/pecas/.

As notas são as que o aluno tocou do livro dele (nada inventado). O resultado vem marcado
"transcrito do aluno — conferir com o livro" e com a lista do que ficou ambíguo; o aluno confere com
`./piano ver <nome>` e corrige o JSON.

Como decide:
- tempo de cada ataque = (t − latência − t0) / spb, quantizado na grade (padrão colcheia = 0,5 tempo);
  ataque longe da grade (> 30% do passo) entra nas ambiguidades;
- mãos pelo ponto de divisão (padrão Dó central: dele para cima = MD);
- notas da mesma mão no mesmo ponto da grade = acorde;
- duração = até o próximo ataque da mesma mão; pausa só se o som parou ≥ 1 tempo e ≥ metade do intervalo
  (staccato não vira pausa); valores que cruzam a barra ou não cabem numa figura viram ligadura (~);
- grafia pela armadura estimada (ou --tom).
"""
from __future__ import annotations

import json

from avaliador import extrair_notas
from teoria import localizar, nome_duracao, tempos_por_compasso

FIGURAS = [(4.0, "w"), (3.0, "h."), (2.0, "h"), (1.5, "q."), (1.0, "q"), (0.75, "e."), (0.5, "e"), (0.25, "s")]
ORIGEM = "transcrito do aluno — conferir com o livro"


class SemClique(ValueError):
    pass


def _q(x, passo):
    return round(round(x / passo) * passo, 6)


def _figuras(d, passo):
    """Decompõe uma duração em figuras (maior primeiro). Sobra menor que a grade é descartada."""
    out = []
    resto = round(d, 6)
    while resto >= passo - 1e-6:
        for v, cod in FIGURAS:
            if v <= resto + 1e-6 and v >= passo - 1e-6:
                out.append((v, cod))
                resto = round(resto - v, 6)
                break
        else:
            break
    return out


def _partir(ini, d, bpc, anac, passo):
    """Parte [ini, ini+d) nas barras e em figuras válidas → [(b, dur, código)]."""
    out, b, fim = [], ini, round(ini + d, 6)
    while b < fim - 1e-6:
        x = b - anac
        prox_barra = anac + (int(x // bpc) + 1) * bpc if x >= 0 else anac
        if prox_barra <= b + 1e-6:
            prox_barra = b + bpc
        ate = min(fim, prox_barra)
        for v, cod in _figuras(ate - b, passo):
            out.append((b, v, cod))
            b = round(b + v, 6)
        b = ate
    return out


def transcrever(dados: dict, compasso: str = "4/4", grade: float = 0.5, divisao: int = 60,
                anacruse: float = 0.0, tom: str | None = None, nome: str = "transcrito",
                titulo: str | None = None) -> dict:
    """Devolve o JSON da peça (sem gravar) com "ambiguidades"."""
    from musicas import estimar_tonalidade, soletrar_na_tonalidade
    gr = dados.get("grade") or {}
    if gr.get("t0") is None or not gr.get("spb"):
        raise SemClique("essa captura não tem clique (grade): grave com `./piano capturar --bpm 60` para transcrever "
                        "(sem o clique não dá para saber em que tempo cada nota caiu)")
    if grade not in (0.25, 0.5, 1.0):
        raise ValueError("--grade: 0.25 (semicolcheia), 0.5 (colcheia) ou 1 (semínima)")
    toc, _ = extrair_notas(dados.get("eventos") or [])
    if not toc:
        raise ValueError("a captura não tem notas")
    spb, t0, lat = gr["spb"], gr["t0"], gr.get("latencia_s") or 0.0
    bpc = tempos_por_compasso(compasso)
    amb = []

    def onde(b):
        c, t = localizar(b, compasso, anacruse)
        return f"c. {c} t. {t:g}"

    notas = []
    for n in toc:
        b = (n["t"] - lat - t0) / spb
        if b < -grade / 2:
            continue                                  # tocou durante a contagem: fora
        bq = max(0.0, _q(b, grade))
        if abs(b - bq) > 0.3 * grade:
            amb.append(f"{onde(bq)}: ataque entre duas posições da grade ({b:.2f} tempo) — confira o ritmo")
        fim = (n["off"] - lat - t0) / spb if n.get("off") else b + grade
        notas.append({"p": n["p"], "b": bq, "solta": fim, "mao": "MD" if n["p"] >= divisao else "ME"})
    if not notas:
        raise ValueError("nenhuma nota depois da contagem")
    arm = tom or estimar_tonalidade([{"p": n["p"], "b": n["b"], "mao": n["mao"]} for n in notas])["armadura"]
    fim_total = max(max(n["b"] for n in notas) + grade, max(_q(n["solta"], grade) for n in notas))
    comp_fim = anacruse + (int(max(0.0, fim_total - anacruse - 1e-6) // bpc) + 1) * bpc
    maos = {}
    for mao in ("MD", "ME"):
        ns = [n for n in notas if n["mao"] == mao]
        if not ns:
            continue
        grupos = {}
        for n in ns:
            grupos.setdefault(n["b"], []).append(n)
        bs = sorted(grupos)
        toks, cursor = [], 0.0
        for k, b in enumerate(bs):
            g = grupos[b]
            if b > cursor + 1e-6:                     # pausa antes (inclui o começo da mão)
                for bb, _v, cod in _partir(cursor, b - cursor, bpc, anacruse, grade):
                    toks.append((bb, f"r/{cod}"))
            prox = bs[k + 1] if k + 1 < len(bs) else None
            solta = max(x["solta"] for x in g)
            soou = max(grade, _q(solta - b, grade))
            if prox is None:
                d = soou
                resto_comp = comp_fim - (b + d)
                if 0 < resto_comp < 1.0 - 1e-6:       # última nota soltou um pouco cedo: completa o compasso
                    d += resto_comp
            else:
                ioi = prox - b
                silencio = ioi - soou                     # na grade: jitter de soltura não cria/apaga pausa
                d = ioi
                if silencio >= 1.0 - 1e-6 and silencio >= 0.5 * ioi:
                    d = min(ioi, soou)
                    if (solta - b) < 0.5:
                        amb.append(f"{onde(b)}: nota bem curta seguida de pausa — staccato ou pausa? confira")
                elif (solta - b) < 0.5 * ioi and ioi >= 1.0:
                    amb.append(f"{onde(b)}: nota curta ({solta - b:.2f} de {ioi:g} tempos) — staccato ou pausa? confira")
            ps = sorted({x["p"] for x in g})
            nomes = [soletrar_na_tonalidade(p, arm) for p in ps]
            alt = nomes[0] if len(nomes) == 1 else "[" + ",".join(nomes) + "]"
            partes = _partir(b, d, bpc, anacruse, grade)
            if not partes:
                amb.append(f"{onde(b)}: duração menor que a grade — confira")
                partes = [(b, grade, dict((v, c) for v, c in FIGURAS)[grade])]
            for j, (bb, _v, cod) in enumerate(partes):
                toks.append((bb, f"{alt}/{cod}" + ("~" if j < len(partes) - 1 else "")))
            cursor = round(b + sum(v for _bb, v, _c in partes), 6)
        if cursor < comp_fim - 1e-6:
            for bb, _v, cod in _partir(cursor, comp_fim - cursor, bpc, anacruse, grade):
                toks.append((bb, f"r/{cod}"))
        # barras
        linha, ultimo_c = [], None
        for bb, tk in toks:
            c, _t = localizar(bb, compasso, anacruse)
            if ultimo_c is not None and c != ultimo_c:
                linha.append("|")
            linha.append(tk)
            ultimo_c = c
        linha.append("|")
        maos[mao] = " ".join(linha)
    return {"id": nome, "titulo": titulo or f"{nome} (transcrito)", "tipo": "peca", "compasso": compasso,
            "bpm": round(60 / spb), "anacruse": anacruse, "origem": ORIGEM, "armadura_estimada": arm,
            "texto": ["  Transcrito do que você tocou: confira cada compasso com o livro antes de usar."],
            "ambiguidades": amb, "maos": maos,
            "criterios": {"precisao_min_pct": 100, "desvio_medio_max_ms": 50, "hesitacoes_max": 0}}


def texto_resumo(peca: dict) -> str:
    L = [f"Transcrição '{peca['id']}': {peca['compasso']}, ♩={peca['bpm']}, armadura estimada {peca['armadura_estimada']}"]
    for m, linha in peca["maos"].items():
        L.append(f"  {m}: {linha}")
    if peca["ambiguidades"]:
        L.append(f"  Ambíguo ({len(peca['ambiguidades'])}) — confira no livro:")
        L += [f"   · {a}" for a in peca["ambiguidades"][:20]]
    else:
        L.append("  Nada ambíguo na grade — mesmo assim, confira com o livro.")
    return "\n".join(L)


if __name__ == "__main__":                            # uso direto: python3 transcrever.py captura.json
    import sys
    print(json.dumps(transcrever(json.load(open(sys.argv[1], encoding="utf-8"))), ensure_ascii=False, indent=1))
    _ = nome_duracao
