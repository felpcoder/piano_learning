# -*- coding: utf-8 -*-
"""Consultas à memória (memoria.db): histórico de um exercício/habilidade, perfil de erros, aulas.

Regras: só execuções válidas; menos de MIN_AMOSTRAS → "dados insuficientes" (nunca vira tendência);
os limites usados para dizer "atrasa", "irregular" etc. são os mesmos com que o avaliador escreve as
observações (não há critério novo aqui): deriva ≥ 6%, passagem do polegar > 40 ms, CV > 20%, assincronia > 30 ms.
"""
from __future__ import annotations

import statistics as st
from collections import Counter, defaultdict

MIN_AMOSTRAS = 3
LIM_DERIVA_PCT = 6          # avaliador: "Acelerou/Desacelerou" a partir de 6%
LIM_ATRASO_MS = 40          # avaliador: passagem do polegar suspeita acima de 40 ms
LIM_CV_PCT = 20             # avaliador: volume irregular acima de 20%
LIM_ASSINC_MS = 30          # avaliador: mãos juntas desencontradas acima de 30 ms
NOME_ERRO = {"errada": "nota errada", "faltou": "nota faltando", "hesitacao": "hesitação", "tempo_fora": "fora do tempo",
             "passagem_suspeita": "passagem do polegar atrasada/desigual", "extra": "nota a mais", "insercao": "nota inserida"}
MARGEM = {"desvio_medio_ms": 4, "precisao_pct": 1, "bpm_alvo": 1, "assincronia_ms": 4}   # as do comparar


def _med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None


def _tendencia(vals, campo, menor_melhor):
    """Primeira metade × segunda metade (medianas). < MIN_AMOSTRAS → dados insuficientes."""
    vals = [v for v in vals if v is not None]
    if len(vals) < MIN_AMOSTRAS:
        return {"campo": campo, "status": "dados insuficientes", "n": len(vals)}
    h = len(vals) // 2
    a, b = _med(vals[:h]), _med(vals[-h:])
    dif = b - a
    if abs(dif) <= MARGEM.get(campo, 0):
        s = "estável"
    else:
        s = "melhorou" if (dif < 0) == menor_melhor else "piorou"
    return {"campo": campo, "status": s, "de": a, "para": b, "n": len(vals)}


def _linhas_exec(con, where, args):
    return con.execute(f"SELECT * FROM execucao WHERE valida=1 AND {where} ORDER BY quando, arquivo", args).fetchall()


def exercicios_que_casam(con, termo):
    t = f"%{termo}%"
    return [r[0] for r in con.execute(
        "SELECT exercicio, COUNT(*) FROM execucao WHERE valida=1 AND (exercicio LIKE ? OR exercicio_titulo LIKE ? "
        "OR arquivo LIKE ?) GROUP BY exercicio ORDER BY MAX(quando) DESC", (t, t, t))]


def historico(con, exercicio=None, habilidade=None, n=10) -> dict:
    if exercicio is not None:
        alvos = exercicios_que_casam(con, exercicio)
        if not alvos:
            return {"erro": f"nenhuma execução válida de '{exercicio}'"}
        if len(alvos) > 1 and exercicio not in alvos:
            return {"ambiguo": alvos}
        chave = exercicio if exercicio in alvos else alvos[0]
        rows = _linhas_exec(con, "exercicio = ?", (chave,))
        titulo = chave
    else:
        rows = _linhas_exec(con, "habilidade = ?", (habilidade,))
        titulo = f"habilidade {habilidade}"
        if not rows:
            return {"erro": f"nenhuma execução válida da habilidade {habilidade}"}
    tent = [{"quando": r["quando"], "arquivo": r["arquivo"], "aprovado": bool(r["aprovado"]), "bpm": r["bpm_alvo"],
             "precisao_pct": r["precisao_pct"], "desvio_medio_ms": r["desvio_medio_ms"],
             "assincronia_ms": r["assincronia_ms"], "hesitacoes": r["hesitacoes"], "acerto_pct": r["acerto_pct"],
             "degrau": r["degrau"], "exercicio": r["exercicio"], "conduta": _col(r, "conduta"),
             "conduta_ok": _col(r, "conduta_ok"), "conduta_motivo": _col(r, "conduta_motivo")} for r in rows]
    aprov = [t for t in tent if t["aprovado"]]
    melhor = max(aprov, key=lambda t: (t["bpm"] or 0, -(t["desvio_medio_ms"] or 1e9))) if aprov else None
    tend = [_tendencia([t["precisao_pct"] for t in tent], "precisao_pct", False),
            _tendencia([t["desvio_medio_ms"] for t in tent], "desvio_medio_ms", True),
            _tendencia([t["bpm"] for t in tent], "bpm_alvo", False)]
    if any(t["assincronia_ms"] is not None for t in tent):
        tend.append(_tendencia([t["assincronia_ms"] for t in tent], "assincronia_ms", True))
    if any(t["acerto_pct"] is not None for t in tent):
        tend.append(_tendencia([t["acerto_pct"] for t in tent], "precisao_pct", False))
    ids = [r["id"] for r in rows]
    onde = []
    if ids:
        q = ",".join("?" * len(ids))
        for r in con.execute(f"SELECT compasso, mao, tipo, contexto, COUNT(DISTINCT execucao_id) n, COUNT(*) total "
                             f"FROM erro WHERE execucao_id IN ({q}) AND tipo IN ('errada','faltou','hesitacao',"
                             f"'tempo_fora','passagem_suspeita') GROUP BY 1,2,3,4 ORDER BY n DESC, total DESC LIMIT 6",
                             ids):
            onde.append({"compasso": r["compasso"], "mao": r["mao"], "tipo": r["tipo"], "contexto": r["contexto"],
                         "tentativas": r["n"], "de": len(ids)})
    return {"titulo": titulo, "n": len(tent), "aprovadas": len(aprov), "melhor": melhor, "tendencias": tend,
            "onde_erra": onde, "tentativas": tent[-n:], "suficiente": len(tent) >= MIN_AMOSTRAS,
            "retencao": retencao(tent)}


def _col(r, k):
    try:
        return r[k]
    except (IndexError, KeyError):
        return None


def retencao(tent) -> dict | None:
    """Testes de retenção (D5 / conduta a_frio). A frio com a conduta violada NÃO conta como D5."""
    d5 = [t for t in tent if t.get("degrau") == "D5" or t.get("conduta") == "a_frio"]
    if not d5:
        return None
    fora = [{"quando": t["quando"], "motivo": t["conduta_motivo"] or "conduta a frio violada"}
            for t in d5 if t.get("conduta") == "a_frio" and t.get("conduta_ok") == 0]
    validas = [t for t in d5 if not (t.get("conduta") == "a_frio" and t.get("conduta_ok") == 0)]
    return {"validas": len(validas), "aprovadas": sum(1 for t in validas if t["aprovado"]), "fora": fora,
            "sem_conduta": sum(1 for t in validas if not t.get("conduta")),
            "status": "ok" if validas else "dados insuficientes para retenção"}


def texto_historico(h: dict) -> str:
    if h.get("erro"):
        return h["erro"]
    if h.get("ambiguo"):
        return "Mais de um exercício casa; seja mais específico:\n" + "\n".join(f"  · {x}" for x in h["ambiguo"][:15])
    L = [f"{h['titulo']}: {h['n']} tentativa(s), {h['aprovadas']} aprovada(s)"]
    if not h["suficiente"]:
        L.append(f"  dados insuficientes para tendência (menos de {MIN_AMOSTRAS} tentativas)")
    m = h["melhor"]
    if m:
        L.append(f"  melhor: {m['quando'][:16].replace('T', ' ')} ♩={m['bpm']:g} · desvio {m['desvio_medio_ms']} ms"
                 if m["bpm"] and m["desvio_medio_ms"] is not None else f"  melhor: {m['quando'][:16]}")
    nomes = {"precisao_pct": "notas certas", "desvio_medio_ms": "desvio médio", "bpm_alvo": "♩",
             "assincronia_ms": "assincronia"}
    for t in h["tendencias"]:
        if t["status"] == "dados insuficientes":
            continue
        L.append(f"  {nomes[t['campo']]}: {t['de']} → {t['para']} ({t['status']}; {t['n']} tentativas)")
    for o in h["onde_erra"][:4]:
        lugar = f"c.{o['compasso']}" if o["compasso"] else "?"
        tipo = NOME_ERRO.get(o["tipo"], o["tipo"])
        ctx = o["contexto"] if o["contexto"] and o["contexto"] not in tipo else ""
        L.append(f"  onde: {lugar} {o['mao'] or ''} {tipo}{' (' + ctx + ')' if ctx else ''}"
                 f" — em {o['tentativas']} de {o['de']} tentativas")
    rt = h.get("retencao")
    if rt:
        if rt["validas"]:
            L.append(f"  retenção (D5 a frio): {rt['aprovadas']}/{rt['validas']} aprovada(s)"
                     + (f" ({rt['sem_conduta']} sem conduta informada)" if rt["sem_conduta"] else ""))
        else:
            L.append("  retenção (D5): dados insuficientes para retenção")
        for f in rt["fora"]:
            L.append(f"  não conta como D5: {f['quando'][:16].replace('T', ' ')} — {f['motivo']}")
    L.append("  últimas: " + " ".join(("✓" if t["aprovado"] else "✗") + (f"{t['bpm']:g}" if t["bpm"] else "")
                                      for t in h["tentativas"]))
    return "\n".join(L)


def _dias(con, n_aulas):
    return [r[0] for r in con.execute("SELECT DISTINCT data FROM execucao WHERE valida=1 AND data IS NOT NULL "
                                      "ORDER BY data DESC LIMIT ?", (n_aulas,))][::-1]


def perfil_erros(con, aulas=6) -> dict:
    dias = _dias(con, aulas)
    achados, insuf = [], []
    if not dias:
        return {"dias": [], "achados": [], "insuficientes": ["sem execuções válidas"]}
    q = ",".join("?" * len(dias))

    def recorrente(nome, por_dia, cond, desc):
        """por_dia: {dia: valor}; conta dias que cumprem cond. < MIN_AMOSTRAS dias com dado → insuficiente."""
        com = {d: v for d, v in por_dia.items() if v is not None}
        if len(com) < MIN_AMOSTRAS:
            insuf.append(f"{nome} ({len(com)} dia(s) com dado)")
            return
        k = [d for d, v in com.items() if cond(v)]
        if len(k) >= max(2, (len(com) + 1) // 2):
            achados.append({"item": nome, "dias": len(k), "de": len(com),
                            "texto": desc(_med([com[d] for d in k])) + f" em {len(k)} das últimas {len(com)} aulas",
                            "valor": _med([com[d] for d in k])})

    # atraso por mão e contexto (desvio com sinal vs clique; já sem latência)
    grupos = defaultdict(lambda: defaultdict(list))
    for r in con.execute(f"SELECT x.data, n.mao, COALESCE(n.contexto, 'demais notas') ctx, "
                         f"COALESCE(n.vs_metronomo_ms, n.desvio_ms) d FROM nota n JOIN execucao x ON x.id=n.execucao_id "
                         f"WHERE x.valida=1 AND x.data IN ({q}) AND n.status='ok' AND n.mao IS NOT NULL", dias):
        if r["d"] is not None:
            grupos[(r["mao"], r["ctx"])][r["data"]].append(r["d"])
    for (mao, ctx), pd in sorted(grupos.items()):
        med = {d: _med(v) for d, v in pd.items()}
        recorrente(f"tempo {mao} · {ctx}", med, lambda v: v > LIM_ATRASO_MS,
                   lambda v, m=mao, c=ctx: f"{m} atrasa ~{v:g} ms ({c})")
        recorrente(f"adianta {mao} · {ctx}", med, lambda v: v < -LIM_ATRASO_MS,
                   lambda v, m=mao, c=ctx: f"{m} adianta ~{-v:g} ms ({c})")
    # mãos juntas
    pd = defaultdict(list)
    for r in con.execute(f"SELECT data, assincronia_ms, md_menos_me_ms FROM execucao WHERE valida=1 AND data IN ({q}) "
                         f"AND assincronia_ms IS NOT NULL", dias):
        pd[r["data"]].append((r["assincronia_ms"], r["md_menos_me_ms"]))
    med = {d: _med([a for a, _ in v]) for d, v in pd.items()}
    sinal = _med([s for v in pd.values() for _, s in v])
    quem = "ME" if (sinal or 0) < 0 else "MD"
    recorrente("mãos juntas", med, lambda v: v > LIM_ASSINC_MS,
               lambda v: f"mãos juntas desencontradas ~{v:g} ms ({quem} atrasa)")
    # andamento ao longo da execução
    pd = defaultdict(list)
    for r in con.execute(f"SELECT data, deriva_pct FROM execucao WHERE valida=1 AND data IN ({q}) AND deriva_pct IS NOT NULL", dias):
        pd[r["data"]].append(r["deriva_pct"])
    med = {d: _med(v) for d, v in pd.items()}
    recorrente("acelera", med, lambda v: v >= LIM_DERIVA_PCT, lambda v: f"acelera ao longo do exercício (+{v:g}%)")
    recorrente("desacelera", med, lambda v: v <= -LIM_DERIVA_PCT, lambda v: f"desacelera ao longo do exercício ({v:g}%)")
    # volume
    pd = defaultdict(list)
    for r in con.execute(f"SELECT data, vel_cv_pct FROM execucao WHERE valida=1 AND data IN ({q}) AND vel_cv_pct IS NOT NULL", dias):
        pd[r["data"]].append(r["vel_cv_pct"])
    recorrente("volume", {d: _med(v) for d, v in pd.items()}, lambda v: v > LIM_CV_PCT,
               lambda v: f"volume irregular (CV ~{v:g}%)")
    # hesitações e notas que mais erra (contagem, sem limite inventado: só o que se repete em dias diferentes)
    hes = Counter(r[0] for r in con.execute(f"SELECT DISTINCT x.data, e.execucao_id FROM erro e JOIN execucao x "
                                            f"ON x.id=e.execucao_id WHERE e.tipo='hesitacao' AND x.data IN ({q})", dias))
    ex_dia = Counter(r[0] for r in con.execute(f"SELECT data FROM execucao WHERE valida=1 AND data IN ({q}) "
                                               f"AND esperadas IS NOT NULL", dias))
    recorrente("hesitações", {d: (100 * hes.get(d, 0) / ex_dia[d]) for d in ex_dia}, lambda v: v > 0,
               lambda v: f"para (hesitação) em ~{v:g}% das execuções")
    notas = defaultdict(set)
    for r in con.execute(f"SELECT x.data, e.esperada, e.mao FROM erro e JOIN execucao x ON x.id=e.execucao_id "
                         f"WHERE e.tipo IN ('errada','faltou','resposta') AND x.data IN ({q}) AND e.esperada IS NOT NULL", dias):
        notas[(r["esperada"], r["mao"])].add(r["data"])
    repetidas = sorted(((len(ds), n, m) for (n, m), ds in notas.items() if len(ds) >= 2), reverse=True)[:5]
    for k, n, m in repetidas:
        achados.append({"item": f"nota {n}", "dias": k, "de": len(dias),
                        "texto": f"erra {n}{' (' + m + ')' if m else ''} em {k} das últimas {len(dias)} aulas"})
    achados.sort(key=lambda a: (-a["dias"] / max(1, a["de"]), -a["dias"]))
    return {"dias": dias, "achados": achados, "insuficientes": insuf}


def texto_perfil(p: dict) -> str:
    if not p["dias"]:
        return "Perfil de erros: dados insuficientes (nenhuma execução válida ainda)."
    L = [f"Perfil de erros — {len(p['dias'])} aula(s) com execuções ({p['dias'][0]} a {p['dias'][-1]}):"]
    if len(p["dias"]) < MIN_AMOSTRAS:
        L.append(f"  dados insuficientes: menos de {MIN_AMOSTRAS} aulas — nada aqui é tendência ainda.")
    for a in p["achados"][:8]:
        L.append(f"  · {a['texto']}")
    if not p["achados"] and len(p["dias"]) >= MIN_AMOSTRAS:
        L.append("  nenhum problema se repete na maioria das aulas.")
    return "\n".join(L)


def aulas(con, n=5) -> list[dict]:
    out = []
    for d in _dias(con, n)[::-1]:
        r = con.execute("SELECT COUNT(*) n, SUM(aprovado) ap, GROUP_CONCAT(DISTINCT exercicio) ex FROM execucao "
                        "WHERE valida=1 AND data=?", (d,)).fetchone()
        res = None
        try:
            res = con.execute("SELECT arquivo, tags FROM resumo_aula WHERE data=? ORDER BY arquivo DESC LIMIT 1",
                              (d,)).fetchone()
        except Exception:
            pass
        out.append({"data": d, "execucoes": r["n"], "aprovadas": r["ap"] or 0,
                    "exercicios": (r["ex"] or "").split(",")[:6],
                    "resumo": dict(res) if res else None})
    return out


def texto_aulas(lista) -> str:
    if not lista:
        return "Nenhuma aula com execuções válidas ainda."
    L = []
    for a in lista:
        L.append(f"{a['data']}: {a['execucoes']} execuções, {a['aprovadas']} aprovadas"
                 + (f" · resumo {a['resumo']['arquivo']} {a['resumo']['tags']}" if a["resumo"] else ""))
        for e in a["exercicios"][:4]:
            L.append(f"   · {e}")
    return "\n".join(L)
