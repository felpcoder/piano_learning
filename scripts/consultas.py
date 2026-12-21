# -*- coding: utf-8 -*-
"""Consultas à memória (memoria.db): histórico de um exercício/habilidade, perfil de erros, aulas.

Regras: só execuções válidas; menos de MIN_AMOSTRAS → "dados insuficientes" (nunca vira tendência);
os limites usados para dizer "atrasa", "irregular" etc. são os mesmos com que o avaliador escreve as
observações (não há critério novo aqui): deriva ≥ 6%, passagem do polegar > 40 ms, CV > 20%, assincronia > 30 ms.

Padrões de comportamento (atravessam exercícios; só números já gravados):
- 1ª rodada pior: em cada bloco (mesma sessão/etapa e mesmo exercício, 2+ rodadas), a 1ª contra a mediana das
  outras — desvio vs clique mais de LIM_PIOR_MS acima, ou reprovada com a maioria das outras aprovada;
- entra adiantado/correndo: ♩ do início ≥ 6% acima do alvo (a deriva do avaliador) ou os primeiros ataques
  em média > 40 ms antes do clique; separa a 1ª rodada das seguintes;
- nota longa segurada demais (duração "longa" do avaliador) com a nota seguinte da mesma mão faltando;
- notas erradas que se concentram num exercício viram uma linha só.
Aquecimento (`conduta: aquecimento`) fica fora, salvo no "entra adiantado" (contado e marcado à parte).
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
LIM_PIOR_MS = 10            # 1ª rodada "pior": desvio mais de 10 ms acima da mediana das outras (2,5× a margem do comparar)
PRIMEIROS_ATAQUES = 4       # "entra adiantado": média vs clique das primeiras notas certas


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


def _curto(ex):
    """Nome curto do exercício (os dois primeiros pedaços do título): "Escala de Sol maior — mão esquerda"."""
    partes = [p for p in (ex or "?").split(" — ") if p]
    return " — ".join(partes[:2])


def _num(v):
    return f"{v:g}".replace(".", ",") if isinstance(v, (int, float)) else "?"


def _nome_nota(nome):
    """Nome em português (as gravações de "Só notas" guardam A2; as de partitura, Lá2)."""
    try:
        from teoria import ler_nota
        return ler_nota(nome).pt()
    except Exception:
        return nome


def _altura_nome(nome):
    try:
        from teoria import ler_nota
        return ler_nota(nome).midi
    except Exception:
        return 999


def _blocos(con, dias):
    """{(dia, sessão, etapa, exercício): [execuções em ordem]} — sem sessão (terminal): o exercício no dia."""
    q = ",".join("?" * len(dias))
    out = defaultdict(list)
    for r in con.execute(f"SELECT id, data, quando, sessao_id, etapa, exercicio, conduta, aprovado, bpm_alvo, "
                         f"bpm_inicio, bpm_real, COALESCE(metronomo_desvio_medio_ms, desvio_medio_ms) desvio, "
                         f"metronomo_desvio_medio_ms clique FROM execucao WHERE valida=1 AND data IN ({q}) "
                         f"ORDER BY quando, arquivo", dias):
        out[(r["data"], r["sessao_id"], r["etapa"], r["exercicio"])].append(dict(r))
    return out


def _por_aula(por_dia, dias):
    """{dia: (positivo, com_dado)} → (k dias positivos, n dias com dado)."""
    com = [d for d in dias if por_dia.get(d, (False, False))[1]]
    return sum(1 for d in com if por_dia[d][0]), len(com)


def _recorrencia(k, n):
    if n < MIN_AMOSTRAS:
        return f"dados insuficientes nas outras aulas ({n} aula(s) com dado)"
    return f"em {k} das últimas {n} aulas"


def _padrao_primeira_rodada(blocos, dias, insuf):
    por_dia, ult = {}, None
    for d in dias:
        bs = []
        for (dia, *_), rs in blocos.items():
            if dia != d or len(rs) < 2 or rs[0]["conduta"] == "aquecimento" or rs[0]["desvio"] is None:
                continue
            outras = [r for r in rs[1:] if r["desvio"] is not None]
            if not outras:
                continue
            med = _med([r["desvio"] for r in outras])
            ap = [bool(r["aprovado"]) for r in outras]
            pior = (rs[0]["desvio"] - med > LIM_PIOR_MS
                    or (not rs[0]["aprovado"] and sum(ap) * 2 >= len(ap) and any(ap)))
            bs.append({"exercicio": rs[0]["exercicio"], "primeira": rs[0]["desvio"], "outras": med, "pior": pior,
                       "rodadas": len(rs)})
        np_ = sum(b["pior"] for b in bs)
        por_dia[d] = (bool(bs) and np_ * 2 >= len(bs), bool(bs))
        if d == dias[-1]:
            ult = bs
    if not ult:
        insuf.append("1ª rodada × seguintes (nenhum bloco com 2+ rodadas na última aula)")
        return None
    if len(ult) < MIN_AMOSTRAS:
        insuf.append(f"1ª rodada × seguintes ({len(ult)} bloco(s) na última aula)")
        return None
    k, n = _por_aula(por_dia, dias)
    np_ = sum(b["pior"] for b in ult)
    if np_ * 2 < len(ult) and not (n >= MIN_AMOSTRAS and k >= max(2, (n + 1) // 2)):
        return None
    a, b = _med([x["primeira"] for x in ult]), _med([x["outras"] for x in ult])
    pior = max(ult, key=lambda x: x["primeira"] - x["outras"])
    return {"item": "1ª rodada pior", "blocos": len(ult), "piores": np_, "desvio_primeira_ms": a,
            "desvio_seguintes_ms": b, "dias": k, "de": n, "dia": dias[-1],
            "exemplo": {"exercicio": pior["exercicio"], "primeira_ms": pior["primeira"], "seguintes_ms": pior["outras"]},
            "blocos_detalhe": ult,
            "texto": f"1ª rodada pior que as seguintes em {np_} de {len(ult)} blocos na última aula (desvio mediano "
                     f"{_num(a)} × {_num(b)} ms; ex.: {_curto(pior['exercicio'])} {_num(pior['primeira'])} × "
                     f"{_num(pior['outras'])} ms); {_recorrencia(k, n)}"}


def _primeiros_ataques(con, ids):
    """{execução: média vs clique (ms, com sinal) das primeiras notas certas}."""
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    por = defaultdict(list)
    for r in con.execute(f"SELECT execucao_id, vs_metronomo_ms v FROM nota WHERE execucao_id IN ({q}) AND status='ok' "
                         f"AND vs_metronomo_ms IS NOT NULL ORDER BY execucao_id, i", ids):
        if len(por[r["execucao_id"]]) < PRIMEIROS_ATAQUES:
            por[r["execucao_id"]].append(r["v"])
    return {k: round(sum(v) / len(v), 1) for k, v in por.items() if v}


def _padrao_adiantado(con, blocos, dias, insuf):
    execs = [(rs, k, r) for rs in blocos.values() for k, r in enumerate(rs) if r["clique"] is not None]
    ataque = _primeiros_ataques(con, [r["id"] for _, _, r in execs])
    por_dia, ult = {}, None
    for d in dias:
        c = {"n1": 0, "a1": 0, "n2": 0, "a2": 0, "aq": 0, "ex": []}
        for rs, k, r in execs:
            if r["data"] != d:
                continue
            at = ataque.get(r["id"])
            ini = r["bpm_inicio"] or r["bpm_real"]         # sem a deriva (poucas notas no tempo): o ♩ real
            rapido = bool(ini and r["bpm_alvo"] and ini >= r["bpm_alvo"] * (1 + LIM_DERIVA_PCT / 100))
            cedo = at is not None and at < -LIM_ATRASO_MS
            sim = rapido or cedo
            c["n1" if k == 0 else "n2"] += 1
            if sim:
                c["a1" if k == 0 else "a2"] += 1
                if r["conduta"] == "aquecimento":
                    c["aq"] += 1
                if k == 0:
                    c["ex"].append({"exercicio": r["exercicio"], "bpm_inicio": ini if rapido else None,
                                    "bpm_alvo": r["bpm_alvo"], "primeiros_ms": at if cedo else None,
                                    "aquecimento": r["conduta"] == "aquecimento"})
        por_dia[d] = (c["n1"] > 0 and c["a1"] * 2 >= c["n1"], c["n1"] > 0)
        if d == dias[-1]:
            ult = c
    if not ult or ult["n1"] < MIN_AMOSTRAS:
        insuf.append(f"entra adiantado ({ult['n1'] if ult else 0} bloco(s) com clique na última aula)")
        return None
    k, n = _por_aula(por_dia, dias)
    if ult["a1"] * 2 < ult["n1"] and not (n >= MIN_AMOSTRAS and k >= max(2, (n + 1) // 2)):
        return None
    t1 = ult["a1"] / ult["n1"]
    t2 = ult["a2"] / ult["n2"] if ult["n2"] else None
    if t2 is not None and t2 >= 0.5:
        quando = "sempre (também nas seguintes)"
    elif t2 is None or t2 <= t1 / 2:
        quando = "só na 1ª rodada"
    else:
        quando = "na 1ª rodada e às vezes nas seguintes"
    exs = sorted(ult["ex"], key=lambda e: -(abs(e["primeiros_ms"] or 0) + 10 * ((e["bpm_inicio"] or 0) -
                                                                              (e["bpm_alvo"] or 0))))[:2]

    def ex_txt(e):
        p = []
        if e["bpm_inicio"]:
            p.append(f"♩{_num(e['bpm_inicio'])} com o clique a {_num(e['bpm_alvo'])}")
        if e["primeiros_ms"] is not None:
            p.append(f"1ºs ataques {_num(e['primeiros_ms'])} ms")
        return f"{_curto(e['exercicio'])}{' (aquecimento)' if e['aquecimento'] else ''}: " + ", ".join(p)
    seg = f"; nas seguintes, {ult['a2']} de {ult['n2']}" if ult["n2"] else ""
    aq = f" ({ult['aq']} de aquecimento)" if ult["aq"] else ""
    return {"item": "entra adiantado", "primeiras": ult["n1"], "adiantadas": ult["a1"], "seguintes": ult["n2"],
            "seguintes_adiantadas": ult["a2"], "aquecimento": ult["aq"], "quando": quando, "dias": k, "de": n,
            "dia": dias[-1], "exemplos": exs,
            "texto": f"entra adiantado/correndo {quando}: 1ª rodada em {ult['a1']} de {ult['n1']} blocos na última "
                     f"aula{aq}{seg} (ex.: {'; '.join(ex_txt(e) for e in exs)}); {_recorrencia(k, n)}"}


def _padrao_longa_engole(con, dias, insuf):
    q = ",".join("?" * len(dias))
    por_dia, exemplo, total, com_dado = {}, None, 0, set()
    atual, ant = None, None
    for r in con.execute(f"SELECT x.data, x.exercicio, n.execucao_id e, n.mao, n.i, n.compasso, n.tempo, n.status, "
                         f"n.duracao, n.valor_b, n.dur_tocada_b FROM nota n JOIN execucao x ON x.id=n.execucao_id "
                         f"WHERE x.valida=1 AND x.data IN ({q}) AND COALESCE(x.conduta, '') != 'aquecimento' "
                         f"ORDER BY n.execucao_id, n.mao, n.i", dias):
        if r["duracao"] is not None:
            com_dado.add(r["data"])
        chave = (r["e"], r["mao"])
        if chave != atual:
            atual, ant = chave, None
        if ant is not None and ant["duracao"] == "longa" and r["status"] == "faltou":
            total += 1
            por_dia.setdefault(r["data"], set()).add(r["e"])
            if exemplo is None or (ant["dur_tocada_b"] or 0) - (ant["valor_b"] or 0) > \
                    (exemplo["segurou_b"] or 0) - (exemplo["valor_b"] or 0):
                exemplo = {"exercicio": ant["exercicio"], "compasso": ant["compasso"], "tempo": ant["tempo"],
                           "mao": ant["mao"], "valor_b": ant["valor_b"], "segurou_b": ant["dur_tocada_b"],
                           "dia": ant["data"]}
        ant = r
    n = len([d for d in dias if d in com_dado])
    k = len(por_dia)
    if n < MIN_AMOSTRAS:
        insuf.append(f"nota longa engolindo a seguinte ({n} aula(s) com duração medida)")
        return None
    if k < 2:
        return None
    e = exemplo
    lugar = f"c.{e['compasso']} t.{_num(e['tempo'])} {e['mao'] or ''}".strip()
    return {"item": "nota longa engole a seguinte", "vezes": total,
            "execucoes": sum(len(v) for v in por_dia.values()), "dias": k, "de": n, "exemplo": e,
            "texto": f"segura a nota longa demais e a seguinte falta: {total} vez(es), em {k} das últimas {n} aulas "
                     f"(ex.: {_curto(e['exercicio'])} {lugar}: segurou {_num(e['segurou_b'])} t de "
                     f"{_num(e['valor_b'])} t)"}


def perfil_erros(con, aulas=6) -> dict:
    dias = _dias(con, aulas)
    achados, insuf = [], []
    if not dias:
        return {"dias": [], "achados": [], "padroes": [], "insuficientes": ["sem execuções válidas"]}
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
    onde = defaultdict(list)                     # (nota, mão) → [(exercício, contexto, dia)]
    for r in con.execute(f"SELECT x.data, x.exercicio, e.esperada, e.mao, e.contexto FROM erro e JOIN execucao x "
                         f"ON x.id=e.execucao_id WHERE e.tipo IN ('errada','faltou','resposta') AND x.data IN ({q}) "
                         f"AND e.esperada IS NOT NULL AND COALESCE(x.conduta, '') != 'aquecimento'", dias):
        n = _nome_nota(r["esperada"])
        notas[(n, r["mao"])].add(r["data"])
        onde[(n, r["mao"])].append((r["exercicio"], r["contexto"], r["data"]))
    repetidas = {(n, m): ds for (n, m), ds in notas.items() if len(ds) >= 2}
    # muitas notas do mesmo exercício (ex.: a escala de Sol ME inteira) = um problema do exercício, não de cada nota
    por_ex = defaultdict(set)
    for (n, m) in repetidas:
        if n == "x":
            continue
        for ex, _, _ in onde[(n, m)]:
            por_ex[(ex, m)].add(n)
    agrupadas = set()
    for (ex, m), ns in sorted(por_ex.items(), key=lambda a: -len(a[1])):
        livres = [n for n in ns if (n, m) not in agrupadas]
        if len(livres) < 3:
            continue
        ocorr = [(c, d) for n in livres for e2, c, d in onde[(n, m)] if e2 == ex]
        k = len({d for _, d in ocorr})
        if k < 2:                                # num dia só não é padrão: as notas seguem soltas
            continue
        ctx = Counter(c for c, _ in ocorr if c).most_common(1)
        sobre = f", sobretudo na {ctx[0][0]}" if ctx and ctx[0][1] * 2 >= len(ocorr) else ""
        agrupadas |= {(n, m) for n in livres}
        livres = sorted(livres, key=_altura_nome)
        lista = ", ".join(livres[:6]) + (" …" if len(livres) > 6 else "")
        achados.append({"item": f"exercício {ex}", "dias": k, "de": len(dias), "notas": livres,
                        "texto": f"{_curto(ex)}{' (' + m + ')' if m and m not in _curto(ex) else ''}: "
                                 f"{len(livres)} notas diferentes erradas ({lista}){sobre}, "
                                 f"em {k} das últimas {len(dias)} aulas"})
    soltas = sorted(((len(ds), n, m) for (n, m), ds in repetidas.items() if (n, m) not in agrupadas), reverse=True)
    for k, n, m in soltas[:5]:
        if n == "x":                             # ritmo: "x" é qualquer tecla — o erro é de lugar, não de nota
            achados.append({"item": "ritmo x", "dias": k, "de": len(dias),
                            "texto": f"leitura rítmica: nota faltando ou fora do lugar em {k} das últimas "
                                     f"{len(dias)} aulas"})
            continue
        achados.append({"item": f"nota {n}", "dias": k, "de": len(dias),
                        "texto": f"erra {n}{' (' + m + ')' if m else ''} em {k} das últimas {len(dias)} aulas"})
    achados.sort(key=lambda a: (-a["dias"] / max(1, a["de"]), -a["dias"]))
    blocos = _blocos(con, dias)
    padroes = [p for p in (_padrao_primeira_rodada(blocos, dias, insuf), _padrao_adiantado(con, blocos, dias, insuf),
                           _padrao_longa_engole(con, dias, insuf)) if p]
    return {"dias": dias, "padroes": padroes, "achados": achados, "insuficientes": insuf}


def texto_perfil(p: dict) -> str:
    if not p["dias"]:
        return "Perfil de erros: dados insuficientes (nenhuma execução válida ainda)."
    L = [f"Perfil de erros — {len(p['dias'])} aula(s) com execuções ({p['dias'][0]} a {p['dias'][-1]}):"]
    if len(p["dias"]) < MIN_AMOSTRAS:
        L.append(f"  dados insuficientes: menos de {MIN_AMOSTRAS} aulas — nada aqui é tendência ainda.")
    for a in p.get("padroes") or []:
        L.append(f"  ▸ {a['texto']}")
    for a in p["achados"][:max(3, 8 - len(p.get("padroes") or []))]:
        L.append(f"  · {a['texto']}")
    if not p["achados"] and not p.get("padroes") and len(p["dias"]) >= MIN_AMOSTRAS:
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
