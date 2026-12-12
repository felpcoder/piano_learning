# -*- coding: utf-8 -*-
"""Desenho em texto: pauta (claves de Sol/Fá/dupla), teclado e grade rítmica.

Só usa caracteres comuns (ASCII + ─ █ ▲ ● ·) para funcionar em qualquer terminal.
"""
from __future__ import annotations

import os
import sys

from teoria import eh_tecla_preta, soletrar, tempos_por_compasso

LINHAS = {"sol": [30, 32, 34, 36, 38], "fa": [18, 20, 22, 24, 26],
          "dupla": [18, 20, 22, 24, 26, 30, 32, 34, 36, 38]}
ROTULO_CLAVE = {"sol": "Clave de Sol", "fa": "Clave de Fá", "dupla": "Pauta dupla (Sol + Fá)"}

COR = os.environ.get("NO_COLOR") is None and (os.name == "nt" or sys.stdout.isatty())
_C = {"verde": "\033[32m", "vermelho": "\033[31m", "amarelo": "\033[33m", "azul": "\033[36m",
      "negrito": "\033[1m", "fim": "\033[0m", "cinza": "\033[90m"}


def cor(txt: str, nome: str) -> str:
    return f"{_C[nome]}{txt}{_C['fim']}" if COR else txt


def _precisa_suplementar(p: int, q: int, linhas: list[int]) -> bool:
    """Há linha suplementar na posição p para uma nota na posição q?"""
    if p % 2:
        return False
    topo, base = max(linhas), min(linhas)
    if q > topo:
        return topo < p <= q
    if q < base:
        return q <= p < base
    # no vão da pauta dupla (Si3, Dó4, Ré4): só o Dó4 tem linha própria
    return p == q and p not in linhas


def pauta(colunas, clave: str = "sol", largura: int = 5, rotulos: list[str] | None = None,
          margem_extra: bool = True) -> str:
    """Desenha uma pauta. `colunas`: lista de Nota, lista de Notas (acorde) ou None (vazio)."""
    linhas = LINHAS[clave]
    cols = [[] if c is None else (c if isinstance(c, list) else [c]) for c in colunas]
    if margem_extra:
        cols = [[]] + cols + [[]]
        if rotulos is not None:
            rotulos = [""] + list(rotulos) + [""]
    posicoes = [n.pos for c in cols for n in c]
    topo = max(linhas + posicoes) + 1
    base = min(linhas + posicoes) - 1
    margem = {32: " (Sol4) ", 24: "  (Fá3) "}
    if clave == "sol":
        margem = {32: " (Sol4) "}
    elif clave == "fa":
        margem = {24: "  (Fá3) "}
    saida = []
    centro = largura // 2
    for p in range(topo, base - 1, -1):
        linha_pauta = p in linhas
        txt = margem.get(p, " " * 8)
        for c in cols:
            cel = ["─" if linha_pauta else " "] * largura
            if not linha_pauta and any(_precisa_suplementar(p, n.pos, linhas) for n in c):
                meia = 1 if largura >= 4 else 0
                for k in range(centro - meia, centro + meia + 1):
                    cel[k] = "─"
            for n in c:
                if n.pos == p:
                    cel[centro] = "o"
                    if n.acid:
                        cel[centro - 1] = {1: "#", -1: "b", 2: "x", -2: "d"}[n.acid]
            txt += "".join(cel)
        saida.append(txt.rstrip())
    if rotulos is not None:
        txt = " " * 8
        for r in rotulos:
            txt += str(r)[:largura].center(largura)
        saida.append(txt.rstrip())
    return "\n".join(saida)


def teclado(de: int = 48, ate: int = 84, marcas: dict[int, str] | None = None) -> str:
    """Teclado de `de` a `ate` (MIDI). `marcas`: {midi: símbolo} (ex.: '▲' ou o número do dedo).
    Marcas de teclas pretas aparecem acima delas; das brancas, abaixo das letras."""
    marcas = marcas or {}
    while eh_tecla_preta(de):
        de -= 1
    while eh_tecla_preta(ate):
        ate += 1
    brancas = [m for m in range(de, ate + 1) if not eh_tecla_preta(m)]
    largura = 2 * len(brancas)
    m_pretas, pretas, letras, m_brancas, oitavas = ([" "] * largura for _ in range(5))
    for i, m in enumerate(brancas):
        n = soletrar(m)
        letras[2 * i] = n.letra
        if n.letra == "C":
            oitavas[2 * i] = str(n.oit)
        if m in marcas:
            m_brancas[2 * i] = marcas[m]
        if m + 1 <= ate and eh_tecla_preta(m + 1) and 2 * i + 1 < largura:
            pretas[2 * i + 1] = "█"
            if m + 1 in marcas:
                m_pretas[2 * i + 1] = marcas[m + 1]
    linhas = []
    if any(c != " " for c in m_pretas):
        linhas.append("  " + "".join(m_pretas))
    linhas += ["  " + "".join(pretas), "  " + "".join(letras)]
    if any(c != " " for c in m_brancas):
        linhas.append("  " + "".join(m_brancas))
    linhas.append("  " + "".join(oitavas) + "   (números de oitava: 4 = Dó central)")
    return "\n".join(x.rstrip() for x in linhas)


def clave_para(midis: list[int]) -> str:
    """Escolhe a clave que mostra essas notas com menos linhas suplementares."""
    if all(m >= 57 for m in midis):
        return "sol"
    if all(m <= 64 for m in midis):
        return "fa"
    return "dupla"


# ---------------------------------------------------------------- ritmo
def _resolucao(notas) -> int:
    fr = set()
    for n in notas:
        for v in (n["b"], n["b"] + n["d"]):
            fr.add(round(v - int(v + 1e-9), 4))
    if any(abs(f - 1 / 3) < 0.01 or abs(f - 2 / 3) < 0.01 for f in fr):
        return 3
    if any(abs(f - 0.25) < 0.01 or abs(f - 0.75) < 0.01 for f in fr):
        return 4
    if any(abs(f - 0.5) < 0.01 for f in fr):
        return 2
    return 1


SILABAS = {1: ["{n}"], 2: ["{n}", "e"], 3: ["{n}", ".", "."], 4: ["{n}", ".", "e", "."]}
LARG = {1: 4, 2: 4, 3: 3, 4: 3}


def grade_ritmo(notas, compasso="4/4", n_compassos: int | None = None, marcas: dict | None = None,
                extras_b: list[float] | None = None, deslocamento: float = 0.0) -> str:
    """Grade rítmica estilo "step sequencer".

    ● = ataque  ─ = segura  · = silêncio (pausa).  `marcas`: {b: símbolo} p/ mostrar resultado.
    """
    bpc = tempos_por_compasso(compasso)
    res = _resolucao(notas)
    w = LARG[res]
    if n_compassos is None:
        fim = max((n["b"] + n["d"] for n in notas), default=bpc)
        n_compassos = max(1, int(-(-(fim - 1e-9) // bpc)))
    slots = int(round(n_compassos * bpc * res))
    estado = ["·"] * slots
    for n in notas:
        s0 = int(round((n["b"] - deslocamento) * res))
        s1 = int(round((n["b"] - deslocamento + n["d"]) * res))
        for s in range(max(0, s0), min(slots, s1)):
            if estado[s] != "●":
                estado[s] = "─"
        if 0 <= s0 < slots:
            estado[s0] = "●"
    por_comp = int(round(bpc * res))
    cont, rit, res_l, ext_l = [], [], [], []
    for c in range(n_compassos):
        a, b, r, e = "", "", "", ""
        for k in range(por_comp):
            s = c * por_comp + k
            tempo, sub = divmod(k, res)
            sil = SILABAS[res][sub].format(n=tempo + 1)
            a += sil.ljust(w)
            b += estado[s].ljust(w)
            bb = round(s / res + deslocamento, 4)
            r += (marcas.get(bb, " ") if marcas else " ").ljust(w)
            e += ("!" if extras_b and any(abs(x - bb) < 0.5 / res for x in extras_b) else " ").ljust(w)
        cont.append(a.rstrip().ljust(por_comp * w - 1))
        rit.append(b.rstrip().ljust(por_comp * w - 1))
        res_l.append(r.rstrip().ljust(por_comp * w - 1))
        ext_l.append(e.rstrip().ljust(por_comp * w - 1))
    out = ["  Contagem │ " + " │ ".join(cont) + " │",
           "  Ritmo    │ " + " │ ".join(rit) + " │"]
    if marcas:
        out.append("  Resultado│ " + " │ ".join(res_l) + " │")
    if extras_b:
        out.append("  Extras   │ " + " │ ".join(ext_l) + " │")
    return "\n".join(out)


def figuras_por_compasso(notas, compasso="4/4", deslocamento: float = 0.0) -> list[str]:
    """Lista legível das figuras (inclui pausas) por compasso."""
    from teoria import nome_duracao
    bpc = tempos_por_compasso(compasso)
    ordenadas = sorted(notas, key=lambda n: n["b"])
    fim = max((n["b"] + n["d"] for n in ordenadas), default=0) - deslocamento
    n_comp = max(1, int(-(-(fim - 1e-9) // bpc)))
    linhas = []
    b = deslocamento
    itens = {i: [] for i in range(n_comp)}
    for n in ordenadas:
        if n["b"] > b + 1e-6:
            itens[int((b - deslocamento) // bpc)].append("pausa de " + nome_duracao(n["b"] - b))
        itens[min(n_comp - 1, int((n["b"] - deslocamento + 1e-9) // bpc))].append(nome_duracao(n["d"]))
        b = n["b"] + n["d"]
    if b < deslocamento + n_comp * bpc - 1e-6:
        itens[n_comp - 1].append("pausa de " + nome_duracao(deslocamento + n_comp * bpc - b))
    for i in range(n_comp):
        linhas.append(f"  c.{i + 1}: " + ", ".join(itens[i]))
    return linhas


# ---------------------------------------------------------------- partitura (altura + ritmo)
_LARG_SLOT = {1: 4, 2: 3, 3: 3, 4: 2}


def partitura(notas, compasso="4/4", clave: str | None = None, anacruse: float = 0.0,
              marcas: dict | None = None, dedos: bool = True, largura_max: int = 100,
              n_compassos: int | None = None) -> str:
    """Pauta com o tempo na horizontal: cada coluna é uma subdivisão do tempo, então a distância
    entre as notas mostra o ritmo. ● = semínima ou menor, o = mínima ou maior, │ = barra de compasso.
    Embaixo: contagem, grade rítmica (● ataque, ─ segura, · pausa), dedos e, se houver, o resultado."""
    from teoria import ler_nota
    ns = [n for n in notas if n.get("p") is not None]
    if clave is None:
        clave = clave_para([n["p"] for n in ns]) if ns else "sol"
    linhas = LINHAS[clave]
    bpc = tempos_por_compasso(compasso)
    res = _resolucao(notas)
    W = _LARG_SLOT[res]
    por_comp = int(round(bpc * res))
    fim = max((n["b"] + n["d"] for n in notas), default=bpc)
    if n_compassos is None:
        n_compassos = max(1, int(-(-(fim - anacruse - 1e-9) // bpc)) + (1 if anacruse else 0))
    inicio = anacruse - bpc if anacruse else 0.0           # o compasso da anacruse começa "antes" do zero
    slots = n_compassos * por_comp
    onsets: dict[int, list] = {}
    estado = ["·"] * slots
    for n in notas:
        s0 = int(round((n["b"] - inicio) * res))
        s1 = int(round((n["b"] - inicio + n["d"]) * res))
        for s in range(max(0, s0), min(slots, s1)):
            if estado[s] != "●":
                estado[s] = "─"
        if 0 <= s0 < slots:
            estado[s0] = "●"
            onsets.setdefault(s0, []).append(n)
    if anacruse:
        for s in range(0, int(round((bpc - anacruse) * res))):
            estado[s] = " "
    soletradas = {id(n): (ler_nota(n["nome"]) if n.get("nome") else soletrar(n["p"])) for n in ns}
    larg_comp = por_comp * W + 1
    por_linha = max(1, (largura_max - 10) // larg_comp)
    saida = []
    for c0 in range(0, n_compassos, por_linha):
        comps = range(c0, min(n_compassos, c0 + por_linha))
        pos_bloco = [soletradas[id(n)].pos for c in comps for k in range(por_comp)
                     for n in onsets.get(c * por_comp + k, []) if n.get("p") is not None]
        topo = max(linhas + pos_bloco) + 1
        base = min(linhas + pos_bloco) - 1
        margem = {"sol": {32: " (Sol4) "}, "fa": {24: "  (Fá3) "}, "dupla": {32: " (Sol4) ", 24: "  (Fá3) "}}[clave]
        for p in range(topo, base - 1, -1):
            linha_pauta = p in linhas
            dentro = min(linhas) <= p <= max(linhas)
            if clave == "dupla" and 26 < p < 30:
                dentro = False
            txt = margem.get(p, " " * 8)
            for c in comps:
                txt += "│" if dentro else " "
                for k in range(por_comp):
                    cel = ["─" if linha_pauta else " "] * W
                    for n in onsets.get(c * por_comp + k, []):
                        if n.get("p") is None:
                            continue
                        nt = soletradas[id(n)]
                        if not linha_pauta and _precisa_suplementar(p, nt.pos, linhas):
                            for i in range(0, min(W, 3)):
                                cel[i] = "─"
                        if nt.pos == p:
                            cel[1 if W > 1 else 0] = "o" if n["d"] >= 2 else "●"
                            if nt.acid and W > 1:
                                cel[0] = {1: "#", -1: "b", 2: "x", -2: "d"}[nt.acid]
                    txt += "".join(cel)
            txt += "│" if dentro else ""
            saida.append(txt.rstrip())

        def linha_abaixo(rotulo, celula):
            t = rotulo.ljust(8)
            for c in comps:
                t += " "
                for k in range(por_comp):
                    t += celula(c * por_comp + k, k).ljust(W)[:W]
            return t.rstrip()

        saida.append(linha_abaixo("Contagem", lambda s, k: SILABAS[res][k % res].format(n=k // res + 1)))
        saida.append(linha_abaixo("Ritmo", lambda s, k: estado[s]))
        if dedos and any(n.get("dedo") for n in notas):
            saida.append(linha_abaixo("Dedos", lambda s, k: "".join(str(n["dedo"]) for n in onsets.get(s, [])
                                                                    if n.get("dedo"))[:W]))
        if marcas:
            saida.append(linha_abaixo("Result.", lambda s, k: marcas.get(round(s / res + inicio, 4), "")))
        saida.append("")
    return "\n".join(saida).rstrip()
