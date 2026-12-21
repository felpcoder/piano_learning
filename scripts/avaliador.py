# -*- coding: utf-8 -*-
"""Avaliador: compara o que foi tocado (eventos MIDI) com o exercício esperado.

Puro Python (roda no Windows e no WSL). Usado pelos exercícios ao vivo e pelo
comando `./piano avaliar`.

Como funciona
1. Extrai as notas tocadas (início, fim, velocidade, pedal) dos eventos MIDI.
2. Separa por mão (quando o exercício tem MD e ME sem sobreposição de registro).
3. Alinha esperado × tocado (Needleman-Wunsch): por altura nos exercícios de notas,
   por tempo nos exercícios de ritmo. Resultado: certas, erradas, faltando, extras.
4. Ajusta uma grade de pulso às notas certas (mínimos quadrados, com um deslocamento
   novo a cada hesitação). Daí saem o BPM real, o desvio de cada nota (ms) e as hesitações.
   Com metrônomo do script, mede também o desvio em relação ao clique (descontando a latência).
5. Mede dinâmica (velocity), articulação (legato/staccato pela duração), sincronia das
   mãos, simultaneidade dos acordes e possíveis problemas de dedilhado (passagens do polegar).
6. Confere os critérios do exercício e gera observações curtas.
"""
from __future__ import annotations

import statistics as st

from teoria import DINAMICAS, ler_nota, localizar, nome_duracao, nome_pt

JANELAS_MS = {"perfeito": 40, "bom": 80, "ok": 120}
# As janelas também encolhem com o andamento: no máximo esta fração do intervalo até a nota vizinha (colcheia a
# ♩=120 = 250 ms → "bom" até 37 ms), nunca abaixo do piso (abaixo de ~25 ms o ouvido não separa).
FRACAO_IOI = {"perfeito": 0.08, "bom": 0.15, "ok": 0.25}
PISO_MS = {"perfeito": 25, "bom": 35, "ok": 50}
# "Lugar" de cada nota, com clique: uma tocada só é aquela nota se cair a menos de metade do intervalo até a
# nota vizinha da mesma mão (semínimas ±½ tempo, colcheias ±¼). Mais longe = nota certa FORA DO LUGAR (erro).
LUGAR_MAX_B = 0.5
FORA_DO_LUGAR_MAX_B = 2.0     # até onde procurar a tocada de uma nota fora do lugar (ritmo: 1 tempo)

CRITERIOS_PADRAO = {
    "escala": {"erros_max": 0, "desvio_medio_max_ms": 50, "desvio_max_ms": 120, "hesitacoes_max": 0,
               "bpm_tolerancia_pct": 6, "duracao_min_pct": 85},
    "acordes": {"erros_max": 0, "desvio_medio_max_ms": 60, "hesitacoes_max": 0, "espalhamento_max_ms": 40,
                "bpm_tolerancia_pct": 8, "duracao_min_pct": 85},
    "peca": {"precisao_min_pct": 95, "extras_max": 0, "desvio_medio_max_ms": 60, "hesitacoes_max": 0,
             "bpm_tolerancia_pct": 8, "duracao_min_pct": 85},
    "tecnica": {"erros_max": 0, "desvio_medio_max_ms": 50, "hesitacoes_max": 0, "bpm_tolerancia_pct": 6,
                "duracao_min_pct": 85},
    "ritmo": {"faltas_max": 0, "extras_max": 0, "pct_bom_min": 85, "duracao_min_pct": 85},
    "leitura": {"duracao_min_pct": 85},
}

# Todos os critérios que algum avaliador sabe medir (os de leitura de notas e teoria no fim).
CRITERIOS_CONHECIDOS = (
    "precisao_min_pct", "erros_max", "faltas_max", "extras_max", "desvio_medio_max_ms", "desvio_max_ms",
    "metronomo_desvio_medio_max_ms", "bpm_tolerancia_pct", "bpm_min", "hesitacoes_max", "vel_cv_max_pct",
    "assincronia_media_max_ms", "espalhamento_max_ms", "pct_bom_min", "legato_min_pct", "staccato_min_pct",
    "duracao_min_pct", "dinamica_ok", "equilibrio_ok", "acerto_min_pct", "tempo_medio_max_s")


def mesclar_criterios(base, *extras, tirados=None):
    """Junta critérios: cada dicionário de `extras` vence os anteriores. `null` (None) TIRA o critério — o herdado
    da habilidade, o do exercício ou o padrão — e o resultado não tem a chave; `null` numa chave que não estava lá
    não faz nada. Critério desconhecido = ValueError. `tirados` (lista) recebe as chaves tiradas, para quem
    completa com os padrões depois (avaliador, teoria) não as pôr de volta."""
    out = dict(base or {})
    for extra in extras:
        if not extra:
            continue
        if not isinstance(extra, dict):
            raise ValueError(f"critérios precisam ser um objeto {{nome: valor}} (veio: {extra!r})")
        for k, v in extra.items():
            if k not in CRITERIOS_CONHECIDOS:
                raise ValueError(f"critério desconhecido: {k} (use {', '.join(CRITERIOS_CONHECIDOS)})")
            if v is None:
                out.pop(k, None)
                if tirados is not None and k not in tirados:
                    tirados.append(k)
            else:
                out[k] = v
                if tirados is not None and k in tirados:
                    tirados.remove(k)
    return out

# Duração de cada nota (em tempos, no ♩ real do aluno). Pode soltar até min(40% do valor, ½ tempo) antes
# (mínima ≥ 1,5 tempo; semibreve ≥ 3,5; semínima ≥ 0,6) e segurar até min(35% do valor, ¼ de tempo) depois.
# Staccato e notas com pedal ficam fora; legato só é cobrado do lado "curta" (encavalar é da articulação);
# nota ainda presa quando a gravação acabou não é cobrada do lado "longa".
DURACAO_CEDO, DURACAO_CEDO_MAX_B = 0.40, 0.5
DURACAO_TARDE, DURACAO_TARDE_MAX_B = 0.35, 0.25
DURACAO_LONGA_MAX_S, DURACAO_LONGA_FRAC = 0.35, 0.15   # mínima ou mais: silêncio antes da próxima até
# max(0,35 s, 15% do valor) — e nunca mais que ½ tempo (mínima a ♩=60 solta ½ tempo antes já se ouve)


def julgar_duracao(valor_b, tocada_b, art=None, pedal=False, presa=False, spb=None):
    """'ok' | 'curta' | 'longa' | None (não se mede: staccato; `pedal`=True = sem medida).
    Com pedal o avaliador mede a duração que SOA (até soltar a tecla ou o pedal) e passa presa=True (não cobra
    "longa": segurar com pedal é do pedal). `spb` (s por tempo) liga o teto em segundos das notas longas."""
    if art == "st" or pedal or not valor_b:
        return None
    cedo = min(DURACAO_CEDO * valor_b, DURACAO_CEDO_MAX_B)
    if spb and valor_b >= 2 - 1e-6:
        cedo = min(cedo, max(DURACAO_LONGA_MAX_S / spb, DURACAO_LONGA_FRAC * valor_b))
    if tocada_b < valor_b - cedo:
        return "curta"
    if art != "leg" and not presa and tocada_b > valor_b + min(DURACAO_TARDE * valor_b, DURACAO_TARDE_MAX_B):
        return "longa"
    return "ok"


# ----------------------------------------------------------------- utilidades
def _media(x):
    return sum(x) / len(x) if x else None


def _r(x, n=1):
    return None if x is None else round(x, n)


def _stats(valores):
    if not valores:
        return None
    ab = [abs(v) for v in valores]
    n = len(valores)
    return {
        "n": n,
        "medio_abs": _r(_media(ab)),
        "max_abs": _r(max(ab)),
        "dp": _r(st.pstdev(valores)) if n > 1 else 0.0,
        "media_com_sinal": _r(_media(valores)),
        "pct_ate_40ms": _r(100 * sum(a <= 40 for a in ab) / n),
        "pct_ate_80ms": _r(100 * sum(a <= 80 for a in ab) / n),
        "pct_ate_120ms": _r(100 * sum(a <= 120 for a in ab) / n),
    }


def _nome(n):
    if n.get("nome"):
        try:
            return ler_nota(n["nome"]).pt()
        except ValueError:
            pass
    return nome_pt(n["p"]) if n.get("p") is not None else "x"


def _bemol(n):
    return bool(n.get("nome")) and "b" in n["nome"][1:]


def janelas_ms(ioi_ms=None):
    """Limites (ms) de perfeito/bom/ok para uma nota cujo intervalo até a vizinha é `ioi_ms`."""
    if not ioi_ms:
        return dict(JANELAS_MS)
    return {k: round(max(PISO_MS[k], min(v, FRACAO_IOI[k] * ioi_ms)), 1) for k, v in JANELAS_MS.items()}


def classificar_ms(dev, ioi_ms=None):
    a = abs(dev)
    for nome, lim in janelas_ms(ioi_ms).items():
        if a <= lim:
            return nome
    return "fora"


def intervalos_b(esp):
    """Para cada nota esperada: o intervalo (tempos) até o ataque vizinho mais próximo da mesma mão."""
    por_mao = {}
    for n in esp:
        por_mao.setdefault(n.get("mao"), set()).add(round(n["b"], 6))
    ord_ = {m: sorted(v) for m, v in por_mao.items()}
    out = []
    for n in esp:
        bs, b = ord_[n.get("mao")], round(n["b"], 6)
        k = bs.index(b)
        viz = [b - bs[k - 1]] if k else []
        viz += [bs[k + 1] - b] if k + 1 < len(bs) else []
        out.append(min(viz) if viz else (n.get("d") or 1.0))
    return out


# ----------------------------------------------------------------- notas tocadas
def extrair_notas(eventos):
    """Eventos {t, tipo: on|off|cc, nota, vel, cc, valor, canal} → notas {p, t, vel, off, pedal}."""
    evs = sorted(eventos, key=lambda e: e["t"])
    notas, ativos = [], {}
    pedal, ini, trechos = False, None, []
    t_fim = evs[-1]["t"] if evs else 0.0
    for e in evs:
        if e.get("canal") == 9:      # canal 10 = cliques do metrônomo enviados ao piano
            continue
        tp = e["tipo"]
        if tp == "on":
            if e["nota"] in ativos:
                notas[ativos[e["nota"]]]["off"] = e["t"]
            ativos[e["nota"]] = len(notas)
            notas.append({"p": e["nota"], "t": e["t"], "vel": e.get("vel", 64), "off": None})
        elif tp == "off":
            i = ativos.pop(e["nota"], None)
            if i is not None:
                notas[i]["off"] = e["t"]
        elif tp == "cc" and e.get("cc") == 64:
            baixo = e.get("valor", 0) >= 64
            if baixo and not pedal:
                pedal, ini = True, e["t"]
            elif not baixo and pedal:
                pedal = False
                trechos.append((ini, e["t"]))
    pedal_no_fim = pedal
    if pedal:
        trechos.append((ini, t_fim))
    for i in ativos.values():
        notas[i]["off"] = max(t_fim, notas[i]["t"])
        notas[i]["presa"] = True             # ainda segurada quando a gravação acabou
    for n in notas:
        n["pedal"] = any(a < n["off"] and b > n["t"] for a, b in trechos)
        # quanto tempo SOA: se o pedal estava abaixado quando a tecla subiu, até o pedal subir
        n["soa"] = max([b for a, b in trechos if a <= n["off"] < b] or [n["off"]])
        if pedal_no_fim and n["pedal"] and n["soa"] >= t_fim:
            n["soando_no_fim"] = True          # pedal ainda abaixado quando a gravação acabou: o fim é desconhecido
    return notas, trechos


# ----------------------------------------------------------------- alinhamento
def _nw(n, m, sc, gap=-1.5):
    S = [[0.0] * (m + 1) for _ in range(n + 1)]
    P = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        S[i][0], P[i][0] = i * gap, 2
    for j in range(1, m + 1):
        S[0][j], P[0][j] = j * gap, 3
    for i in range(1, n + 1):
        Si, Sp, Pi = S[i], S[i - 1], P[i]
        for j in range(1, m + 1):
            best, p = Sp[j] + gap, 2
            v = Si[j - 1] + gap
            if v > best:
                best, p = v, 3
            s = sc(i - 1, j - 1)
            if s is not None:
                v = Sp[j - 1] + s
                if v >= best:
                    best, p = v, 1
            Si[j], Pi[j] = best, p
    pares, i, j = [], n, m
    while i > 0 or j > 0:
        p = P[i][j] if (i > 0 and j > 0) else (2 if i > 0 else 3)
        if p == 1:
            pares.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif p == 2:
            pares.append((i - 1, None))
            i -= 1
        else:
            pares.append((None, j - 1))
            j -= 1
    return pares[::-1]


def _ordenar_tocadas(idx, toc):
    idx = sorted(idx, key=lambda j: toc[j]["t"])
    grupos, atual = [], []
    for j in idx:
        if atual and toc[j]["t"] - toc[atual[-1]]["t"] > 0.035:
            grupos.append(atual)
            atual = []
        atual.append(j)
    if atual:
        grupos.append(atual)
    return [j for g in grupos for j in sorted(g, key=lambda j: toc[j]["p"])]


def _fluxos(esp, toc, modo, mapa=None):
    """Separa as mãos antes de alinhar (cada mão é comparada sozinha). Se as extensões se tocam (ex.: as duas
    mãos tocam o Dó4), a nota que só uma mão toca vai para ela, e a altura comum vai para a mão que a espera mais
    perto daquele tempo. Sem isso, a ME atrasada invertia a ordem 'ME antes da MD' do mesmo tempo e o
    alinhamento escorregava uma nota (nota certa marcada como errada)."""
    maos = {n.get("mao") for n in esp}
    if modo == "altura" and {"MD", "ME"} <= maos:
        pmd = [n["p"] for n in esp if n.get("mao") == "MD"]
        pme = [n["p"] for n in esp if n.get("mao") == "ME"]
        if max(pme) >= min(pmd) and toc:
            if mapa is None:                      # sem clique: tempo → tempo da partitura, linear no trecho tocado
                t1, t2 = min(x["t"] for x in toc), max(x["t"] for x in toc)
                b1, b2 = min(n["b"] for n in esp), max(n["b"] for n in esp)
                k = (b2 - b1) / (t2 - t1) if t2 > t1 else 0.0

                def mapa(t):
                    return b1 + (t - t1) * k
            sme, smd = set(pme), set(pmd)
            lado = {"ME": [], "MD": []}
            for j, x in enumerate(toc):
                p = x["p"]
                if (p in sme and p not in smd) or (p not in smd and p < min(pmd)):
                    lado["ME"].append(j)
                elif (p in smd and p not in sme) or (p not in sme and p > max(pme)):
                    lado["MD"].append(j)
                else:                             # altura das duas mãos (ou no meio delas)
                    bt = mapa(x["t"])
                    dist = {m: min([abs(n["b"] - bt) for n in esp if n.get("mao") == m and n["p"] == p] or [1e9])
                            for m in ("ME", "MD")}
                    if dist["ME"] == dist["MD"] == 1e9:   # nenhuma mão espera essa altura: pela mais próxima
                        dist = {"ME": abs(p - max(pme)), "MD": abs(p - min(pmd))}
                    lado["ME" if dist["ME"] <= dist["MD"] else "MD"].append(j)
            return [([i for i, n in enumerate(esp) if n.get("mao") == m], lado[m]) for m in ("ME", "MD")]
        if max(pme) < min(pmd):
            corte = (max(pme) + min(pmd)) / 2
            return [([i for i, n in enumerate(esp) if n.get("mao") == "ME"],
                     [j for j, x in enumerate(toc) if x["p"] < corte]),
                    ([i for i, n in enumerate(esp) if n.get("mao") == "MD"],
                     [j for j, x in enumerate(toc) if x["p"] > corte])]
    return [(list(range(len(esp))), list(range(len(toc))))]


def _alinhar(esp, toc, ie, it, modo, mapa, lugar=None):
    """`lugar` (com clique): janela em tempos de cada nota esperada — fora dela a tocada NÃO é aquela nota,
    mesmo com a altura certa (o tempo manda; a altura só desempata dentro do lugar)."""
    ie = sorted(ie, key=lambda i: (esp[i]["b"], esp[i]["p"] or 0))
    it = _ordenar_tocadas(it, toc)
    bt = {j: mapa(toc[j]["t"]) for j in it} if mapa else None

    def sc(a, c):
        e, x = esp[ie[a]], toc[it[c]]
        certo = e["p"] is None or e["p"] == x["p"]
        if lugar is not None and bt is not None and abs(bt[it[c]] - e["b"]) > lugar[ie[a]]:
            return None
        if modo == "ritmo":
            db = abs(bt[it[c]] - e["b"])
            return None if db > 0.5 else 4.0 - 8.0 * db
        s = 4.0 if certo else -1.0
        if bt is not None:
            db = abs(bt[it[c]] - e["b"])
            if not certo and db > 0.5:
                return None
            s -= min(db, 2.0)
        return s

    if modo == "ritmo" and bt is None:
        return [(i, None) for i in ie] + [(None, j) for j in it]
    return [(ie[a] if a is not None else None, it[c] if c is not None else None)
            for a, c in _nw(len(ie), len(it), sc)]


def _alinhar_todos(esp, toc, fluxos, modo, mapa, lugar=None):
    pares = []
    for ie, it in fluxos:
        pares += _alinhar(esp, toc, ie, it, modo, mapa, lugar)
    return pares


def _fora_do_lugar(pares, esp, toc, mapa, modo):
    """Com clique: 'faltou' + 'extra' da mesma altura perto (≤ 2 tempos; ritmo ≤ 1) = a nota foi tocada, mas
    fora do lugar. Devolve {i: j} — a nota continua sem par (é erro), a tocada sai das extras."""
    faltas = sorted((i for i, j in pares if j is None and i is not None), key=lambda i: esp[i]["b"])
    extras = [j for i, j in pares if i is None and j is not None]
    lim = 1.0 if modo == "ritmo" else FORA_DO_LUGAR_MAX_B
    bt = {j: mapa(toc[j]["t"]) for j in extras}
    usados, out = set(), {}
    for i in faltas:
        cand = [j for j in extras if j not in usados and (esp[i]["p"] is None or toc[j]["p"] == esp[i]["p"])
                and abs(bt[j] - esp[i]["b"]) <= lim]
        if cand:
            j = min(cand, key=lambda j: abs(bt[j] - esp[i]["b"]))
            usados.add(j)
            out[i] = j
    return out


def _pelo_pulso(esp, toc, fluxos, modo, mapa_g, spb_alvo):
    """Alinhamento pela altura e pelo pulso próprio (segmentos a cada hesitação), sem a janela do clique."""
    pares = _alinhar_todos(esp, toc, fluxos, modo, mapa_g)
    aj = ajustar_tempo(_pontos(pares, esp, toc, modo), spb_alvo)
    if aj:
        pares = _alinhar_todos(esp, toc, fluxos, modo, aj["mapa"])
        aj = ajustar_tempo(_pontos(pares, esp, toc, modo), spb_alvo) or aj
    return _reparar(pares, esp, toc, aj["mapa"] if aj else mapa_g)


def _custo(pares, fora_de, esp, toc, mapa=None):
    """(erros, −alturas certas) de uma leitura: erradas + faltas (fora do lugar incluídas) + extras.
    Com `mapa`: uma corrida de ≥ 3 notas fora do lugar com o mesmo deslocamento (parou e voltou deslocado)
    custa 1 — é um acontecimento só; nota fora do lugar solta custa 1 cada (só para escolher a leitura)."""
    usados = set(fora_de.values())
    err = sum(1 for i, j in pares if i is not None and j is not None and esp[i]["p"] != toc[j]["p"])
    falt = sum(1 for i, j in pares if i is not None and j is None)
    if mapa is not None and fora_de:
        ds = [mapa(toc[fora_de[i]]["t"]) - esp[i]["b"] for i in sorted(fora_de, key=lambda i: esp[i]["b"])]
        corridas, atual = [], [ds[0]]
        for d in ds[1:]:
            if abs(d - atual[-1]) <= 0.3:
                atual.append(d)
            else:
                corridas.append(atual)
                atual = [d]
        corridas.append(atual)
        falt -= sum(len(c) - 1 for c in corridas if len(c) >= 3)
    ext = sum(1 for i, j in pares if i is None and j is not None and j not in usados)
    ok = sum(1 for i, j in pares if i is not None and j is not None and esp[i]["p"] == toc[j]["p"])
    return (err + falt + ext, -(ok + len(fora_de)))


def _reparar(pares, esp, toc, mapa, janela=0.5, lugar=None):
    """Casa 'faltou' + 'extra' da mesma altura e próximos no tempo (ex.: acorde tocado em outra ordem)."""
    faltas = [i for i, j in pares if j is None and i is not None]
    extras = [j for i, j in pares if i is None and j is not None]
    if not faltas or not extras:
        return pares
    bt = {j: mapa(toc[j]["t"]) for j in extras}
    usados, novos = set(), {}
    for i in sorted(faltas, key=lambda i: esp[i]["b"]):
        cand = [j for j in extras if j not in usados and toc[j]["p"] == esp[i]["p"]
                and abs(bt[j] - esp[i]["b"]) <= (lugar[i] if lugar else janela)]
        if cand:
            j = min(cand, key=lambda j: abs(bt[j] - esp[i]["b"]))
            usados.add(j)
            novos[i] = j
    if not novos:
        return pares
    out = [(i, j) for i, j in pares if not (j is None and i in novos) and not (i is None and j in usados)]
    return out + list(novos.items())


def _pontos(pares, esp, toc, modo):
    return sorted((esp[i]["b"], toc[j]["t"], (i, j)) for i, j in pares
                  if i is not None and j is not None and (modo == "ritmo" or esp[i]["p"] == toc[j]["p"]))


# ----------------------------------------------------------------- ajuste de tempo
def ajustar_tempo(pontos, spb_alvo):
    """Ajusta t = deslocamento_segmento + spb·b. Um segmento novo começa a cada hesitação."""
    if len(pontos) < 2:
        return None
    pts = sorted(pontos)
    razoes = []
    for a, c in zip(pts, pts[1:]):
        if c[0] - a[0] >= 0.2:
            razoes.append((c[1] - a[1]) / (c[0] - a[0]))
    spb0 = st.median(razoes) if razoes else spb_alvo
    spb0 = min(max(spb0, 0.4 * spb_alvo), 2.5 * spb_alvo)
    lim = max(0.75 * spb0, 0.35)
    # Hesitação = parou e SEGUIU deslocado. Uma nota só atrasada, com a seguinte de volta no lugar, é nota fora
    # do pulso (isolada): fica fora do ajuste e não abre segmento — senão ela "puxa" as notas certas seguintes.
    segs, hes, isoladas = [[pts[0]]], [], set()
    ref = pts[0]
    for k in range(1, len(pts)):
        c = pts[k]
        extra = (c[1] - ref[1]) - (c[0] - ref[0]) * spb0
        if extra > lim:
            prox = next((p for p in pts[k + 1:] if p[0] > c[0] + 1e-6), None)
            if prox is not None and (prox[1] - ref[1]) - (prox[0] - ref[0]) * spb0 <= lim / 2:
                isoladas.add(c[2])
                segs[-1].append(c)
                continue
            hes.append({"b": c[0], "pausa_s": round(extra, 2), "t_antes": round(ref[1], 4), "t_depois": round(c[1], 4)})
            segs.append([])
        segs[-1].append(c)
        ref = c
    num = den = 0.0
    for s in segs:
        s = [p for p in s if p[2] not in isoladas] or s
        mb = _media([p[0] for p in s])
        mt = _media([p[1] for p in s])
        num += sum((p[0] - mb) * (p[1] - mt) for p in s)
        den += sum((p[0] - mb) ** 2 for p in s)
    spb = num / den if den > 1e-9 else spb0
    if spb <= 0.2 * spb_alvo or spb > 5 * spb_alvo:
        spb = spb0
    info, residuos = [], {}
    for s in segs:
        off = st.median([p[1] - spb * p[0] for p in s if p[2] not in isoladas] or [p[1] - spb * p[0] for p in s])
        info.append((min(p[1] for p in s), off))
        for p in s:
            residuos[p[2]] = p[1] - (off + spb * p[0])

    def mapa(t):
        off = info[0][1]
        for t_ini, o in info:
            if t >= t_ini - 0.5 * spb:
                off = o
        return (t - off) / spb

    return {"spb": spb, "hesitacoes": hes, "residuos": residuos, "mapa": mapa, "n_segmentos": len(segs),
            "isoladas": isoladas}


# ----------------------------------------------------------------- avaliação principal
def avaliar(ex, eventos, grade=None, so_criterios=None):
    """Compara. `grade` (opcional): {t0, spb, latencia_s} quando o metrônomo do script tocou.
    `so_criterios` (opcional): só estes critérios entram no veredito (reavaliar gravação antiga sem cobrar
    critério que não existia quando ela foi gravada)."""
    esp = ex["notas"]
    modo = ex.get("modo") or ("ritmo" if all(n["p"] is None for n in esp) else "altura")
    toc, pedal = extrair_notas(eventos)
    bpm_alvo = float(ex["bpm"])
    spb_alvo = 60.0 / bpm_alvo
    comp, anac = ex.get("compasso", "4/4"), ex.get("anacruse", 0.0)

    mapa_g = None
    if grade and grade.get("t0") is not None:
        t0, spbg, lat = grade["t0"], grade.get("spb", spb_alvo), grade.get("latencia_s") or 0.0

        def mapa_g(t):
            return (t - lat - t0) / spbg

    # O clique é SEMPRE a régua (numa banda ninguém espera o pianista): o lugar de cada nota é o tempo do clique,
    # não o pulso que o aluno inventou. Vale também com clique só na contagem (--so-contagem): a grade continua,
    # em silêncio — é ela que mede se ele segurou o andamento. Só sem grade nenhuma (metrônomo do celular,
    # --click nenhum) não há como medir contra o clique: aí o relatório usa o pulso próprio e diz isso.
    pelo_clique = mapa_g is not None
    spb_ref = grade.get("spb", spb_alvo) if pelo_clique else None
    ioi_b = intervalos_b(esp) if esp else []
    lugar = [min(LUGAR_MAX_B, 0.5 * v) for v in ioi_b] if pelo_clique else None

    # notas na contagem e depois do fim: não são da música (relatadas à parte)
    na_contagem, depois_do_fim = [], []
    if pelo_clique and esp and toc:
        b_ini = min(n["b"] for n in esp)
        b_ult = max(n["b"] for n in esp)
        b_fim = max(ex.get("duracao_b") or 0, max(n["b"] + (n.get("d") or 0) for n in esp))
        for j, x in enumerate(toc):
            b = mapa_g(x["t"])
            if b < b_ini - LUGAR_MAX_B:
                na_contagem.append(j)
            elif b > b_ult + LUGAR_MAX_B and b > b_fim + 0.25:
                depois_do_fim.append(j)
    fora_musica = set(na_contagem) | set(depois_do_fim)

    fluxos = [(ie, [j for j in it if j not in fora_musica]) for ie, it in _fluxos(esp, toc, modo, mapa_g)]
    mapa = mapa_g
    if modo == "ritmo" and mapa is None and toc and esp:
        t1 = min(x["t"] for x in toc)
        b1 = min(n["b"] for n in esp)

        def mapa(t):
            return b1 + (t - t1) / spb_alvo

    fora_de = {}
    if pelo_clique:
        # 1) o tempo manda: cada tocada só casa dentro do lugar da nota no clique
        pares = _alinhar_todos(esp, toc, fluxos, modo, mapa_g, lugar)
        if modo == "altura":
            pares = _reparar(pares, esp, toc, mapa_g, lugar=lugar)
        fora_de = _fora_do_lugar(pares, esp, toc, mapa_g, modo)
        # 2) a leitura "pelo pulso do aluno" (parou e voltou deslocado: as notas são as certas, fora do lugar).
        #    Fica com ela só se explicar o que foi tocado com MENOS erros (empate: a que acerta mais alturas).
        if modo == "altura":
            alt = _pelo_pulso(esp, toc, fluxos, modo, mapa_g, spb_alvo)
            alt_pares, alt_fora = [], {}
            for i, j in alt:
                if i is not None and j is not None and abs(mapa_g(toc[j]["t"]) - esp[i]["b"]) > lugar[i]:
                    alt_pares += [(i, None), (None, j)]
                    if esp[i]["p"] == toc[j]["p"]:
                        alt_fora[i] = j
                else:
                    alt_pares.append((i, j))
            if _custo(alt_pares, alt_fora, esp, toc, mapa_g) < _custo(pares, fora_de, esp, toc):
                pares, fora_de = alt_pares, alt_fora
        pts = _pontos(pares, esp, toc, modo) + sorted((esp[i]["b"], toc[j]["t"], (i, j)) for i, j in fora_de.items())
        aj = ajustar_tempo(sorted(pts), spb_alvo)          # andamento e hesitações (as fora do lugar entram)
    else:
        pares = _alinhar_todos(esp, toc, fluxos, modo, mapa)
        aj = ajustar_tempo(_pontos(pares, esp, toc, modo), spb_alvo)
        if aj:
            pares = _alinhar_todos(esp, toc, fluxos, modo, aj["mapa"])
            aj = ajustar_tempo(_pontos(pares, esp, toc, modo), spb_alvo) or aj
        mapa_final = aj["mapa"] if aj else mapa_g
        if modo == "altura" and mapa_final:
            pares = _reparar(pares, esp, toc, mapa_final)
            aj = ajustar_tempo(_pontos(pares, esp, toc, modo), spb_alvo) or aj

    par_de = {i: j for i, j in pares if i is not None}
    extras = sorted(j for i, j in pares if i is None and j is not None and j not in fora_de.values())
    spb_real = aj["spb"] if aj else spb_alvo
    spb_dur = spb_ref or spb_real            # duração no ♩ que o aluno tinha de seguir (o clique, se houve)

    # valor "tocável" de cada nota: não dá para segurar uma tecla depois que ela (ou, no ritmo, qualquer
    # tecla) é tocada de novo — corta no próximo ataque da mesma tecla
    valor_b = []
    for n in esp:
        prox = [m["b"] for m in esp if m["b"] > n["b"] + 1e-6 and (modo == "ritmo" or m["p"] == n["p"])]
        valor_b.append(min(n.get("d") or 0, min(prox) - n["b"]) if prox else n.get("d"))

    # --- detalhe por nota esperada
    det, n_ok, n_err, n_falta = [], 0, 0, 0
    dev_int, dev_met = [], []
    for i, n in enumerate(esp):
        j = par_de.get(i)
        item = {"i": i, "comp": n.get("comp"), "tempo": n.get("tempo"), "mao": n.get("mao"),
                "esperada": _nome(n), "dedo": n.get("dedo")}
        if j is None:
            item["status"] = "faltou"
            n_falta += 1
            if i in fora_de:                          # tocou a nota, mas fora do lugar: erro de ritmo
                x = toc[fora_de[i]]
                db = mapa_g(x["t"]) - n["b"]
                item["fora_do_lugar"] = {"tocada": nome_pt(x["p"], _bemol(n)), "desloc_b": round(db, 2),
                                         "ms": round(db * spb_ref * 1000), "t": round(x["t"], 4)}
        else:
            x = toc[j]
            certo = n["p"] is None or n["p"] == x["p"]
            item.update(status="ok" if certo else "errada",
                        tocada=nome_pt(x["p"], _bemol(n)), vel=x["vel"], t=round(x["t"], 4))
            if certo:
                n_ok += 1
                if aj and (i, j) in aj["residuos"]:
                    r = aj["residuos"][(i, j)] * 1000
                    item["desvio_ms"] = round(r, 1)
                    dev_int.append(r)
                if mapa_g:
                    d = (x["t"] - (grade.get("latencia_s") or 0.0) - (grade["t0"] + n["b"] * grade.get("spb", spb_alvo))) * 1000
                    item["vs_metronomo_ms"] = round(d, 1)
                    dev_met.append(d)
            else:
                n_err += 1
                if mapa_g and pelo_clique:            # altura errada NO LUGAR: o ritmo dela ainda se mede
                    d = (x["t"] - (grade.get("latencia_s") or 0.0) - (grade["t0"] + n["b"] * grade.get("spb", spb_alvo))) * 1000
                    item["vs_metronomo_ms"] = round(d, 1)
            if x["off"] is not None and n.get("d"):
                item["dur_razao"] = round((x["off"] - x["t"]) / (n["d"] * spb_dur), 2)
                item["pedal"] = x["pedal"]
                item["valor_b"] = valor_b[i]
                fim = x.get("soa", x["off"]) if x["pedal"] else x["off"]      # com pedal: o que SOA
                item["dur_tocada_b"] = round((fim - x["t"]) / spb_dur, 2)
                jd = julgar_duracao(valor_b[i], (fim - x["t"]) / spb_dur, n.get("art") or ex.get("art_padrao"),
                                    False, x.get("presa", False) or x["pedal"], spb=spb_dur)
                if jd == "curta" and x.get("soando_no_fim"):
                    jd = None                         # ainda soava (pedal) quando a gravação parou: não dá para medir
                if jd:
                    item["duracao"] = jd
        det.append(item)

    total = len(esp)
    res = {"modo": modo, "titulo": ex.get("titulo"), "tipo": ex.get("tipo"), "habilidade": ex.get("habilidade"),
           "notas": {"esperadas": total, "corretas": n_ok, "erradas": n_err, "faltando": n_falta,
                     "extras": len(extras), "tocadas": len(toc), "fora_do_lugar": len(fora_de),
                     "nao_parou": 1 if depois_do_fim else 0,
                     "precisao_pct": _r(100 * n_ok / total) if total else None},
           "fora_da_musica": {"contagem": len(na_contagem), "depois_do_fim": len(depois_do_fim),
                              "notas_depois": [nome_pt(toc[j]["p"]) for j in depois_do_fim[:8]]}}

    # --- tempo
    d_tipica = st.median([n["d"] for n in esp]) if esp else 1.0
    hes, insercoes = [], []
    for h in (aj["hesitacoes"] if aj else []):
        dentro = [j for j in extras if h["t_antes"] < toc[j]["t"] < h["t_depois"]]
        explicado = len(dentro) * spb_real * d_tipica
        if dentro:
            h = dict(h, notas=[nome_pt(toc[j]["p"]) for j in dentro])
        if dentro and h["pausa_s"] - explicado <= max(0.75 * spb_real, 0.35):
            insercoes.append(h)          # não parou: tocou nota(s) a mais e isso deslocou o resto
        else:
            hes.append(h)
    t_int, t_met = _stats(dev_int), _stats(dev_met)
    bpm_real = 60 / spb_real if aj else None
    deriva = None
    pts = _pontos(pares, esp, toc, modo)
    if len(pts) >= 8:
        meio = len(pts) // 2
        a1, a2 = ajustar_tempo(pts[:meio], spb_alvo), ajustar_tempo(pts[meio:], spb_alvo)
        if a1 and a2:
            deriva = {"bpm_inicio": _r(60 / a1["spb"]), "bpm_fim": _r(60 / a2["spb"]),
                      "variacao_pct": _r(100 * (a1["spb"] / a2["spb"] - 1))}
    pelo_clique = pelo_clique and bool(t_met)
    primario = t_met if pelo_clique else t_int
    res["tempo"] = {
        "bpm_alvo": bpm_alvo, "bpm_real": _r(bpm_real),
        "bpm_dif_pct": _r(100 * (bpm_real - bpm_alvo) / bpm_alvo) if bpm_real else None,
        "desvio_medio_ms": primario["medio_abs"] if primario else None,
        "desvio_max_ms": primario["max_abs"] if primario else None,
        "regularidade_dp_ms": t_int["dp"] if t_int else None,
        "interno": t_int, "metronomo": t_met,
        "tendencia_vs_metronomo_ms": t_met["media_com_sinal"] if t_met else None,
        "hesitacoes": len(hes),
        "hesitacoes_onde": [dict(h, **dict(zip(("comp", "tempo"), localizar(h["b"], comp, anac)))) for h in hes],
        "insercoes": len(insercoes),
        "insercoes_onde": [dict(h, **dict(zip(("comp", "tempo"), localizar(h["b"], comp, anac)))) for h in insercoes],
        "deriva": deriva,
        "referencia": "metronomo" if pelo_clique else "pulso_proprio",
    }
    if modo == "ritmo" or ex.get("tipo") == "leitura":
        devs = [d.get("vs_metronomo_ms", d.get("desvio_ms")) for d in det if d["status"] == "ok"]
        devs = [d for d in devs if d is not None]
        spb_cl = spb_ref or spb_real
        cl = [classificar_ms(d.get("vs_metronomo_ms", d.get("desvio_ms")), ioi_b[d["i"]] * spb_cl * 1000)
              for d in det if d["status"] in ("ok", "errada") and d.get("vs_metronomo_ms", d.get("desvio_ms")) is not None]
        res["ritmo"] = {k: cl.count(k) for k in ("perfeito", "bom", "ok", "fora")}
        res["ritmo"]["pct_bom"] = _r(100 * sum(c in ("perfeito", "bom") for c in cl) / total) if total else None
        for d in det:
            v = d.get("vs_metronomo_ms", d.get("desvio_ms"))
            if d["status"] == "ok" and v is not None:
                d["classe"] = classificar_ms(v, ioi_b[d["i"]] * spb_cl * 1000)

    # --- dinâmica
    tocadas_casadas = [(esp[i], toc[j]) for i, j in pares if i is not None and j is not None]
    vels = [x["vel"] for _, x in tocadas_casadas]
    din = {}
    if vels:
        m = _media(vels)
        din = {"vel_media": _r(m), "vel_min": min(vels), "vel_max": max(vels),
               "vel_dp": _r(st.pstdev(vels)), "cv_pct": _r(100 * st.pstdev(vels) / m) if m else None}
        for mao in ("MD", "ME"):
            v = [x["vel"] for e, x in tocadas_casadas if e.get("mao") == mao]
            if v:
                din[f"vel_media_{mao}"] = _r(_media(v))
        pol = [x["vel"] for e, x in tocadas_casadas if e.get("dedo") == 1]
        outros = [x["vel"] for e, x in tocadas_casadas if e.get("dedo") not in (None, 1)]
        if len(pol) >= 2 and len(outros) >= 2:
            din["polegar_vs_outros"] = _r(_media(pol) - _media(outros))
        din["checagens"] = _checar_dinamica(ex, tocadas_casadas)
        eq = ex.get("equilibrio")
        if eq and f"vel_media_{eq['mais_forte']}" in din:
            outro = "ME" if eq["mais_forte"] == "MD" else "MD"
            if f"vel_media_{outro}" in din:
                dif = din[f"vel_media_{eq['mais_forte']}"] - din[f"vel_media_{outro}"]
                din["equilibrio"] = {"mais_forte": eq["mais_forte"], "diferenca": _r(dif),
                                     "minimo": eq.get("dif_min", 8), "ok": dif >= eq.get("dif_min", 8)}
    res["dinamica"] = din

    # --- articulação
    art = {}
    for tipo, nome in (("leg", "legato"), ("st", "staccato")):
        alvo = [d for d, n in zip(det, esp) if (n.get("art") or ex.get("art_padrao")) == tipo
                and d.get("dur_razao") is not None and not d.get("pedal")]
        if alvo:
            rz = [d["dur_razao"] for d in alvo]
            ok = [r >= 0.85 for r in rz] if tipo == "leg" else [r <= 0.6 for r in rz]
            art[nome] = {"n": len(rz), "razao_media": _r(_media(rz), 2), "pct_ok": _r(100 * sum(ok) / len(ok))}
            if tipo == "leg":
                art[nome]["pct_encavaladas"] = _r(100 * sum(r > 1.35 for r in rz) / len(rz))
    art["pedal_usado"] = bool(pedal)
    res["articulacao"] = art

    # --- duração das notas (quanto tempo cada uma ficou segurada × o valor escrito)
    jd = [d["duracao"] for d in det if d.get("duracao")]
    if jd:
        res["duracao"] = {"n": len(jd), "ok": jd.count("ok"), "curtas": jd.count("curta"),
                          "longas": jd.count("longa"), "pct_ok": _r(100 * jd.count("ok") / len(jd)),
                          "com_pedal": sum(1 for d in det if d.get("pedal") and d.get("duracao")),
                          "nao_medidas_pedal": 0}

    # --- mãos e acordes
    por_b = {}
    for i, j in pares:
        if i is not None and j is not None and esp[i]["p"] == toc[j]["p"]:
            por_b.setdefault(esp[i]["b"], {}).setdefault(esp[i].get("mao"), []).append(toc[j]["t"])
    assinc, espalh = [], []
    for b, maos in por_b.items():
        if "MD" in maos and "ME" in maos:
            assinc.append((_media(maos["MD"]) - _media(maos["ME"])) * 1000)
        for ts in maos.values():
            if len(ts) >= 2:
                espalh.append((max(ts) - min(ts)) * 1000)
    if assinc:
        res["maos"] = {"assincronia_media_ms": _r(_media([abs(a) for a in assinc])),
                       "assincronia_max_ms": _r(max(abs(a) for a in assinc)),
                       "md_menos_me_ms": _r(_media(assinc)), "n": len(assinc)}
    if espalh:
        res["acordes"] = {"espalhamento_medio_ms": _r(_media(espalh)), "espalhamento_max_ms": _r(max(espalh)),
                          "n": len(espalh)}

    # --- dedilhado (passagens do polegar)
    res["dedilhado"] = _passagens(esp, det)

    # --- extras
    res["extras"] = []
    casados_t = sorted((toc[j]["t"], toc[j]["p"]) for i, j in pares if i is not None and j is not None)
    alturas_esp = {n["p"] for n in esp if n["p"] is not None}
    for j in extras:
        x = toc[j]
        b = aj["mapa"](x["t"]) if aj else None
        anteriores = [p for t, p in casados_t if t < x["t"]]
        e = {"tocada": nome_pt(x["p"]), "t": round(x["t"], 3), "vel": x["vel"],
             "repetida": bool(anteriores) and anteriores[-1] == x["p"],
             "fora_do_exercicio": modo == "altura" and x["p"] not in alturas_esp}
        if b is not None:
            e["b"] = round(b, 2)
            e["comp"], e["tempo"] = localizar(b, comp, anac)
        res["extras"].append(e)
    res["detalhe"] = det
    if modo == "altura":
        seq = {}
        for mao in sorted({n.get("mao") or "-" for n in esp}):
            grupos = {}
            for n in esp:
                if (n.get("mao") or "-") == mao:
                    grupos.setdefault(n["b"], []).append(_nome(n))
            nomes = ["+".join(v) for _, v in sorted(grupos.items())]
            seq[mao] = " ".join(nomes[:24]) + (" …" if len(nomes) > 24 else "")
        res["sequencia_esperada"] = seq

    # --- pontuação, critérios, observações
    res["pontuacao"] = _pontuacao(res)
    crit = dict(CRITERIOS_PADRAO.get(ex.get("tipo"), {}))
    crit.update({k: v for k, v in (ex.get("criterios") or {}).items() if v is not None})
    for k in ex.get("criterios_tirados") or ():          # `null` no plano/exercício: o padrão também sai
        crit.pop(k, None)
    if so_criterios is not None:
        crit = {k: v for k, v in crit.items() if k in so_criterios}
    res["criterios"] = _checar(crit, res)
    res["aprovado"] = bool(res["criterios"]) and all(c["ok"] for c in res["criterios"].values())
    res["observacoes"] = _observacoes(res)
    return res


def _checar_dinamica(ex, casadas):
    out = []
    spans = ex.get("dinamicas") or []
    anterior = {}
    for s in spans:
        v = [(e["b"], x["vel"]) for e, x in casadas
             if s["de_b"] <= e["b"] < s["ate_b"] and (s.get("mao") in (None, e.get("mao")))]
        if len(v) < 2:
            continue
        media = _media([a[1] for a in v])
        item = {"tipo": s["tipo"], "mao": s.get("mao"), "de_b": s["de_b"], "ate_b": s["ate_b"], "vel_media": _r(media)}
        if s["tipo"] in ("cresc", "dim"):
            xs = [a[0] for a in v]
            ys = [a[1] for a in v]
            mx, my = _media(xs), _media(ys)
            den = sum((x - mx) ** 2 for x in xs)
            incl = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0
            delta = incl * (max(xs) - min(xs))
            item["variacao"] = _r(delta)
            item["ok"] = delta >= 10 if s["tipo"] == "cresc" else delta <= -10
        else:
            prev = anterior.get(s.get("mao"))
            if prev:
                dif = media - prev[1]
                r_atual, r_prev = DINAMICAS.index(s["tipo"]), DINAMICAS.index(prev[0])
                item["comparado_com"] = prev[0]
                item["diferenca"] = _r(dif)
                if r_atual > r_prev:
                    item["ok"] = dif >= 8
                elif r_atual < r_prev:
                    item["ok"] = dif <= -8
            anterior[s.get("mao")] = (s["tipo"], media)
        out.append(item)
    return out


def _sinal(x):
    return (x > 0) - (x < 0)


def _passagens(esp, det):
    """Passagens do polegar/cruzamentos esperados pelo dedilhado e o que aconteceu nelas."""
    out = []
    for mao in ("MD", "ME"):
        seq = [(n, d) for n, d in zip(esp, det) if n.get("mao") == mao and n.get("dedo") and n.get("p") is not None]
        contagem = {}
        for n, _ in seq:
            contagem[n["b"]] = contagem.get(n["b"], 0) + 1
        seq = [(n, d) for n, d in seq if contagem[n["b"]] == 1]       # ignora acordes
        seq.sort(key=lambda a: a[0]["b"])
        for k in range(1, len(seq)):
            (n1, d1), (n2, d2) = seq[k - 1], seq[k]
            dp, dd = _sinal(n2["p"] - n1["p"]), _sinal(n2["dedo"] - n1["dedo"])
            if not dp or not dd:
                continue
            cruza = (dp != dd) if mao == "MD" else (dp == dd)
            if not cruza:
                continue
            item = {"mao": mao, "nota": d2["esperada"], "comp": n2.get("comp"), "tempo": n2.get("tempo"),
                    "direcao": "sobe" if dp > 0 else "desce", "dedos": f"{n1['dedo']}→{n2['dedo']}"}
            if d1.get("desvio_ms") is not None and d2.get("desvio_ms") is not None:
                item["atraso_ms"] = round(d2["desvio_ms"] - d1["desvio_ms"], 1)
            if d1.get("vel") is not None and d2.get("vel") is not None:
                item["salto_vel"] = d2["vel"] - d1["vel"]
            item["suspeita"] = bool(item.get("atraso_ms", 0) > 40 or abs(item.get("salto_vel", 0)) > 15
                                    or d2["status"] != "ok")
            out.append(item)
    return {"passagens": out,
            "obs": "O MIDI não registra qual dedo foi usado; as passagens com atraso ou salto de volume "
                   "indicam possível dedilhado errado ou passagem do polegar mal preparada."} if out else {}


def _pontuacao(r):
    n = r["notas"]
    if not n["esperadas"]:
        return None
    prec = n["corretas"] / n["esperadas"]
    prec = max(0.0, prec - min(0.3, n["extras"] / n["esperadas"]))
    t = r["tempo"]
    s_t = max(0.0, 1 - t["desvio_medio_ms"] / 100) if t["desvio_medio_ms"] is not None else 0.0
    s_b = max(0.0, 1 - abs(t["bpm_dif_pct"] or 0) / 20) if t["bpm_dif_pct"] is not None else 0.0
    p = 100 * (0.6 * prec + 0.3 * s_t + 0.1 * s_b) - 5 * t["hesitacoes"]
    return int(round(max(0, min(100, p))))


def _checar(crit, r):
    out = {}
    n, t, d = r["notas"], r["tempo"], r.get("dinamica", {})

    def add(k, valor, alvo, ok, desc):
        out[k] = {"valor": valor, "alvo": alvo, "ok": bool(ok) if valor is not None else False, "desc": desc}

    for k, alvo in crit.items():
        if alvo is None:                                  # critério tirado (`null`): não se cobra
            continue
        if k == "precisao_min_pct":
            add(k, n["precisao_pct"], alvo, (n["precisao_pct"] or 0) >= alvo, f"notas certas ≥ {alvo}%")
        elif k == "erros_max":
            v = n["erradas"] + n["faltando"] + n["extras"] + n.get("nao_parou", 0)
            add(k, v, alvo, v <= alvo, f"erros (erradas+faltando/fora do lugar+extras) ≤ {alvo}")
        elif k == "faltas_max":
            add(k, n["faltando"], alvo, n["faltando"] <= alvo, f"notas faltando ou fora do lugar ≤ {alvo}")
        elif k == "extras_max":
            v = n["extras"] + n.get("nao_parou", 0)
            add(k, v, alvo, v <= alvo, f"notas extras ≤ {alvo}" + (" (inclui 'não parou no fim')" if n.get("nao_parou") else ""))
        elif k == "desvio_medio_max_ms":
            v = t["desvio_medio_ms"]
            add(k, v, alvo, v is not None and v <= alvo, f"desvio médio ≤ {alvo} ms")
        elif k == "desvio_max_ms":
            v = t["desvio_max_ms"]
            add(k, v, alvo, v is not None and v <= alvo, f"desvio máximo ≤ {alvo} ms")
        elif k == "metronomo_desvio_medio_max_ms":
            v = t["metronomo"]["medio_abs"] if t["metronomo"] else None
            add(k, v, alvo, v is not None and v <= alvo, f"desvio vs metrônomo ≤ {alvo} ms")
        elif k == "bpm_tolerancia_pct":
            v = abs(t["bpm_dif_pct"]) if t["bpm_dif_pct"] is not None else None
            add(k, v, alvo, v is not None and v <= alvo, f"BPM real a ±{alvo}% do alvo")
        elif k == "bpm_min":
            v = t["bpm_real"]
            add(k, v, alvo, v is not None and v >= alvo, f"BPM real ≥ {alvo}")
        elif k == "hesitacoes_max":
            add(k, t["hesitacoes"], alvo, t["hesitacoes"] <= alvo, f"hesitações ≤ {alvo}")
        elif k == "vel_cv_max_pct":
            v = d.get("cv_pct")
            add(k, v, alvo, v is not None and v <= alvo, f"irregularidade de volume (CV) ≤ {alvo}%")
        elif k == "assincronia_media_max_ms":
            v = r.get("maos", {}).get("assincronia_media_ms")
            add(k, v, alvo, v is not None and v <= alvo, f"assincronia média entre as mãos ≤ {alvo} ms")
        elif k == "espalhamento_max_ms":
            v = r.get("acordes", {}).get("espalhamento_medio_ms")
            add(k, v, alvo, v is None or v <= alvo, f"notas do acorde juntas (espalhamento médio ≤ {alvo} ms)")
            if v is None:
                out[k]["ok"] = True
        elif k == "pct_bom_min":
            v = r.get("ritmo", {}).get("pct_bom")
            add(k, v, alvo, v is not None and v >= alvo, f"ataques no tempo (±80 ms; menos nas notas rápidas) ≥ {alvo}%")
        elif k in ("legato_min_pct", "staccato_min_pct"):
            nome = "legato" if k.startswith("legato") else "staccato"
            v = r["articulacao"].get(nome, {}).get("pct_ok")
            add(k, v, alvo, v is not None and v >= alvo, f"{nome} correto ≥ {alvo}%")
        elif k == "duracao_min_pct":
            du = r.get("duracao")
            v = du["pct_ok"] if du else None
            add(k, v, alvo, v is None or v >= alvo, f"durações certas (segurou o valor da nota) ≥ {alvo}%"
                if v is not None else "duração: nada para medir (só staccato ou nenhuma nota certa)")
            if v is None:
                out[k]["ok"] = True              # nada para medir (só staccato ou nenhuma nota tocada)
        elif k == "dinamica_ok":
            ch = [c for c in d.get("checagens", []) if "ok" in c]
            v = sum(c["ok"] for c in ch)
            add(k, v, len(ch), ch and all(c["ok"] for c in ch), "todas as dinâmicas pedidas audíveis")
        elif k == "equilibrio_ok":
            e = d.get("equilibrio")
            add(k, e["diferenca"] if e else None, e["minimo"] if e else None, e and e["ok"],
                "mão da melodia mais forte que a do acompanhamento")
    return out


def _onde(d):
    m = f" ({d['mao']})" if d.get("mao") else ""
    return f"c.{d['comp']} t.{d['tempo']:g}{m}"


def _t(x):
    return f"{round(x, 1):g}"


def _observacoes(r):
    obs = []
    det = r["detalhe"]
    ext = r["extras"]
    fora = [e for e in ext if e.get("fora_do_exercicio")]
    n_esp = r["notas"]["esperadas"]
    fm = r.get("fora_da_musica") or {}
    n_ext = len(ext) + fm.get("depois_do_fim", 0)          # o que tocou depois do fim também é "outra coisa"
    outro_exercicio = r["modo"] == "altura" and (len(fora) >= 3 or (n_esp and n_ext >= 0.5 * n_esp))
    if outro_exercicio:
        seq = "; ".join(f"{m}: {s}" if m != "-" else s for m, s in r.get("sequencia_esperada", {}).items())
        txt = f"NÃO foi o exercício pedido: {n_ext} nota(s) a mais"
        if fora:
            txt += f", {len(fora)} delas fora do exercício ({', '.join(sorted({e['tocada'] for e in fora}))})"
        obs.append(txt + f". O exercício é: {seq}. Refaça tocando exatamente isso.")
    err = [d for d in det if d["status"] == "errada"]
    lugar = [d for d in det if d.get("fora_do_lugar")]
    falt = [d for d in det if d["status"] == "faltou" and not d.get("fora_do_lugar")]
    if lugar:
        def quanto(x):
            return f"{abs(x):.1f}".replace(".", ",") + (" tempo depois" if x > 0 else " tempo antes")
        corridas, atual = [], [lugar[0]]               # notas seguidas com o mesmo deslocamento = voltou deslocado
        for d in lugar[1:]:
            if d["i"] == atual[-1]["i"] + 1 and abs(d["fora_do_lugar"]["desloc_b"] - atual[-1]["fora_do_lugar"]["desloc_b"]) <= 0.3:
                atual.append(d)
            else:
                corridas.append(atual)
                atual = [d]
        corridas.append(atual)
        soltas = [c[0] for c in corridas if len(c) < 3] + [d for c in corridas if len(c) < 3 for d in c[1:]]
        for c in ([] if r["tempo"].get("insercoes") else [c for c in corridas if len(c) >= 3][:2]):   # a inserção já explica
            med = st.median([d["fora_do_lugar"]["desloc_b"] for d in c])
            obs.append(f"De {_onde(c[0])} em diante ({len(c)} notas, alturas certas) você seguiu {quanto(med)} do "
                       "clique: todas fora do lugar (contam como erro). Com metrônomo, se perder o lugar, "
                       "espere e entre de novo no próximo tempo 1.")
        if soltas:
            soltas.sort(key=lambda d: d["i"])
            obs.append(f"{len(soltas)} nota(s) certa(s) FORA DO LUGAR (conta como erro): " + "; ".join(
                f"{_onde(d)} {d['esperada']} entrou {quanto(d['fora_do_lugar']['desloc_b'])}" for d in soltas[:4])
                + ("…" if len(soltas) > 4 else "") + ". Conte em voz alta e espere o tempo dela.")
    if err:
        obs.append(f"{len(err)} nota(s) errada(s): " + "; ".join(
            f"{_onde(d)} tocou {d['tocada']} em vez de {d['esperada']}" for d in err[:4]) + ("…" if len(err) > 4 else ""))
    if falt:
        obs.append(f"Faltaram {len(falt)} nota(s): " + ", ".join(f"{d['esperada']} {_onde(d)}" for d in falt[:5])
                   + ("…" if len(falt) > 5 else ""))
    if fm.get("contagem"):
        obs.append(f"Tocou {fm['contagem']} nota(s) durante a contagem (não entram na avaliação). "
                   "Na contagem, só ouça e prepare a mão.")
    if fm.get("depois_do_fim") and not outro_exercicio:
        obs.append(f"Continuou tocando depois do fim ({fm['depois_do_fim']} nota(s): "
                   f"{' '.join(fm['notas_depois'])}{'…' if fm['depois_do_fim'] > 8 else ''}): conta 1 erro. "
                   "Pare na última nota escrita.")
    rep = [e for e in ext if e.get("repetida")]
    if rep and not outro_exercicio:
        obs.append("Repetiu nota que o exercício não repete: " + ", ".join(
            e["tocada"] + (f" (c.{e['comp']} t.{_t(e['tempo'])})" if "comp" in e else "") for e in rep[:4]) + ".")
    outros = [e for e in ext if not e.get("repetida")]
    if outros and not outro_exercicio:
        onde = ", ".join(e["tocada"] + (f" (c.{e['comp']} t.{_t(e['tempo'])})" if "comp" in e else "") for e in outros[:4])
        obs.append(f"{len(outros)} nota(s) a mais: {onde}" + ("…" if len(outros) > 4 else ""))
    t = r["tempo"]
    for h in t.get("insercoes_onde", [])[:2]:
        tempos = h["pausa_s"] / (60 / t["bpm_alvo"])
        obs.append(f"No c.{h['comp']} a(s) nota(s) a mais ({', '.join(h['notas'])}) empurraram o resto ~{tempos:.0f} "
                   "tempo(s) para depois do clique: daí em diante você tocou fora do lugar.")
    if t["hesitacoes"]:
        onde = ", ".join(f"c.{h['comp']}" for h in t["hesitacoes_onde"][:4])
        obs.append(f"Hesitou/parou {t['hesitacoes']} vez(es) ({onde}). Isole o trecho e toque mais lento até sair sem parar.")
    if t["bpm_dif_pct"] is not None and abs(t["bpm_dif_pct"]) > 5:
        sentido = "acima (correndo)" if t["bpm_dif_pct"] > 0 else "abaixo (arrastando)"
        obs.append(f"Andamento {t['bpm_real']:g} BPM, {abs(t['bpm_dif_pct']):g}% {sentido} do alvo {t['bpm_alvo']:g}.")
    dv = t.get("deriva")
    if dv and abs(dv["variacao_pct"]) >= 6:
        verbo = "Acelerou" if dv["variacao_pct"] > 0 else "Desacelerou"
        obs.append(f"{verbo} ao longo do exercício: {dv['bpm_inicio']:g} → {dv['bpm_fim']:g} BPM.")
    tm = t.get("tendencia_vs_metronomo_ms")
    if tm is not None and (t["hesitacoes"] or t.get("insercoes")) and abs(tm) > 150:
        if t["hesitacoes"]:
            obs.append("Depois da parada você seguiu fora do clique. Com metrônomo, se errar, não pare: "
                       "entre de novo no próximo tempo forte.")
    elif tm is not None and abs(tm) >= 30:
        obs.append(f"Em média {abs(tm):g} ms {'atrasado' if tm > 0 else 'adiantado'} em relação ao clique"
                   " (se for sempre igual em tudo, rode `./piano calibrar`).")
    if t["desvio_max_ms"] and t["desvio_max_ms"] > 100:
        pior = max((d for d in det if d.get("desvio_ms") is not None), key=lambda d: abs(d["desvio_ms"]), default=None)
        if pior:
            obs.append(f"Nota mais fora do pulso: {pior['esperada']} em {_onde(pior)} ({pior['desvio_ms']:+g} ms).")
    for p in r.get("dedilhado", {}).get("passagens", []):
        if p["suspeita"] and len([o for o in obs if o.startswith("Passagem")]) < 2:
            extra = []
            if p.get("atraso_ms") is not None and p["atraso_ms"] > 40:
                extra.append(f"+{p['atraso_ms']:g} ms")
            if p.get("salto_vel") is not None and abs(p["salto_vel"]) > 15:
                extra.append(f"volume {p['salto_vel']:+d}")
            if extra:
                obs.append(f"Passagem {p['dedos']} em {p['nota']} ({p['mao']}, {p['direcao']}): " + ", ".join(extra)
                           + ". Prepare o polegar antes (ele já viaja por baixo enquanto os outros dedos tocam).")
    d = r.get("dinamica", {})
    if d.get("cv_pct") and d["cv_pct"] > 20:
        obs.append(f"Volume irregular (variação {d['cv_pct']:g}%). Busque toque uniforme, todas as notas com o mesmo peso.")
    if d.get("polegar_vs_outros") is not None and d["polegar_vs_outros"] > 10:
        obs.append(f"Polegar mais pesado que os outros dedos (+{d['polegar_vs_outros']:g} de velocity).")
    for c in d.get("checagens", []):
        if c.get("ok") is False:
            if c["tipo"] in ("cresc", "dim"):
                obs.append(f"{c['tipo']} pouco perceptível (variação {c['variacao']:+g}).")
            else:
                obs.append(f"'{c['tipo']}' não contrastou com '{c['comparado_com']}' (diferença {c['diferenca']:+g}).")
    eq = d.get("equilibrio")
    if eq and not eq["ok"]:
        obs.append(f"Equilíbrio: a {eq['mais_forte']} devia soar mais forte (diferença {eq['diferenca']:+g}, mínimo {eq['minimo']}).")
    a = r.get("articulacao", {})
    if a.get("legato") and a["legato"]["pct_ok"] < 80:
        obs.append(f"Legato com buracos: só {a['legato']['pct_ok']:g}% das notas emendam na seguinte.")
    if a.get("legato") and a["legato"].get("pct_encavaladas", 0) > 30:
        obs.append("Notas encavaladas (dedo solta tarde): solte cada tecla quando a próxima descer.")
    if a.get("staccato") and a["staccato"]["pct_ok"] < 80:
        obs.append(f"Staccato longo demais: {a['staccato']['pct_ok']:g}% curtos o suficiente.")
    du = r.get("duracao")
    if du and (du["curtas"] or du["longas"]):
        ruins = [d for d in det if d.get("duracao") in ("curta", "longa")]
        def valor(v):
            nome = nome_duracao(v)
            return nome if nome.endswith("tempos") else f"{nome} ({_t(v)} t)"
        itens = [f"{_onde(d)}{'' if d['esperada'] == 'x' else ' ' + d['esperada']} {valor(d['valor_b'])} segurada {_t(d['dur_tocada_b'])} t"
                 for d in ruins[:4]]
        partes = []
        if du["curtas"]:
            partes.append(f"{du['curtas']} curta(s) (soltou antes)")
        if du["longas"]:
            partes.append(f"{du['longas']} longa(s) (segurou por cima da pausa/da próxima)")
        obs.append(f"Duração: {du['pct_ok']:g}% das notas no valor certo; " + ", ".join(partes) + ": "
                   + "; ".join(itens) + ("…" if len(ruins) > 4 else "")
                   + ". Conte o valor inteiro e solte no tempo seguinte.")
    m = r.get("maos")
    if m and m["assincronia_media_ms"] > 30:
        quem = "MD atrasada" if m["md_menos_me_ms"] > 0 else "ME atrasada"
        obs.append(f"Mãos desencontradas: {m['assincronia_media_ms']:g} ms em média ({quem}).")
    ac = r.get("acordes")
    if ac and ac["espalhamento_medio_ms"] > 40:
        obs.append(f"Acordes 'arpejados' sem querer: notas chegam com {ac['espalhamento_medio_ms']:g} ms de diferença.")
    return obs


# ----------------------------------------------------------------- relatório em texto
def _ok(b):
    return "✓" if b else "✗"


def relatorio_texto(r, cabecalho: str | None = None) -> str:
    L = []
    titulo = cabecalho or r.get("titulo") or "Exercício"
    L.append(f"══ {titulo} ══")
    n, t = r["notas"], r["tempo"]
    L.append(f" Notas: {n['corretas']}/{n['esperadas']} certas ({n['precisao_pct']}%) · erradas {n['erradas']}"
             f" · faltaram {n['faltando'] - n.get('fora_do_lugar', 0)}"
             + (f" · fora do lugar {n['fora_do_lugar']}" if n.get("fora_do_lugar") else "")
             + f" · extras {n['extras']}" + (" · não parou no fim" if n.get("nao_parou") else ""))
    if t["bpm_real"] is not None:
        dif = f"{t['bpm_dif_pct']:+g}%" if t["bpm_dif_pct"] is not None else ""
        L.append(f" Tempo: BPM real {t['bpm_real']:g} (alvo {t['bpm_alvo']:g}, {dif}) · desvio médio "
                 f"{t['desvio_medio_ms']} ms · máx {t['desvio_max_ms']} ms"
                 f"{' (vs clique)' if t.get('referencia') == 'metronomo' else ' (SEM clique: pulso próprio, não dá para medir contra o clique)'}"
                 f" · regularidade (dp) {t['regularidade_dp_ms']} ms")
        extra = []
        if t.get("deriva"):
            extra.append(f"início {t['deriva']['bpm_inicio']:g} → fim {t['deriva']['bpm_fim']:g} BPM")
        extra.append(f"hesitações {t['hesitacoes']}")
        if t.get("insercoes"):
            extra.append(f"deslocamentos por notas a mais {t['insercoes']}")
        if t.get("tendencia_vs_metronomo_ms") is not None:
            tm = t["tendencia_vs_metronomo_ms"]
            sent = "no tempo" if abs(tm) < 5 else ("atrasado" if tm > 0 else "adiantado")
            extra.append(f"vs clique: {tm:+.0f} ms ({sent}), {t['metronomo']['pct_ate_80ms']:g}% a ±80 ms")
        L.append("        " + " · ".join(extra))
    if r.get("ritmo"):
        rt = r["ritmo"]
        L.append(f" Ritmo: perfeito {rt['perfeito']} · bom {rt['bom']} · ok {rt['ok']} · fora {rt['fora']}"
                 f" · {rt['pct_bom']}% no tempo")
    d = r.get("dinamica", {})
    if d.get("vel_media") is not None:
        s = f" Dinâmica: velocity média {d['vel_media']:g} (mín {d['vel_min']}, máx {d['vel_max']}) · irregularidade (CV) {d['cv_pct']:g}%"
        if "vel_media_MD" in d and "vel_media_ME" in d:
            s += f" · MD {d['vel_media_MD']:g} / ME {d['vel_media_ME']:g}"
        L.append(s)
    a = r.get("articulacao", {})
    partes = []
    for nome in ("legato", "staccato"):
        if a.get(nome):
            partes.append(f"{nome} {a[nome]['pct_ok']:g}% ok (duração média {a[nome]['razao_media']:g}× o valor)")
    if a.get("pedal_usado"):
        partes.append("pedal usado (articulação não medida nas notas com pedal)")
    if partes:
        L.append(" Articulação: " + " · ".join(partes))
    if r.get("duracao"):
        du = r["duracao"]
        L.append(f" Duração: {du['ok']}/{du['n']} no valor ({du['pct_ok']:g}%) · curtas {du['curtas']} · longas {du['longas']}"
                 + (f" · {du['com_pedal']} com pedal (medido o que soa)" if du.get("com_pedal") else ""))
    if r.get("maos"):
        m = r["maos"]
        L.append(f" Mãos juntas: assincronia média {m['assincronia_media_ms']:g} ms (máx {m['assincronia_max_ms']:g})")
    if r.get("acordes"):
        L.append(f" Acordes: notas espalhadas em média {r['acordes']['espalhamento_medio_ms']:g} ms")
    ps = r.get("dedilhado", {}).get("passagens", [])
    if ps:
        itens = []
        for p in ps[:6]:
            at = f"{p['atraso_ms']:+g} ms" if p.get("atraso_ms") is not None else "?"
            itens.append(f"{p['nota']}{'↑' if p['direcao'] == 'sobe' else '↓'}({p['mao']}) {at} {'⚠' if p['suspeita'] else '✓'}")
        L.append(" Passagens do polegar: " + " · ".join(itens))
    if r.get("criterios"):
        L.append(" Critérios: " + " · ".join(f"{_ok(c['ok'])} {c['desc']} [{c['valor']}]" for c in r["criterios"].values()))
    status = "APROVADO ✓" if r["aprovado"] else "ainda não ✗"
    L.append(f" RESULTADO: {status}   (pontuação {r['pontuacao']}/100)")
    if r.get("observacoes"):
        L.append(" Observações:")
        L += [f"  - {o}" for o in r["observacoes"]]
    return "\n".join(L)


# ----------------------------------------------------------------- captura livre
def analise_livre(eventos, grade=None, subdivisao: int = 2):
    """Resumo de uma captura sem exercício definido (tocar livre, peça nova etc.)."""
    toc, pedal = extrair_notas(eventos)
    out = {"tocadas": len(toc)}
    if not toc:
        return out
    out["duracao_s"] = round(toc[-1]["t"] - toc[0]["t"], 2)
    out["extensao"] = f"{nome_pt(min(x['p'] for x in toc))} a {nome_pt(max(x['p'] for x in toc))}"
    v = [x["vel"] for x in toc]
    out["vel_media"], out["vel_min"], out["vel_max"] = _r(_media(v)), min(v), max(v)
    out["pedal_usado"] = bool(pedal)
    onsets = sorted({round(x["t"], 3) for x in toc})
    iois = [b - a for a, b in zip(onsets, onsets[1:]) if b - a > 0.12]
    if iois:
        out["ioi_mediano_s"] = round(st.median(iois), 3)
    if grade and grade.get("t0") is not None:
        spb, lat = grade["spb"], grade.get("latencia_s") or 0.0
        passo = spb / subdivisao
        devs = []
        for t in onsets:
            k = round((t - lat - grade["t0"]) / passo)
            devs.append((t - lat - grade["t0"] - k * passo) * 1000)
        out["vs_grade"] = _stats(devs)
        out["vs_grade"]["subdivisao"] = subdivisao
    out.update(_medidas_sem_gabarito(toc, grade))
    return out


# ----------------------------------------------------------------- captura livre: medidas sem gabarito
DIVISAO_MAOS = 60          # estimativa: Dó central para cima = MD (o relatório diz que é estimativa)
FIGURAS_REL = (0.5, 1.0, 1.5, 2.0, 3.0, 4.0)


def _grupos(toc, janela=0.04):
    """Ataques quase juntos (acorde) viram um grupo: {t, ps, off_max, vel}."""
    gs = []
    for n in sorted(toc, key=lambda x: x["t"]):
        if gs and n["t"] - gs[-1]["t"] <= janela:
            g = gs[-1]
            g["ps"].append(n["p"])
            g["off"] = max(g["off"], n["off"] or n["t"])
            g["notas"].append(n)
        else:
            gs.append({"t": n["t"], "ps": [n["p"]], "off": n["off"] or n["t"], "notas": [n]})
    for g in gs:
        g["ps"] = sorted(set(g["ps"]))
    return gs


def _pulso_global(iois):
    """Pulso mais provável: a mediana dos intervalos 'curtos' (os longos são figuras longas ou paradas)."""
    if not iois:
        return None
    m = st.median(iois)
    curtos = [x for x in iois if x <= 1.6 * m]
    return st.median(curtos) if curtos else m


def _medidas_sem_gabarito(toc, grade=None):
    gs = _grupos(toc)
    out = {"hesitacoes": [], "recomecos": [], "andamento": None, "vel_cv_pct": None, "maos_estimadas": None}
    v = [x["vel"] for x in toc]
    if len(v) >= 2 and _media(v):
        out["vel_cv_pct"] = _r(100 * st.pstdev(v) / _media(v))
    if len(gs) < 4:
        return out
    iois = [b["t"] - a["t"] for a, b in zip(gs, gs[1:])]
    pulso = _pulso_global(iois)

    def onde(k):
        g = gs[k]
        txt = {"t_s": round(g["t"] - gs[0]["t"], 2), "nota_n": k + 1,
               "antes": "+".join(nome_pt(p) for p in gs[k - 1]["ps"]) if k else None,
               "depois": "+".join(nome_pt(p) for p in g["ps"])}
        if grade and grade.get("t0") is not None and grade.get("spb"):
            b = (g["t"] - (grade.get("latencia_s") or 0) - grade["t0"]) / grade["spb"]
            bpc = grade.get("bpc") or 4
            txt["compasso"] = int(b // bpc) + 1
        return txt

    # hesitações: intervalo > 2× o pulso local e o som parou (nota longa segurada não é hesitação)
    paradas = set()
    for k in range(1, len(gs)):
        gap = gs[k]["t"] - gs[k - 1]["t"]
        viz = [x for x in iois[max(0, k - 9):k - 1] if x <= 1.6 * pulso] or [pulso]
        local = st.median(viz)
        silencio = gs[k]["t"] - max(g["off"] for g in gs[max(0, k - 4):k])
        if gap > 2 * local and gap > 0.45 and silencio > 0.35 * gap:
            paradas.add(k)
            out["hesitacoes"].append({**onde(k), "pausa_s": round(gap, 2), "pulso_local_s": round(local, 3)})
    # recomeços: parou e voltou a tocar um trecho que já tinha tocado (3+ grupos iguais, recentes)
    for k in sorted(paradas):
        seq = [tuple(g["ps"]) for g in gs[k:k + 3]]
        if len(seq) < 3:
            continue
        for i in range(max(0, k - 24), k):
            if [tuple(g["ps"]) for g in gs[i:i + 3]] == seq:
                out["recomecos"].append({**onde(k), "voltou_n": k - i,
                                         "trecho": " ".join("+".join(nome_pt(p) for p in ps) for ps in seq)})
                break
    # andamento ao longo: cada intervalo dividido pela figura mais provável → duração do pulso
    amostras = []
    for k, x in enumerate(iois, start=1):
        if k in paradas:
            continue
        fig = min(FIGURAS_REL, key=lambda f: abs(x / pulso - f))
        if abs(x / pulso - fig) <= 0.25 * fig:
            amostras.append((gs[k]["t"], x / fig))
    if len(amostras) >= 8:
        n = len(amostras)
        partes = 4 if n >= 16 else 2
        tam = n // partes
        bpms = [round(60 / st.median([a[1] for a in amostras[j * tam:(j + 1) * tam if j < partes - 1 else n]]), 1)
                for j in range(partes)]
        # tendência pela reta (♩ × tempo) com todas as amostras: uma janela ruidosa não vira "acelerou"
        xs, ys = [x[0] for x in amostras], [60 / x[1] for x in amostras]
        # Theil–Sen (mediana das inclinações entre pares): uma figura mal lida não puxa a reta
        incl = st.median([(ys[j] - ys[i]) / (xs[j] - xs[i]) for i in range(len(xs)) for j in range(i + 1, len(xs))
                          if xs[j] - xs[i] > 1e-6] or [0.0])
        my = st.median([y - incl * x for x, y in zip(xs, ys)])
        ini = my + incl * xs[0]
        var = round(100 * incl * (xs[-1] - xs[0]) / ini, 1) if ini else 0.0
        meio = len(ys) // 2
        h1, h2 = st.median(ys[:meio]), st.median(ys[meio:])
        metades = 100 * (h2 - h1) / h1 if h1 else 0.0
        # só é tendência se a reta e as metades concordam (ruído de iniciante não vira "acelerou")
        tendencia = ("acelerou" if var >= 10 and metades >= 4 else
                     "atrasou" if var <= -10 and metades <= -4 else "estável")
        saltos = [abs(b - a) for a, b in zip(bpms, bpms[1:])]
        j = saltos.index(max(saltos)) if saltos else 0
        out["andamento"] = {"bpm_por_parte": bpms, "variacao_pct": var,
                            "tendencia": tendencia,
                            "maior_mudanca": f"da parte {j + 1} para a {j + 2} (de {partes})" if saltos else None,
                            "bpm_estimado": round(60 / st.median([a[1] for a in amostras]), 1)}
    # mãos pelo registro (estimativa)
    md = [n for n in toc if n["p"] >= DIVISAO_MAOS]
    me = [n for n in toc if n["p"] < DIVISAO_MAOS]
    if md and me:
        # "juntas": cada nota grave com a aguda mais próxima (até 120 ms) — assincronia de mãos juntas
        dts, ts_md = [], sorted(n["t"] for n in md)
        for n in me:
            perto = min(ts_md, key=lambda t: abs(t - n["t"]))
            if abs(perto - n["t"]) <= 0.12:
                dts.append((perto - n["t"]) * 1000)
        out["maos_estimadas"] = {
            "estimativa": "MD = do Dó central para cima, ME = abaixo (pelo registro; o MIDI não diz a mão)",
            "notas_MD": len(md), "notas_ME": len(me),
            "vel_media_MD": _r(_media([n["vel"] for n in md])), "vel_media_ME": _r(_media([n["vel"] for n in me])),
            "juntas": len(dts), "assincronia_media_ms": _r(_media([abs(x) for x in dts])) if dts else None,
            "quem_atrasa": (None if not dts or abs(_media(dts)) < 15 else ("MD" if _media(dts) > 0 else "ME"))}
    return out


def texto_analise_livre(a: dict) -> str:
    """Relatório legível da captura livre (sem gabarito: medidas do que foi tocado, não certo/errado)."""
    if not a.get("tocadas"):
        return "Captura livre: nenhuma nota."
    L = [f"Captura livre: {a['tocadas']} notas em {a.get('duracao_s')} s ({a.get('extensao')}); "
         f"volume médio {a.get('vel_media')} (CV {a.get('vel_cv_pct')}%)" + (" · pedal usado" if a.get("pedal_usado") else "")]
    an = a.get("andamento")
    if an:
        L.append(f"  Andamento (estimativa sem partitura): ♩≈{an['bpm_estimado']} — {an['tendencia']} "
                 f"({an['variacao_pct']:+}% do começo ao fim; "
                 f"por parte: {' → '.join(str(b) for b in an['bpm_por_parte'])})")
    hs = a.get("hesitacoes") or []
    L.append(f"  Hesitações: {len(hs)}" + ("" if not hs else " — " + "; ".join(
        f"{h['pausa_s']} s antes de {h['depois']} (nota {h['nota_n']}, {h['t_s']} s"
        + (f", c.{h['compasso']}" if h.get("compasso") else "") + ")" for h in hs[:5])))
    rs = a.get("recomecos") or []
    L.append(f"  Recomeços: {len(rs)}" + ("" if not rs else " — " + "; ".join(
        f"aos {r['t_s']} s voltou {r['voltou_n']} notas ({r['trecho']})" for r in rs[:5])))
    m = a.get("maos_estimadas")
    if m:
        L.append(f"  Mãos (estimativa pelo registro): MD {m['notas_MD']} notas vol. {m['vel_media_MD']}, "
                 f"ME {m['notas_ME']} notas vol. {m['vel_media_ME']}"
                 + (f"; juntas {m['juntas']}×, assincronia {m['assincronia_media_ms']} ms"
                    + (f" ({m['quem_atrasa']} atrasa)" if m['quem_atrasa'] else "") if m["juntas"] else ""))
    if a.get("vs_grade"):
        L.append(f"  Contra o clique: desvio médio {a['vs_grade'].get('medio_abs')} ms")
    return "\n".join(L)
