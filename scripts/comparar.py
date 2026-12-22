# -*- coding: utf-8 -*-
"""Comparar duas gravações (A = antes, B = depois): o que melhorou, piorou ou ficou igual.

Usa a avaliação já gravada (o mesmo avaliador — nenhum critério novo). Captura livre usa as medidas sem
gabarito do avaliador (analise_livre). Exercícios diferentes: compara mesmo assim, com aviso.
"""
from __future__ import annotations

import hashlib
import json

from avaliador import analise_livre
from exercicios import articulacao_diferente

# (caminho, rótulo, direção: +1 maior é melhor, −1 menor é melhor, 0 neutro, unidade, diferença mínima)
AVALIADO = [
    ("aprovado", "aprovado", +1, "", 0),
    ("pontuacao", "pontuação", +1, "", 2),
    ("notas.precisao_pct", "notas certas", +1, "%", 1),
    ("notas.erradas", "notas erradas", -1, "", 0),
    ("notas.faltando", "notas faltando", -1, "", 0),
    ("notas.extras", "notas a mais", -1, "", 0),
    ("tempo.desvio_medio_ms", "desvio médio do pulso", -1, " ms", 4),
    ("tempo.desvio_max_ms", "maior desvio", -1, " ms", 10),
    ("tempo.bpm_real", "♩ real", 0, "", 1),
    ("_bpm_fora_pct", "distância do ♩ pedido", -1, "%", 1),
    ("tempo.hesitacoes", "hesitações", -1, "", 0),
    ("maos.assincronia_media_ms", "assincronia das mãos", -1, " ms", 4),
    ("dinamica.vel_media", "volume médio (velocity)", 0, "", 3),
    ("dinamica.cv_pct", "irregularidade do volume (CV)", 0, "%", 2),
    ("articulacao.legato.pct_ok", "legato certo", +1, "%", 3),
    ("articulacao.staccato.pct_ok", "staccato certo", +1, "%", 3),
]
NOTAS = [
    ("aprovado", "aprovado", +1, "", 0),
    ("acerto_pct", "acerto", +1, "%", 1),
    ("tempo_medio_s", "tempo médio por resposta", -1, " s", 0.2),
]
LIVRE = [
    ("_n_hesitacoes", "hesitações", -1, "", 0),
    ("_n_recomecos", "recomeços", -1, "", 0),
    ("andamento.bpm_estimado", "♩ estimado", 0, "", 1),
    ("_variacao_abs", "variação do andamento (estimativa)", -1, "%", 2),
    ("vs_grade.medio_abs", "desvio médio do clique", -1, " ms", 4),
    ("vel_media", "volume médio (velocity)", 0, "", 3),
    ("vel_cv_pct", "irregularidade do volume (CV)", 0, "%", 2),
    ("maos_estimadas.assincronia_media_ms", "assincronia MD×ME (estimada)", -1, " ms", 4),
    ("duracao_s", "duração", 0, " s", 1),
]


def _pegar(d, caminho):
    for k in caminho.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _id_exercicio(d):
    ex = d.get("exercicio")
    if not ex:
        return None
    if ex.get("notas"):
        chave = [(n.get("b"), n.get("p"), n.get("mao")) for n in ex["notas"]] + [articulacao_diferente(ex)]
        return hashlib.sha1(json.dumps(chave).encode()).hexdigest()[:12]
    return ex.get("titulo")


def _familia(d):
    av = d.get("avaliacao") or {}
    if d.get("tipo") in ("leitura-notas", "teoria") or ("acerto_pct" in av and "notas" not in av):
        return "notas"
    if isinstance(av.get("notas"), dict) and d.get("exercicio"):
        return "avaliado"
    return "livre"


def _medidas(d, familia):
    av = dict(d.get("avaliacao") or {})
    if familia == "avaliado":
        dif = _pegar(av, "tempo.bpm_dif_pct")
        av["_bpm_fora_pct"] = abs(dif) if dif is not None else None
        return av
    if familia == "notas":
        return av
    a = analise_livre(d.get("eventos") or [], d.get("grade"))
    a["_n_hesitacoes"] = len(a.get("hesitacoes") or [])
    a["_n_recomecos"] = len(a.get("recomecos") or [])
    v = _pegar(a, "andamento.variacao_pct")
    a["_variacao_abs"] = abs(v) if v is not None else None
    return a


def _titulo(d):
    ex = d.get("exercicio") or {}
    art = articulacao_diferente(ex)                      # o título da escala não diz que é em staccato
    return (ex.get("titulo") or d.get("rotulo") or d.get("tipo") or "gravação") + (f" — {art}" if art else "")


def comparar(a: dict, b: dict, nome_a="A", nome_b="B") -> dict:
    fa, fb = _familia(a), _familia(b)
    avisos = []
    mesmo = _id_exercicio(a) is not None and _id_exercicio(a) == _id_exercicio(b)
    if fa != fb:
        familia = "livre"                                  # base comum: as medidas sem gabarito dos dois
        avisos.append("tipos diferentes (exercício avaliado × captura livre): comparo só as medidas sem gabarito")
    else:
        familia = fa
    if not mesmo and familia != "livre":
        avisos.append(f"exercícios diferentes ({_titulo(a)} × {_titulo(b)}): a comparação vale só como referência")
    if familia == "livre" and fa == fb == "livre":
        avisos.append("captura livre: medidas sem gabarito (não dizem se as notas estão certas)")
    ma, mb = _medidas(a, familia), _medidas(b, familia)
    tabela = {"avaliado": AVALIADO, "notas": NOTAS, "livre": LIVRE}[familia]
    linhas = []
    for cam, rot, dirc, un, tol in tabela:
        va, vb = _pegar(ma, cam), _pegar(mb, cam)
        if va is None and vb is None:
            continue
        ln = {"medida": rot, "a": va, "b": vb, "unidade": un, "seta": "", "melhor": None, "dif": None}
        if isinstance(va, bool) or isinstance(vb, bool):
            if va != vb and va is not None and vb is not None:
                ln["seta"] = "↑" if vb else "↓"
                ln["melhor"] = "B" if vb else "A"
            else:
                ln["seta"] = "="
        elif isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            dif = round(vb - va, 1)
            ln["dif"] = dif
            if abs(dif) <= tol:
                ln["seta"] = "="
            else:
                ln["seta"] = "↑" if dif > 0 else "↓"
                if dirc:
                    ln["melhor"] = "B" if dif * dirc > 0 else "A"
        linhas.append(ln)
    melhorou = [l["medida"] for l in linhas if l["melhor"] == "B"]
    piorou = [l["medida"] for l in linhas if l["melhor"] == "A"]
    return {"a": {"nome": nome_a, "titulo": _titulo(a), "quando": a.get("quando")},
            "b": {"nome": nome_b, "titulo": _titulo(b), "quando": b.get("quando")},
            "familia": familia, "mesmo_exercicio": mesmo, "avisos": avisos, "linhas": linhas,
            "melhorou": melhorou, "piorou": piorou}


def _fmt(v, un):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "sim" if v else "não"
    return f"{v:g}{un}" if isinstance(v, (int, float)) else str(v)


def texto(c: dict) -> str:
    L = [f"A: {c['a']['nome']}  ({c['a']['titulo']}, {c['a']['quando'] or '?'})",
         f"B: {c['b']['nome']}  ({c['b']['titulo']}, {c['b']['quando'] or '?'})"]
    L += [f"⚠ {x}" for x in c["avisos"]]
    larg = max([len(l["medida"]) for l in c["linhas"]] + [6])
    L.append(f"  {'medida':<{larg}}  {'A':>10}  {'B':>10}")
    for l in c["linhas"]:
        marca = {"B": "melhor", "A": "pior", None: ""}[l["melhor"]]
        L.append(f"  {l['medida']:<{larg}}  {_fmt(l['a'], l['unidade']):>10}  {_fmt(l['b'], l['unidade']):>10}"
                 f"  {l['seta']} {marca}".rstrip())
    L.append(f"Melhorou: {', '.join(c['melhorou']) or 'nada que passe da margem'}")
    L.append(f"Piorou: {', '.join(c['piorou']) or 'nada que passe da margem'}")
    return "\n".join(L)
