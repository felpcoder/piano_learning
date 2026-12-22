# -*- coding: utf-8 -*-
"""Construção de exercícios: escalas, arpejos, pentacordes, acordes/cadências,
padrões rítmicos (níveis no estilo "tap the rhythm") e peças em arquivo JSON.

Todo exercício é um dict com:
  tipo, titulo, compasso, bpm, anacruse, notas[{b,d,p,nome,mao,dedo,art,din,comp,tempo}],
  dinamicas[], criterios{}, modo ('altura' | 'ritmo'), duracao_b, texto[] (linhas de explicação)
"""
from __future__ import annotations

import json
import os
import math
import random
from pathlib import Path

from teoria import (NOME_GRAU, NOME_MODO, Nota, soletrar, acorde_grau, arpejo, dedilhado_arpejo, dedilhado_escala,
                    escala, ler_duracao, ler_nota, localizar, nome_duracao, parse_linha, tempos_por_compasso,
                    triade_inversoes)

RAIZ = Path(os.path.abspath(__file__)).parent.parent
PASTA_EX = RAIZ / "exercicios"
NOME_MAOS = {"MD": "mão direita", "ME": "mão esquerda", "MJ": "mãos juntas"}
ART = {None: None, "": None, "legato": "leg", "leg": "leg", "staccato": "st", "st": "st"}


def _finalizar(ex: dict) -> dict:
    ex.setdefault("anacruse", 0.0)
    ex.setdefault("dinamicas", [])
    ex.setdefault("criterios", {})
    ex.setdefault("texto", [])
    ex["notas"].sort(key=lambda n: (n["b"], n["p"] if n["p"] is not None else -1))
    for n in ex["notas"]:
        n["comp"], n["tempo"] = localizar(n["b"], ex["compasso"], ex["anacruse"])
    ex["modo"] = "ritmo" if all(n["p"] is None for n in ex["notas"]) else "altura"
    fim = max((n["b"] + n["d"] for n in ex["notas"]), default=0.0)
    bpc = tempos_por_compasso(ex["compasso"])
    ex["duracao_b"] = max(fim, math.ceil((fim - ex["anacruse"]) / bpc - 1e-9) * bpc + ex["anacruse"])
    return ex


def _nota(b, d, nota: Nota | None, mao, dedo=None, art=None, din=None):
    return {"b": round(b, 6), "d": d, "p": nota.midi if nota else None, "nome": nota.en() if nota else None,
            "mao": mao, "dedo": dedo, "art": art, "din": din, "acento": False}


def _dinamica_spans(dinamica: str | None, fim_b: float, meio_b: float, maos: list[str]):
    """'p', 'f', 'mf' (tudo), 'p-f' / 'f-p' (subida/descida), 'cresc-dim', 'md-forte'/'me-forte'."""
    if not dinamica:
        return [], None
    if dinamica in ("md-forte", "me-forte"):
        forte = "MD" if dinamica == "md-forte" else "ME"
        fraca = "ME" if forte == "MD" else "MD"
        return ([{"de_b": 0, "ate_b": fim_b, "tipo": "f", "mao": forte},
                 {"de_b": 0, "ate_b": fim_b, "tipo": "p", "mao": fraca}],
                {"mais_forte": forte, "dif_min": 10})
    if dinamica == "cresc-dim":
        return [{"de_b": 0, "ate_b": meio_b, "tipo": "cresc", "mao": None},
                {"de_b": meio_b, "ate_b": fim_b, "tipo": "dim", "mao": None}], None
    if "-" in dinamica:
        a, b = dinamica.split("-")
        return [{"de_b": 0, "ate_b": meio_b, "tipo": a, "mao": None},
                {"de_b": meio_b, "ate_b": fim_b, "tipo": b, "mao": None}], None
    return [{"de_b": 0, "ate_b": fim_b, "tipo": dinamica, "mao": None}], None


def articulacao_diferente(ex: dict | None) -> str | None:
    """"staccato" ou "MD staccato, ME legato" quando uma mão inteira é em staccato; None no resto (legato é o normal
    da escala). O título não diz a articulação: sem isto, a escala em legato e a em staccato parecem o mesmo exercício."""
    maos = {}
    for n in (ex or {}).get("notas") or []:
        if n.get("p") is not None:
            maos.setdefault(n.get("mao") or "", set()).add(n.get("art") or ex.get("art_padrao"))
    st = [m for m, arts in maos.items() if arts == {"st"}]
    if not st:
        return None
    if len(st) == len(maos):
        return "staccato"
    return ", ".join(f"{m} {'staccato' if m in st else 'legato'}" for m in sorted(maos))


# extensão do piano e limites de cada mão para --oitava/--inicio (fora disso é engano de digitação, não exercício)
PIANO_MIN, PIANO_MAX = 21, 108            # Lá0–Dó8
MAO_MD_MIN, MAO_ME_MAX = 48, 84           # MD não abaixo de Dó3; ME não acima de Dó6


def dedos_por_grau(ton: Nota, modo: str, mao: str) -> list[int] | None:
    """Dedo de cada grau (índice 0 = tônica) no dedilhado padrão CONTÍNUO de 2 oitavas: o padrão do meio, sem o
    5º dedo dos extremos (a tônica do meio usa o polegar). É a regra do `--inicio`: o dedo fica preso à nota."""
    d = dedilhado_escala(ton, modo, 2, mao)
    return d[7:14] if d else None


def construir_escala(tom="C", modo="maior", tipo="escala", oitavas=1, maos="MD", direcao="sobe-desce",
                     figura="e", bpm=60, articulacao=None, art_md=None, art_me=None, dinamica=None,
                     movimento="paralelo", compasso="4/4", inicio=1, oitava=None) -> dict:
    """Escala, arpejo ou pentacorde (5 dedos), mãos separadas ou juntas.

    `inicio` (1–7): começa no grau `inicio` da escala, sobe `oitavas` oitava(s) até a mesma nota e desce; cada nota
    usa o dedo que tem no dedilhado contínuo de 2 oitavas (`dedos_por_grau`). `inicio=1` = a escala de sempre.
    A 1ª nota é a do grau mais perto da tônica de sempre da mão (Sol MD início 5 = Ré4; Dó MD início 5 = Sol3).
    `oitava`: a oitava da primeira nota (com MJ, a da MD; a ME fica uma oitava abaixo, como sempre)."""
    inicio = int(inicio or 1)
    if not 1 <= inicio <= 7:
        raise ValueError(f"--inicio precisa ser um grau de 1 a 7 (veio: {inicio})")
    if inicio != 1 and tipo != "escala":
        raise ValueError(f"--inicio só vale para escala (não para {tipo})")
    if inicio != 1 and movimento == "contrario":
        raise ValueError("--inicio com --movimento contrario não faz sentido (as mãos saem da tônica, uma para "
                         "cada lado): use --inicio só com movimento paralelo")
    base = ler_nota(tom, oitava_padrao=4)
    fig = ler_duracao(figura)
    lista_maos = ["MD", "ME"] if maos == "MJ" else [maos]
    bpc = tempos_por_compasso(compasso)
    notas, texto = [], []
    desloc = None                       # oitavas a somar (--oitava), medido na 1ª mão (MD em MJ)
    primeira = None
    art_padrao = ART[articulacao] if articulacao else ("leg" if tipo in ("escala", "arpejo") else None)
    arts = {"MD": ART[art_md] if art_md else art_padrao, "ME": ART[art_me] if art_me else art_padrao}
    for mao in lista_maos:
        oit = 4 if mao == "MD" else 3
        ton = Nota(base.letra, base.acid, oit)
        if tipo == "escala" and inicio != 1:
            g = inicio - 1                    # a nota do grau mais perto da tônica de sempre (acima ou abaixo)
            larga = escala(Nota(ton.letra, ton.acid, ton.oit - 1), modo, oitavas + 2)
            k0 = g + 7 if larga[g + 7].midi - ton.midi <= 6 else g
            seq = larga[k0:k0 + 7 * oitavas + 1]
            por_grau = dedos_por_grau(ton, modo, mao)
            ded = [por_grau[(g + k) % 7] for k in range(len(seq))] if por_grau else None
        elif tipo == "escala":
            seq = escala(ton, modo, oitavas)
            ded = dedilhado_escala(ton, modo, oitavas, mao)
        elif tipo == "arpejo":
            seq = arpejo(ton, modo, oitavas)
            ded = dedilhado_arpejo(ton, modo, oitavas, mao)
        elif tipo == "pentacorde":
            seq = escala(ton, "maior" if modo == "maior" else "menor", 1)[:5]
            ded = [1, 2, 3, 4, 5] if mao == "MD" else [5, 4, 3, 2, 1]
        else:
            raise ValueError(f"tipo desconhecido: {tipo}")
        if movimento == "contrario" and mao == "ME":
            # ME desce a partir da tônica enquanto a MD sobe
            if tipo == "pentacorde":
                esc = escala(Nota(base.letra, base.acid, oit - 1), "maior" if modo == "maior" else "menor", 1)
                seq = [esc[7 - k] for k in range(5)]
                ded = [1, 2, 3, 4, 5]
            else:
                seq = list(reversed([Nota(n.letra, n.acid, n.oit - oitavas) for n in seq]))
                ded = list(reversed(ded)) if ded else None
        if oitava is not None:
            if desloc is None:
                desloc = int(oitava) - seq[0].oit
            seq = [Nota(n.letra, n.acid, n.oit + desloc) for n in seq]
        if primeira is None:
            primeira = seq[0]
        if inicio != 1 or oitava is not None:
            _conferir_extensao(seq, mao)
        if direcao == "sobe-desce":
            seq = seq + seq[-2::-1]
            ded = (ded + ded[-2::-1]) if ded else None
        for k, nt in enumerate(seq):
            b = k * fig
            d = fig
            if k == len(seq) - 1:
                d = max(fig, math.ceil((b + fig) / bpc - 1e-9) * bpc - b)
            notas.append(_nota(b, d, nt, mao, ded[k] if ded else None, arts[mao]))
        nomes = " ".join(f"{n.pt(False):<4}" for n in seq)
        texto.append(f"  {mao} notas: {nomes}")
        if ded:
            texto.append(f"  {mao} dedos: " + " ".join(f"{x:<4}" for x in ded))
    fim = max(n["b"] + n["d"] for n in notas)
    meio = (len(seq) // 2) * fig if direcao == "sobe-desce" else fim / 2
    spans, equilibrio = _dinamica_spans(dinamica, fim, meio, lista_maos)
    nome_tipo = {"escala": "Escala", "arpejo": "Arpejo", "pentacorde": "Pentacorde (5 dedos)"}[tipo]
    modo_txt = "maior" if modo == "maior" else NOME_MODO.get(modo, modo)
    titulo = (f"{nome_tipo} de {base.pt(False)} {modo_txt} — {NOME_MAOS[maos]}"
              + (f" — {oitavas} oitava{'s' if oitavas > 1 else ''}" if tipo != "pentacorde" else "")
              + (" — movimento contrário" if movimento == "contrario" else "")
              + (f" — começando no {primeira.pt(oitava is not None)}" if inicio != 1
                 else f" — {primeira.pt()}" if oitava is not None else "")
              + f" — ♩={bpm:g} em {nome_duracao(fig)}s")
    extras = []
    if arts["MD"] or arts["ME"]:
        extras.append("articulação: " + ", ".join(f"{m} {'legato' if arts[m] == 'leg' else 'staccato'}"
                                                   for m in lista_maos if arts[m]))
    if dinamica:
        extras.append(f"dinâmica: {dinamica}")
    if extras:
        texto.append("  " + " · ".join(extras))
    ex = {"tipo": "escala" if tipo != "pentacorde" else "tecnica", "titulo": titulo, "compasso": compasso,
          "bpm": bpm, "notas": notas, "dinamicas": spans, "texto": texto, "art_padrao": None,
          "params": {"tom": tom, "modo": modo, "tipo": tipo, "oitavas": oitavas, "maos": maos,
                     "figura": figura, "direcao": direcao, "movimento": movimento}}
    if inicio != 1:
        ex["params"]["inicio"] = inicio
    if oitava is not None:
        ex["params"]["oitava"] = int(oitava)
    ex["criterios"] = {}
    if equilibrio:
        ex["equilibrio"] = equilibrio
    if dinamica:
        ex["criterios"] = {"dinamica_ok": True} if not equilibrio else {"equilibrio_ok": True}
    if maos == "MJ":
        ex["criterios"]["assincronia_media_max_ms"] = 35
    return _finalizar(ex)


def _conferir_extensao(seq: list[Nota], mao: str):
    lo, hi = min(seq, key=lambda n: n.midi), max(seq, key=lambda n: n.midi)
    if lo.midi < PIANO_MIN or hi.midi > PIANO_MAX:
        raise ValueError(f"{mao}: a escala iria de {lo.pt()} a {hi.pt()}, fora do piano (Lá0–Dó8): mude --oitava")
    if mao == "MD" and lo.midi < MAO_MD_MIN:
        raise ValueError(f"MD: a escala desceria até {lo.pt()}, grave demais para a mão direita (limite Dó3): "
                         "suba --oitava")
    if mao == "ME" and hi.midi > MAO_ME_MAX:
        raise ValueError(f"ME: a escala subiria até {hi.pt()}, agudo demais para a mão esquerda (limite Dó6): "
                         "desça --oitava")


def construir_acordes(tom="C", modo="maior", tipo="cadencia", progressao="I IV V I", maos="MD",
                      estilo="bloco", figura="h", bpm=60, conducao=True, compasso="4/4") -> dict:
    """tipo: 'cadencia' (progressão), 'inversoes' (fundamental/1ª/2ª), 'triades' (tríades da escala)."""
    base = ler_nota(tom, oitava_padrao=4)
    fig = ler_duracao(figura)
    ton = Nota(base.letra, base.acid, 4)
    blocos = []   # (rótulo, {mao: (notas, dedos)})
    if tipo == "cadencia":
        graus = progressao.split()
        for g in graus:
            g2 = g
            if conducao:
                g2 = {"IV": "IV64", "V": "V6"}.get(g, g)
            md, dmd, baixo = acorde_grau(ton, modo, g2, "MD")
            me, dme, _ = acorde_grau(ton, modo, g2, "ME")
            rot = f"{NOME_GRAU[g2]}: " + "-".join(n.pt(False) for n in md)
            partes = {}
            if maos in ("MD", "MJ"):
                partes["MD"] = (md, dmd)
            if maos == "ME":
                partes["ME"] = (me, dme)
            if maos == "MJ":
                partes["ME"] = ([baixo], [None])
            blocos.append((rot, partes))
    elif tipo == "inversoes":
        for (md, dmd, nome), (me, dme, _) in zip(triade_inversoes(ton, modo, "MD"), triade_inversoes(ton, modo, "ME")):
            partes = {}
            if maos in ("MD", "MJ"):
                partes["MD"] = (md, dmd)
            if maos in ("ME", "MJ"):
                partes["ME"] = (me, dme)
            blocos.append((f"{nome}: " + "-".join(n.pt(False) for n in md), partes))
    elif tipo == "triades":
        for g in ["I", "ii", "iii", "IV", "V", "vi", "V", "IV", "iii", "ii", "I"]:
            md, dmd, _ = acorde_grau(ton, modo, g, "MD")
            me, dme, _ = acorde_grau(ton, modo, g, "ME")
            partes = {}
            if maos in ("MD", "MJ"):
                partes["MD"] = (md, dmd)
            if maos in ("ME", "MJ"):
                partes["ME"] = (me, dme)
            blocos.append((f"{g}: " + "-".join(n.pt(False) for n in md), partes))
    else:
        raise ValueError(f"tipo de acorde desconhecido: {tipo}")

    notas, texto = [], []
    b = 0.0
    for rot, partes in blocos:
        if estilo == "bloco":
            for mao, (ns, ds) in partes.items():
                for n, dd in zip(ns, ds):
                    notas.append(_nota(b, fig, n, mao, dd))
            b += fig
        else:   # quebrado: 1-3-5-3 em colcheias
            for mao, (ns, ds) in partes.items():
                if len(ns) == 1:
                    notas.append(_nota(b, 2.0, ns[0], mao, ds[0]))
                    continue
                ordem = [0, 1, 2, 1]
                for k, idx in enumerate(ordem):
                    notas.append(_nota(b + 0.5 * k, 0.5, ns[idx], mao, ds[idx]))
            b += 2.0
        dedos = " | ".join(f"{m}: {','.join(str(x) for x in ds if x)}" for m, (ns, ds) in partes.items() if any(ds))
        texto.append(f"  {rot:<34} {dedos}")
    nome_t = {"cadencia": f"Cadência {progressao}", "inversoes": "Inversões da tríade", "triades": "Tríades da escala"}[tipo]
    titulo = (f"{nome_t} — {base.pt(False)} {'maior' if modo == 'maior' else 'menor'} — {NOME_MAOS[maos]}"
              f" — {'bloco' if estilo == 'bloco' else 'quebrado'} — ♩={bpm:g}")
    ex = {"tipo": "acordes", "titulo": titulo, "compasso": compasso, "bpm": bpm, "notas": notas, "texto": texto,
          "params": {"tom": tom, "modo": modo, "tipo": tipo, "progressao": progressao, "maos": maos,
                     "estilo": estilo, "figura": figura}}
    if maos == "MJ":
        ex["criterios"] = {"assincronia_media_max_ms": 40}
    return _finalizar(ex)


# ----------------------------------------------------------------- ritmo
# Células por nível (cumulativas). Estilo "tap the rhythm": figuras novas entram aos poucos.
NIVEIS_RITMO = {
    1: ("Semibreve, mínima e semínima", ["x/q", "x/h", "x/w"]),
    2: ("Pausas de semínima e mínima", ["r/q", "r/h"]),
    3: ("Mínima pontuada; compassos 3/4 e 2/4", ["x/h."]),
    4: ("Colcheias", ["x/e x/e"]),
    5: ("Semínima pontuada + colcheia", ["x/q. x/e"]),
    6: ("Pausa de colcheia, contratempo e síncope", ["r/e x/e", "x/e r/e", "x/e x/q x/e"]),
    7: ("Semicolcheias", ["x/s x/s x/s x/s", "x/e x/s x/s", "x/s x/s x/e"]),
    8: ("Colcheia pontuada + semicolcheia; tercinas", ["x/e. x/s", "x/et x/et x/et"]),
}


def _dur_celula(cel: str) -> float:
    return sum(ler_duracao(t.split("/")[1].rstrip("~'>")) for t in cel.split())


def gerar_ritmo(nivel: int, compasso: str | None = None, compassos: int = 2, rng=None) -> tuple[str, str]:
    rng = rng or random.Random()
    if compasso is None:
        compasso = "4/4" if nivel < 3 else rng.choices(["4/4", "3/4", "2/4"], [6, 3, 1.5])[0]
    bpc = tempos_por_compasso(compasso)
    pesos = []
    for nv in range(1, nivel + 1):
        for cel in NIVEIS_RITMO[nv][1]:
            w = 3.0 if nv == nivel else 1.0
            if cel.startswith("r/"):
                w = 0.6
            pesos.append((cel, w))
    for _ in range(200):
        barras = []
        for _c in range(compassos):
            pos, cels = 0.0, []
            while pos < bpc - 1e-9:
                ops = []
                for cel, w in pesos:
                    L = _dur_celula(cel)
                    if pos + L > bpc + 1e-9:
                        continue
                    if L >= 3 and pos > 0:
                        continue
                    if 1 < L < 3 and abs(pos % 2) > 1e-9:
                        continue
                    ops.append((cel, w))
                cel = rng.choices([c for c, _ in ops], [w for _, w in ops])[0]
                cels.append(cel)
                pos += _dur_celula(cel)
            barras.append(" ".join(cels))
        # cada compasso precisa de pelo menos 2 ataques no total e nenhum compasso só de pausas
        if all("x/" in b for b in barras) and sum(b.count("x/") for b in barras) >= 3:
            return " | ".join(barras), compasso
    return " | ".join(barras), compasso


def construir_ritmo(padrao: str, compasso="4/4", bpm=70, titulo=None, nivel=None) -> dict:
    notas, dinamicas, avisos, fim = parse_linha(padrao, None, compasso)
    ex = {"tipo": "ritmo", "titulo": titulo or f"Leitura rítmica{f' — nível {nivel}' if nivel else ''} — {compasso} — ♩={bpm:g}",
          "compasso": compasso, "bpm": bpm, "notas": notas, "padrao": padrao, "avisos": avisos,
          "nivel": nivel}
    ex = _finalizar(ex)
    bpc = tempos_por_compasso(compasso)
    ex["duracao_b"] = math.ceil(fim / bpc - 1e-9) * bpc
    return ex


# ----------------------------------------------------------------- peças / arquivos
def _rel(caminho: Path) -> str:
    """Caminho relativo à pasta do tutor (ou absoluto, se o arquivo estiver fora dela)."""
    try:
        return str(caminho.resolve().relative_to(RAIZ.resolve())).replace("\\", "/")
    except ValueError:
        return str(caminho).replace("\\", "/")


def achar_arquivo(nome: str) -> Path:
    p = Path(nome)
    if p.exists():
        return p
    for cand in [PASTA_EX / nome, PASTA_EX / f"{nome}.json"]:
        if cand.exists():
            return cand
    achados = list(PASTA_EX.rglob(f"{nome}.json")) or list(PASTA_EX.rglob(f"*{nome}*.json"))
    if len(achados) == 1:
        return achados[0]
    if len(achados) > 1:
        raise FileNotFoundError(f"'{nome}' é ambíguo: " + ", ".join(str(a.relative_to(RAIZ)) for a in achados))
    raise FileNotFoundError(f"exercício '{nome}' não encontrado em {PASTA_EX}")


def carregar_peca(nome: str, compassos: str | None = None) -> dict:
    """Lê um JSON com {titulo, compasso, bpm, anacruse, maos{MD, ME}, criterios, ...}.
    `compassos` = 'a-b' recorta só esse trecho (ex.: '1-4')."""
    caminho = achar_arquivo(nome)
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    comp = dados.get("compasso", "4/4")
    anac = float(dados.get("anacruse", 0))
    notas, dinamicas, avisos = [], [], []
    for mao, linha in dados.get("maos", {}).items():
        ns, ds, av, _ = parse_linha(linha, mao, comp, anac)
        notas += ns
        dinamicas += ds
        avisos += av
    ex = {"tipo": dados.get("tipo", "peca"), "titulo": dados.get("titulo", caminho.stem), "compasso": comp,
          "bpm": dados.get("bpm", 60), "anacruse": anac, "notas": notas, "dinamicas": dinamicas,
          "criterios": dados.get("criterios", {}), "texto": dados.get("texto", []), "avisos": avisos,
          "habilidade": dados.get("habilidade"), "arquivo": _rel(caminho),
          "equilibrio": dados.get("equilibrio"), "art_padrao": ART.get(dados.get("articulacao_padrao"))}
    if not ex["equilibrio"]:
        ex.pop("equilibrio")
    ex = _finalizar(ex)
    if compassos:
        a, b = (int(x) for x in compassos.split("-"))
        bpc = tempos_por_compasso(comp)
        ini = anac + (a - 1) * bpc if a >= 1 else 0.0
        fim = anac + b * bpc
        ex["notas"] = [dict(n, b=round(n["b"] - ini, 6)) for n in ex["notas"] if ini - 1e-9 <= n["b"] < fim - 1e-9]
        ex["dinamicas"] = [dict(s, de_b=max(0, s["de_b"] - ini), ate_b=min(fim, s["ate_b"]) - ini)
                           for s in ex["dinamicas"] if s["ate_b"] > ini and s["de_b"] < fim]
        ex["titulo"] += f" (c. {a}–{b})"
        ex["anacruse"] = 0.0 if a >= 1 else anac
        ex["compasso_inicial"] = a
        ex = _finalizar(ex)
        for n in ex["notas"]:
            n["comp"] += a - 1 if a >= 1 else 0
    return ex


def carregar_habilidades() -> dict:
    p = PASTA_EX / "habilidades.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


# ----------------------------------------------------------------- leitura à primeira vista
def construir_leitura(linha: str, compasso="4/4", bpm=60, mao="MD", titulo=None, nivel=None,
                      armadura: str = "C") -> dict:
    """Partitura curta (altura + ritmo) para ler e tocar com metrônomo."""
    notas, dinamicas, avisos, fim = parse_linha(linha, mao, compasso)
    ex = {"tipo": "leitura", "titulo": titulo or f"Leitura à primeira vista{f' — nível {nivel}' if nivel else ''}"
                                                f" — {compasso} — ♩={bpm:g}",
          "compasso": compasso, "bpm": bpm, "notas": notas, "dinamicas": dinamicas, "avisos": avisos,
          "partitura": linha, "nivel": nivel, "armadura": armadura,
          "criterios": {"erros_max": 0, "faltas_max": 0, "extras_max": 0, "pct_bom_min": 85, "duracao_min_pct": 85}}
    ex = _finalizar(ex)
    bpc = tempos_por_compasso(compasso)
    ex["duracao_b"] = math.ceil(fim / bpc - 1e-9) * bpc
    return ex


ARMADURAS = {"C": {}, "G": {"F": "#"}, "D": {"F": "#", "C": "#"}, "A": {"F": "#", "C": "#", "G": "#"},
             "E": {"F": "#", "C": "#", "G": "#", "D": "#"},
             "F": {"B": "b"}, "Bb": {"B": "b", "E": "b"}, "Eb": {"B": "b", "E": "b", "A": "b"}}
NOME_ARMADURA = {"C": "Dó maior", "G": "Sol maior (1♯)", "D": "Ré maior (2♯)", "A": "Lá maior (3♯)",
                 "E": "Mi maior (4♯)", "F": "Fá maior (1♭)", "Bb": "Si♭ maior (2♭)", "Eb": "Mi♭ maior (3♭)"}
_SEMI = {"#": 1, "b": -1, "": 0}


def notas_da_faixa(de: int, ate: int, armadura: str = "C") -> list[tuple[int, str]]:
    """Notas (midi, nome) da escala da armadura dentro da faixa, em ordem de grau (uma por letra)."""
    from teoria import eh_tecla_preta
    alt = ARMADURAS.get(armadura, {})
    out = []
    for m in range(de - 1, ate + 2):
        if eh_tecla_preta(m):
            continue
        nome = soletrar(m).en()                    # ex.: F4
        letra, oit = nome[0], nome[1:]
        a = alt.get(letra, "")
        mm = m + _SEMI[a]
        if de <= mm <= ate or (a and de <= m <= ate):
            out.append((mm, f"{letra}{a}{oit}"))
    return out


def _alterar(nome: str, rng) -> str:
    """Põe ♯ ou ♭ numa nota natural (sem Mi♯, Si♯, Dó♭, Fá♭)."""
    letra, oit = nome[0], nome[1:]
    op = ([] if letra in "EB" else ["#"]) + ([] if letra in "CF" else ["b"])
    return f"{letra}{rng.choice(op)}{oit}"


def sortear_nomes(n: int, de: int, ate: int, saltos: int = 2, acidentes: str = "nenhum", rng=None,
                  prob_acidente: float = 0.22) -> tuple[list[str], str]:
    """n notas em caminhada por graus (saltos até `saltos` graus). acidentes: nenhum · alguns (♯/♭ soltos)
    · G · D · A · E · F · Bb · Eb (tonalidade com armadura). Devolve (nomes, armadura)."""
    rng = rng or random.Random()
    armadura = acidentes if acidentes in ARMADURAS else "C"
    escala = notas_da_faixa(de, ate, armadura)
    if len(escala) < 3:
        raise ValueError("faixa pequena demais")
    i = rng.randrange(len(escala) // 4, max(len(escala) // 4 + 1, 3 * len(escala) // 4))
    passos = [d for d in range(-saltos, saltos + 1)]
    pesos = [0.4 if d == 0 else (3.0 if abs(d) == 1 else 1.5 / abs(d)) for d in passos]
    nomes = []
    for k in range(n):
        if k:
            for _ in range(20):
                j = i + rng.choices(passos, pesos)[0]
                if 0 <= j < len(escala):
                    break
            i = min(max(j, 0), len(escala) - 1)
        nome = escala[i][1]
        if acidentes == "alguns" and k and rng.random() < prob_acidente:
            nome = _alterar(nome, rng)
        nomes.append(nome)
    return nomes, armadura


def gerar_leitura(nivel: int = 1, de: int = 60, ate: int = 67, compasso: str | None = None, compassos: int = 2,
                  saltos: int = 2, rng=None, acidentes: str = "nenhum", juntas: str = "1") -> tuple[str, str]:
    """Melodia aleatória: o ritmo vem do nível rítmico; as notas andam por grau conjunto e saltos
    de até `saltos` graus (2 = terças, 4 = quintas) dentro da faixa. Acidentes: ver `sortear_nomes`.
    juntas: duplas/triplas (ver `juntar_notas`). A armadura usada fica em gerar_leitura.ultima_armadura."""
    rng = rng or random.Random()
    padrao, comp = gerar_ritmo(nivel, compasso, compassos, rng)
    toks = padrao.split()
    n = sum(1 for t in toks if t.startswith("x/"))
    nomes, armadura = sortear_nomes(n, de, ate, saltos, acidentes, rng)
    gerar_leitura.ultima_armadura = armadura
    nomes = juntar_notas(nomes, juntas, de, ate, armadura, rng)
    it = iter(nomes)
    out = [next(it) + t[1:] if t.startswith("x/") else t for t in toks]
    return " ".join(out), comp


gerar_leitura.ultima_armadura = "C"


# ----------------------------------------------------------------- notas juntas (duplas e triplas)
# juntas: "1" só notas soltas · "12" soltas + algumas duplas · "123" soltas + duplas + triplas
#         "2" só duplas · "3" só triplas · "23" duplas e triplas
JUNTAS = {"1": "só notas soltas", "12": "algumas duplas", "123": "algumas duplas e triplas",
          "2": "só duplas", "23": "duplas e triplas", "3": "só triplas"}
_PROB_JUNTAS = {"1": (1, 0, 0), "12": (0.6, 0.4, 0), "123": (0.5, 0.3, 0.2), "2": (0, 1, 0), "23": (0, 0.5, 0.5),
                "3": (0, 0, 1)}
# dupla: distância em graus da escala (2 = 3ª, 4 = 5ª, 5 = 6ª, 7 = 8ª…) e peso
_DUPLAS = {2: 3.0, 4: 2.0, 5: 1.5, 7: 1.2, 3: 1.0, 1: 0.5, 6: 0.4}
# tripla: tríade da escala no estado fundamental (0-2-4), 1ª inversão (0-2-5) e 2ª inversão (0-3-5)
_TRIPLAS = {(0, 2, 4): 3.0, (0, 2, 5): 1.5, (0, 3, 5): 1.5}


def juntar_notas(nomes: list[str], juntas: str, de: int, ate: int, armadura: str = "C", rng=None) -> list[str]:
    """Transforma parte das notas sorteadas em duplas/triplas (notas tocadas juntas), sempre dentro da
    escala da armadura e da faixa. A nota sorteada é a de baixo do grupo (ou a de cima, se não couber).
    Devolve tokens sem duração: "C4" ou "[C4,E4]" / "[C4,E4,G4]". Nota com acidente solto fica sozinha."""
    juntas = juntas if juntas in _PROB_JUNTAS else "1"
    if juntas == "1":
        return list(nomes)
    rng = rng or random.Random()
    escala = notas_da_faixa(de, ate, armadura)
    idx = {nome: k for k, (_m, nome) in enumerate(escala)}
    p1, p2, p3 = _PROB_JUNTAS[juntas]

    def grupo(i, offs):
        for sinal in (1, -1):                       # para cima a partir da sorteada; se não couber, para baixo
            ks = sorted(i + sinal * o for o in offs) if sinal > 0 else sorted(i - (max(offs) - o) for o in offs)
            if ks[0] >= 0 and ks[-1] < len(escala):
                return "[" + ",".join(escala[k][1] for k in ks) + "]"
        return None

    out, juntou = [], False
    for k, nome in enumerate(nomes):
        tam = rng.choices((1, 2, 3), (p1, p2, p3))[0]
        if not juntou and k == len(nomes) - 1 and p1 < 1:      # garante ao menos um grupo
            tam = 2 if p2 >= p3 else 3
        tok = None
        if tam > 1 and nome in idx:
            formas = {(0, d): w for d, w in _DUPLAS.items()} if tam == 2 else dict(_TRIPLAS)
            while formas and not tok:                # sorteia outra forma se esta não couber na faixa
                offs = rng.choices(list(formas), list(formas.values()))[0]
                tok = grupo(idx[nome], offs)
                formas.pop(offs)
        if tok and p1 == 0 and tok == (out[-1] if out else None):  # evita repetir o mesmo grupo seguido
            alt = grupo(idx[nome], (0, 2)) if tam == 2 else grupo(idx[nome], (0, 2, 4))
            tok = alt or tok
        juntou = juntou or bool(tok)
        out.append(tok or nome)
    return out


# ----------------------------------------------------------------- exercício tirado de música do catálogo
def exercicio_da_musica(fonte: dict, modo: str = "leitura", bpm: float = 60) -> dict:
    """fonte = {"musica": id, "voz": melodia|baixo|MD|ME|MJ, "compassos": "a-b"} (ver musicas.py)."""
    import musicas
    t = musicas.trecho(fonte)
    bpc = tempos_por_compasso(t["compasso"])
    notas = t["notas"]
    if not notas:
        raise ValueError("esse trecho não tem notas nessa voz")
    base = {"dedo": None, "art": None, "acento": False, "din": None}
    if modo == "notas":
        linha = []
        vistos = []
        for n in sorted(notas, key=lambda n: (n["b"], -n["p"] if t["voz"] != "baixo" else n["p"])):
            if vistos and vistos[-1] == n["b"]:
                continue                       # acorde → uma nota (a da linha)
            vistos.append(n["b"])
            linha.append(n["nome"] + "/q")
            if len(vistos) % 4 == 0:
                linha.append("|")
        ex = construir_leitura(" ".join(linha).rstrip(" |") + " |", "4/4", bpm, armadura=t["armadura"])
        ex["titulo"] = f"Só notas — {t['titulo']}"
    elif modo == "ritmo":
        por_b = {}
        for n in notas:
            por_b[n["b"]] = min(por_b.get(n["b"], 99), n["d"])
        ns = [dict(base, b=b, d=d, p=None, nome=None, mao=None) for b, d in sorted(por_b.items())]
        ex = _finalizar({"tipo": "ritmo", "titulo": f"Ritmo — {t['titulo']} — ♩={bpm:g}", "compasso": t["compasso"],
                         "bpm": bpm, "notas": ns, "avisos": [], "nivel": None})
        ex["padrao"] = None
    else:
        ns = [dict(base, b=n["b"], d=n["d"], p=n["p"], nome=n["nome"], mao=n["mao"]) for n in notas]
        ex = _finalizar({"tipo": "leitura", "titulo": f"{t['titulo']} — ♩={bpm:g}", "compasso": t["compasso"],
                         "bpm": bpm, "notas": ns, "avisos": [], "armadura": t["armadura"], "nivel": None,
                         "criterios": {"erros_max": 0, "faltas_max": 0, "extras_max": 0, "pct_bom_min": 85, "duracao_min_pct": 85}})
    ex["duracao_b"] = max(ex.get("duracao_b") or 0, t["n_compassos"] * bpc) if modo != "notas" else ex["duracao_b"]
    ex["fonte"] = dict(fonte)
    ex["bpm_original"] = t["bpm_original"]
    return ex
