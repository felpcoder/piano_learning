"""Catálogo de músicas (MIDIs) → fonte de exercícios.

Fonte: a pasta de músicas do aluno (padrão `../musicas`, ou `pasta_musicas` em config.json), organizada por nível:
  0_iniciante/  1_facil/  2_medio/  3_dificil/  4_especialista/   (o prefixo numérico só ordena)
  Cada peça: "<Compositor> - <Título>.mid" (+ "... - partitura.pdf"); obra com vários movimentos numa subpasta.
  O tutor só LÊ essa pasta. O que ele gera fica em `catalogo/` (dentro do tutor):
  catalogo/catalogo.json        resumo de todas (nível, tonalidade, andamento, extensão, trechos de 4 compassos)
  catalogo/pecas/<id>.json      versão limpa de cada peça (notas na grade, mãos separadas, grafia da tonalidade)

Exercício tirado de peça (campo `fonte` nos parâmetros da página/planos):
  {"modo": "notas"|"ritmo"|"leitura", "fonte": {"musica": "<id>", "voz": "melodia|baixo|melodia+baixo|MD|ME|MJ",
   "compassos": "5-8"}, "bpm": 60}
"""
from __future__ import annotations

import json
import math
import re
import struct
import unicodedata
from collections import Counter
from pathlib import Path

from arquivos import gravar_json

RAIZ = Path(__file__).resolve().parent.parent
MUS = RAIZ / "catalogo" / "pecas"          # cache gerado (uma peça por arquivo)
CATALOGO = RAIZ / "catalogo" / "catalogo.json"


def pasta_fonte() -> Path:
    try:
        cfg = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
        if cfg.get("pasta_musicas"):
            return (RAIZ / cfg["pasta_musicas"]).resolve()
    except (OSError, ValueError):
        pass
    return (RAIZ.parent / "musicas").resolve()


MIDI_DIR = pasta_fonte()
NIVEIS = {"iniciante": "iniciante", "facil": "fácil", "medio": "médio", "dificil": "difícil", "especialista": "especialista", "espec": "especialista"}
ORDEM_NIVEL = ["iniciante", "fácil", "médio", "difícil", "especialista"]


def nivel_da_pasta(nome: str) -> str:
    n = re.sub(r"^\d+[_ -]*", "", _sem_acento(nome).lower())
    return NIVEIS.get(n, n or "sem nível")

GRADE = 0.25                         # semicolcheia
GRADE_TERCINA = 1 / 12               # semicolcheia e tercina de colcheia/semicolcheia
FIGURAS_OK = [4.0, 3.0, 2.0, 1.5, 1.0, 0.75, 2 / 3, 0.5, 1 / 3, 0.25]
NOME_FIG = {4.0: "semibreve", 3.0: "mínima pontuada", 2.0: "mínima", 1.5: "semínima pontuada", 1.0: "semínima",
            0.75: "colcheia pontuada", 0.5: "colcheia", 0.25: "semicolcheia",
            2 / 3: "tercina de semínima", 1 / 3: "tercina de colcheia"}
PRETAS = {1, 3, 6, 8, 10}


# ----------------------------------------------------------------- leitor de MIDI (SMF) sem dependências
def _vlq(d, i):
    v = 0
    while True:
        b = d[i]
        i += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, i


def ler_midi(caminho: Path) -> dict:
    d = Path(caminho).read_bytes()
    if d[:4] != b"MThd":
        raise ValueError("não é um arquivo MIDI")
    hl = struct.unpack(">I", d[4:8])[0]
    _fmt, ntrk, div = struct.unpack(">HHH", d[8:14])
    if div & 0x8000:
        raise ValueError("MIDI com divisão SMPTE não suportado")
    i = 8 + hl
    faixas, tempo, compasso = [], None, None
    for _ in range(ntrk):
        while d[i:i + 4] != b"MTrk":
            i += 1
        ln = struct.unpack(">I", d[i + 4:i + 8])[0]
        j, fim = i + 8, i + 8 + ln
        t, status, nome, abertas, notas = 0, 0, None, {}, []
        while j < fim:
            dt, j = _vlq(d, j)
            t += dt
            b = d[j]
            if b == 0xFF:
                tipo = d[j + 1]
                n, j = _vlq(d, j + 2)
                dados = d[j:j + n]
                j += n
                if tipo == 0x03 and nome is None:
                    nome = dados.decode("latin-1", "replace")
                elif tipo == 0x51 and tempo is None:
                    tempo = 60_000_000 / int.from_bytes(dados, "big")
                elif tipo == 0x58 and compasso is None:
                    compasso = f"{dados[0]}/{2 ** dados[1]}"
                continue
            if b in (0xF0, 0xF7):
                n, j = _vlq(d, j + 1)
                j += n
                continue
            if b & 0x80:
                status = b
                j += 1
            tipo, canal = status & 0xF0, status & 0x0F
            if tipo in (0xC0, 0xD0):
                j += 1
                continue
            a1, a2 = d[j], d[j + 1]
            j += 2
            if tipo == 0x90 and a2 > 0:
                abertas.setdefault((canal, a1), []).append((t, a2))
            elif tipo in (0x80, 0x90):
                pilha = abertas.get((canal, a1))
                if pilha:
                    t0, v = pilha.pop(0)
                    notas.append((t0, a1, v, t - t0, canal))
        faixas.append({"nome": nome or "", "notas": sorted(notas)})
        i = fim
    return {"tpb": div, "bpm": round(tempo or 120.0, 2), "compasso": compasso or "4/4", "faixas": faixas}


# ----------------------------------------------------------------- tonalidade e grafia
MAIORES = {  # armadura → (tônica pc, nº de acidentes, tipo)
    "C": (0, 0, ""), "G": (7, 1, "#"), "D": (2, 2, "#"), "A": (9, 3, "#"), "E": (4, 4, "#"), "B": (11, 5, "#"),
    "F": (5, 1, "b"), "Bb": (10, 2, "b"), "Eb": (3, 3, "b"), "Ab": (8, 4, "b"), "Db": (1, 5, "b"),
    "Gb": (6, 6, "b"),
}
NOME_TOM = {"C": "Dó", "G": "Sol", "D": "Ré", "A": "Lá", "E": "Mi", "B": "Si", "F": "Fá", "Bb": "Si♭", "Eb": "Mi♭",
            "Ab": "Lá♭", "Db": "Ré♭", "Gb": "Sol♭", "F#": "Fá♯", "C#": "Dó♯", "G#": "Sol♯", "D#": "Ré♯", "A#": "Lá♯"}
_ESC = [0, 2, 4, 5, 7, 9, 11]
_SUST = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_BEM = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
_MENOR_REL = {"C": "A", "G": "E", "D": "B", "A": "F#", "E": "C#", "B": "G#", "F": "D", "Bb": "G", "Eb": "C",
              "Ab": "F", "Db": "Bb", "Gb": "Eb"}


def estimar_tonalidade(notas) -> dict:
    pcs = Counter(n["p"] % 12 for n in notas)
    total = sum(pcs.values()) or 1
    melhor = max(MAIORES, key=lambda k: (sum(pcs[(MAIORES[k][0] + s) % 12] for s in _ESC), -MAIORES[k][1]))
    ton = MAIORES[melhor][0]
    dentro = sum(pcs[(ton + s) % 12] for s in _ESC)
    # maior × relativa menor: peso da tônica e da 6ª (tônica da menor) no baixo e no fim
    graves = sorted(notas, key=lambda n: n["b"])
    baixo = Counter(n["p"] % 12 for n in graves if n.get("mao") == "ME") or pcs
    rel = (ton + 9) % 12
    menor = baixo[rel] > baixo[ton] * 1.15
    nome = (f"{NOME_TOM[_MENOR_REL[melhor]]} menor" if menor else f"{NOME_TOM[melhor]} maior")
    n_ac, tipo = MAIORES[melhor][1], MAIORES[melhor][2]
    return {"armadura": melhor, "nome": nome, "relativa": f"{NOME_TOM[melhor]} maior / {NOME_TOM[_MENOR_REL[melhor]]} menor",
            "acidentes_armadura": n_ac, "tipo": tipo, "pct_na_escala": round(100 * dentro / total, 1)}


_LETRA_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_LETRAS = "CDEFGAB"


def _escala_letras(armadura):
    """pc → nome diatônico na tonalidade (ex.: Bb maior: 10 → "Bb", 3 → "Eb")."""
    n_ac, tipo = MAIORES.get(armadura, (0, 0, ""))[1:]
    ordem = "FCGDAEB" if tipo == "#" else "BEADGCF"
    alt = {l: (1 if tipo == "#" else -1) for l in ordem[:n_ac]} if tipo else {}
    return {(_LETRA_PC[l] + alt.get(l, 0)) % 12: l + ("#" if alt.get(l) == 1 else "b" if alt.get(l) == -1 else "")
            for l in _LETRAS}


def soletrar_na_tonalidade(p: int, armadura: str) -> str:
    """Nome em inglês (C#4, Bb3…) coerente com a armadura: notas da escala com a grafia dela; fora da escala,
    sustenido nas tonalidades de ♯ e na sensível da relativa menor (Fá♯ em Sol menor), bemol nas de ♭."""
    pc, oit = p % 12, p // 12 - 1
    dia = _escala_letras(armadura)
    if pc in dia:
        nome = dia[pc]
    else:
        tipo = MAIORES.get(armadura, (0, 0, ""))[2]
        ton = MAIORES.get(armadura, (0, 0, ""))[0]
        sensivel_menor = (ton + 9 + 11) % 12
        abaixo, acima = dia.get((pc - 1) % 12), dia.get((pc + 1) % 12)
        def subir(n):
            return n[0] if n.endswith("b") else n[0] + "#" if len(n) == 1 else None
        def descer(n):
            return n[0] if n.endswith("#") else n[0] + "b" if len(n) == 1 else None
        cand_s = subir(abaixo) if abaixo else None
        cand_b = descer(acima) if acima else None
        quer_sust = tipo == "#" or pc == sensivel_menor or (tipo == "" and pc in (1, 6, 8))
        naturais = [c for c in (cand_s, cand_b) if c and len(c) == 1]
        if naturais:
            nome = naturais[0]                 # bequadro antes de Fá♭ / Mi♯
        else:
            nome = (cand_s if quer_sust else cand_b) or cand_s or cand_b or _SUST[pc]
        if nome in ("E#", "B#", "Fb", "Cb"):
            nome = (_BEM if tipo == "b" else _SUST)[pc]
    if nome.startswith("Cb"):
        oit += 1
    elif nome.startswith("B#"):
        oit -= 1
    return f"{nome}{oit}"


# ----------------------------------------------------------------- limpeza
def _mao_da_faixa(nome: str):
    n = _sem_acento(nome).lower()
    if "direit" in n or "right" in n or n in ("md", "rh"):
        return "MD"
    if "esquerd" in n or "left" in n or n in ("me", "lh"):
        return "ME"
    return None


def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def limpar(midi: dict) -> dict:
    tpb = midi["tpb"]
    brutas = []
    com_notas = [f for f in midi["faixas"] if any(n[4] != 9 for n in f["notas"])]
    medias = {id(f): sum(n[1] for n in f["notas"]) / len(f["notas"]) for f in com_notas}
    tem_nomes = any(_mao_da_faixa(f["nome"]) for f in com_notas)
    for f in midi["faixas"]:
        if tem_nomes:
            mao_f = _mao_da_faixa(f["nome"])
        elif len(com_notas) == 2 and f in com_notas:      # partitura: pauta de cima = MD, de baixo = ME
            outra = [g for g in com_notas if g is not f][0]
            mao_f = "MD" if medias[id(f)] >= medias[id(outra)] else "ME"
        elif f in com_notas and len(com_notas) > 2:
            mao_f = "MD" if medias[id(f)] >= 60 else "ME"
        else:
            mao_f = None
        for t0, p, v, dur, canal in f["notas"]:
            if canal == 9:
                continue
            mao = mao_f or ("MD" if p >= 60 else "ME")
            brutas.append({"b": t0 / tpb, "d": dur / tpb, "p": p, "vel": v, "mao": mao})
    # 1) emenda notas "picadas" (mesma tecla, buraco minúsculo, primeiro pedaço curtíssimo) — só em MIDI
    #    extraído de áudio/vídeo; MIDI de partitura (ataques na grade) tem notas repetidas de verdade.
    na_grade = sum(1 for n in brutas if abs(n["b"] * 12 - round(n["b"] * 12)) < 0.05) / max(1, len(brutas))
    extraido = na_grade < 0.9
    brutas.sort(key=lambda n: (n["mao"], n["p"], n["b"]))
    emendadas, emendas = [], 0
    for n in brutas:
        a = emendadas[-1] if emendadas else None
        if extraido and a and a["mao"] == n["mao"] and a["p"] == n["p"] and n["b"] - (a["b"] + a["d"]) < 0.12 and a["d"] < 0.3:
            a["d"] = n["b"] + n["d"] - a["b"]
            emendas += 1
        else:
            emendadas.append(dict(n))
    # 2) alinha à grade (semicolcheia; com tercinas se a peça tiver)
    fora16 = [n for n in emendadas if abs(n["b"] * 4 - round(n["b"] * 4)) > 0.12]
    tercinas = sum(1 for n in fora16 if abs(n["b"] * 3 - round(n["b"] * 3)) < 0.06 or abs(n["b"] * 6 - round(n["b"] * 6)) < 0.06)
    g = GRADE_TERCINA if tercinas > 0.02 * max(1, len(emendadas)) else GRADE
    movidas, vistas, notas = 0, set(), []
    for n in emendadas:
        q = round(round(n["b"] / g) * g, 4)
        if abs(q - n["b"]) > 0.06:
            movidas += 1
        fim = round(max(q + g, round((n["b"] + n["d"]) / g) * g), 4)
        chave = (n["mao"], q, n["p"])
        if chave in vistas:
            continue
        vistas.add(chave)
        notas.append({"b": q, "d": fim - q, "p": n["p"], "mao": n["mao"]})
    # 3) começa no compasso 1: tira silêncio inicial em compassos inteiros
    bpc = _bpc(midi["compasso"])
    if notas:
        inicio = min(n["b"] for n in notas)
        corte = math.floor(inicio / bpc) * bpc
        for n in notas:
            n["b"] -= corte
    notas.sort(key=lambda n: (n["b"], n["p"]))
    return {"notas": notas, "ajustes": {"brutas": len(brutas), "emendas": emendas, "movidas_mais_de_um_quarto": movidas,
                                        "grade": "tercinas" if g != GRADE else "semicolcheia",
                                        "origem": "extraído (áudio/vídeo)" if extraido else "partitura",
                                        "duplicadas_removidas": len(emendadas) - len(notas)}}


def _bpc(compasso):
    n, d = (compasso or "4/4").split("/")
    return int(n) * 4 / int(d)


# ----------------------------------------------------------------- análise
def _figura(d):
    return min(FIGURAS_OK, key=lambda f: (abs(f - d), -f))


def _linha(notas, voz):
    """Uma nota por ataque: melodia = a mais aguda da MD; baixo = a mais grave da ME."""
    if voz in ("melodia", "baixo"):
        mao = "MD" if voz == "melodia" else "ME"
        por_b = {}
        for n in notas:
            if n["mao"] != mao:
                continue
            a = por_b.get(n["b"])
            if a is None or (n["p"] > a["p"] if voz == "melodia" else n["p"] < a["p"]):
                por_b[n["b"]] = n
        return [dict(x) for x in sorted(por_b.values(), key=lambda n: n["b"])]
    if voz in ("MD", "ME"):
        return [dict(n) for n in notas if n["mao"] == voz]
    return [dict(n) for n in notas]


def _ajustar_duracoes(notas, bpc, inicio_b, legato=False):
    """Duração escrevível: até o próximo ataque da mesma mão, sem cruzar a barra, numa figura padrão.
    legato=True: ignora o fim de nota extraído do vídeo (pouco confiável) e segura até a próxima nota,
    a não ser que o silêncio seja longo (> 2 tempos) — aí é pausa de verdade."""
    por_mao = {}
    for n in notas:
        por_mao.setdefault(n["mao"], []).append(n)
    for ns in por_mao.values():
        ataques = sorted({n["b"] for n in ns})
        prox = {b: (ataques[k + 1] if k + 1 < len(ataques) else None) for k, b in enumerate(ataques)}
        for n in ns:
            lim = n["d"]
            if legato and prox[n["b"]] is None:
                lim = 99.0                                   # última nota: segura até a barra
            if prox[n["b"]] is not None:
                gap = prox[n["b"]] - n["b"]
                lim = gap if (legato and gap <= max(2.0, n["d"] + 0.5)) else min(lim, gap)
            fim_comp = inicio_b + (math.floor((n["b"] - inicio_b) / bpc + 1e-9) + 1) * bpc
            lim = min(lim, fim_comp - n["b"])
            # a maior figura padrão que cabe, e que comece alinhada
            ok = [f for f in FIGURAS_OK if f <= lim + 1e-3]
            n["d"] = ok[0] if ok else GRADE
        # acorde: mesma duração para todas as notas do ataque
        por_b = {}
        for n in ns:
            por_b.setdefault(n["b"], []).append(n)
        for grupo in por_b.values():
            dm = min(x["d"] for x in grupo)
            for x in grupo:
                x["d"] = dm
    return notas


def _stats(notas, bpc, n_comp):
    if not notas:
        return None
    ps = [n["p"] for n in notas]
    por_b = Counter(n["b"] for n in notas)
    figs = Counter(_figura(n["d"]) for n in notas)
    pretas = sum(1 for p in ps if p % 12 in PRETAS)
    sinc = sum(1 for n in notas if min(abs(n["b"] % 1 - x) for x in (0.0, 0.5, 1.0)) > 1e-3)
    return {"notas": len(notas), "de": min(ps), "ate": max(ps), "extensao_semitons": max(ps) - min(ps),
            "teclas_pretas": pretas, "sem_acidentes": pretas == 0, "polifonia_max": max(por_b.values()),
            "notas_por_tempo": round(len(por_b) / (n_comp * bpc), 2),
            "figuras": [NOME_FIG[f] for f in sorted(figs, reverse=True)],
            "semicolcheias": figs.get(0.25, 0) + figs.get(0.75, 0),
            "tercinas": figs.get(1 / 3, 0) + figs.get(2 / 3, 0), "fora_do_tempo_e_contratempo": sinc}


def _dificuldade(s):
    """1 (bem fácil) … 5 (difícil), só para ordenar trechos."""
    if not s:
        return None
    d = 1.0
    d += min(1.5, s["notas_por_tempo"] / 1.5)
    d += 0.6 if s["polifonia_max"] >= 3 else 0.3 if s["polifonia_max"] == 2 else 0
    d += min(1.0, s["teclas_pretas"] / 6)
    d += 0.5 if s["semicolcheias"] or s["tercinas"] else 0
    d += 0.4 if s["extensao_semitons"] > 12 else 0
    return round(min(5.0, d), 1)


def analisar(musica: dict) -> dict:
    bpc = _bpc(musica["compasso"])
    notas = musica["notas"]
    n_comp = max(1, math.ceil(max(n["b"] + n["d"] for n in notas) / bpc - 1e-9))
    trechos = []
    for c0 in range(0, n_comp, 4):
        a, b = c0 + 1, min(n_comp, c0 + 4)
        ini, fim = c0 * bpc, b * bpc
        sel = [n for n in notas if ini - 1e-9 <= n["b"] < fim - 1e-9]
        if not sel:
            continue
        t = {"compassos": f"{a}-{b}"}
        for voz in ("melodia", "baixo", "MD", "ME"):
            ns = _ajustar_duracoes(_linha(sel, voz), bpc, ini)
            s = _stats(ns, bpc, b - a + 1)
            if s:
                s["dificuldade"] = _dificuldade(s)
            t[voz] = s
        t["MJ_sem_acidentes"] = all(n["p"] % 12 not in PRETAS for n in sel)
        trechos.append(t)
    geral = {voz: _stats(_ajustar_duracoes(_linha(notas, voz), bpc, 0.0), bpc, n_comp)
             for voz in ("melodia", "baixo", "MD", "ME")}
    faceis = [t["compassos"] for t in trechos if t.get("melodia") and t["melodia"]["sem_acidentes"]
              and t["melodia"]["dificuldade"] <= 2.5]
    return {"n_compassos": n_comp, "geral": geral, "trechos": trechos, "trechos_faceis_melodia": faceis}


# ----------------------------------------------------------------- catálogo
def titulo_de_arquivo(caminho: Path, base: Path) -> str:
    rel = caminho.relative_to(base)
    t = re.sub(r"\s+", " ", caminho.stem.replace("_", " ")).strip()
    if len(rel.parts) >= 3:                       # obra com movimentos: nível/obra/01 - x.mid
        m = re.match(r"^(\d+)", t)
        return f"{rel.parts[-2]} — {int(m.group(1))}º mov." if m else f"{rel.parts[-2]} — {t}"
    return t


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _sem_acento(s).lower()).strip("-")[:60] or "musica"


def _pdf_de(caminho: Path):
    for c in (caminho.with_name(caminho.stem + " - partitura.pdf"), *caminho.parent.glob("*partitura*.pdf")):
        if c.is_file():
            return str(c)
    return None


def importar(caminho: Path, base: Path | None = None) -> dict:
    base = base or caminho.parent
    midi = ler_midi(caminho)
    limpo = limpar(midi)
    titulo = titulo_de_arquivo(caminho, base)
    rel = caminho.relative_to(base)
    nivel = nivel_da_pasta(rel.parts[0]) if len(rel.parts) > 1 else "sem nível"
    compositor = titulo.split(" - ")[0].strip() if " - " in titulo else ""
    if compositor and nivel_da_pasta(compositor) == nivel:
        compositor = ""                           # "Iniciante - 05 Ode…": prefixo é o nível, não o compositor
    mus = {"id": slug(titulo), "titulo": titulo, "compositor": compositor, "nivel": nivel, "arquivo": str(caminho),
           "partitura_pdf": _pdf_de(caminho), "bpm": midi["bpm"], "compasso": midi["compasso"],
           "faixas": [f["nome"] for f in midi["faixas"] if f["notas"]], "ajustes": limpo["ajustes"]}
    ton = estimar_tonalidade(limpo["notas"])
    for n in limpo["notas"]:
        n["nome"] = soletrar_na_tonalidade(n["p"], ton["armadura"])
    mus["tonalidade"] = ton
    mus["notas"] = limpo["notas"]
    mus["analise"] = analisar(mus)
    mus["duracao_s"] = round(mus["analise"]["n_compassos"] * _bpc(mus["compasso"]) * 60 / mus["bpm"])
    return mus


def atualizar_catalogo(base: Path | None = None) -> list[dict]:
    base = Path(base or MIDI_DIR)
    MUS.mkdir(parents=True, exist_ok=True)
    itens, erros, ids = [], [], set()
    arquivos = sorted(f for f in base.rglob("*") if f.suffix.lower() in (".mid", ".midi") and f.is_file())
    for f in arquivos:
        try:
            m = importar(f, base)
        except Exception as e:
            erros.append({"arquivo": str(f.relative_to(base)), "erro": str(e)})
            continue
        k, base_id = 2, m["id"]
        while m["id"] in ids:
            m["id"] = f"{base_id}-{k}"
            k += 1
        ids.add(m["id"])
        gravar_json(MUS / f"{m['id']}.json", m)
        a = m["analise"]
        itens.append({"id": m["id"], "titulo": m["titulo"], "compositor": m["compositor"], "nivel": m["nivel"],
                      "arquivo": m["arquivo"], "partitura_pdf": m["partitura_pdf"], "bpm": m["bpm"],
                      "compasso": m["compasso"], "compassos": a["n_compassos"], "duracao_s": m["duracao_s"],
                      "tonalidade": m["tonalidade"]["nome"], "armadura": m["tonalidade"]["armadura"],
                      "acidentes_armadura": m["tonalidade"]["acidentes_armadura"],
                      "melodia": a["geral"]["melodia"], "baixo": a["geral"]["baixo"],
                      "trechos_faceis_melodia": a["trechos_faceis_melodia"], "ajustes": m["ajustes"]})
    for velho in MUS.glob("*.json"):
        if velho.stem not in ids:
            velho.unlink()                     # peça que saiu da pasta
    ordem = {n: i for i, n in enumerate(ORDEM_NIVEL)}
    itens.sort(key=lambda m: (ordem.get(m["nivel"], 9), m["titulo"].lower()))
    gravar_json(CATALOGO, {"fonte": str(base), "musicas": itens, "erros": erros})
    return itens


def carregar_musica(ident: str) -> dict:
    f = (MUS / f"{ident}.json").resolve()
    if MUS.resolve() not in f.parents or not f.is_file():
        raise ValueError(f"música '{ident}' não está no catálogo (rode ./piano catalogo)")
    return json.loads(f.read_text(encoding="utf-8"))


def listar() -> list[dict]:
    if not CATALOGO.exists():
        return []
    return json.loads(CATALOGO.read_text(encoding="utf-8")).get("musicas", [])


# ----------------------------------------------------------------- exercício a partir de um trecho
def _intervalo(compassos, n_comp):
    if not compassos:
        return 1, min(4, n_comp)
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", str(compassos))
    if not m:
        raise ValueError("compassos no formato '5-8'")
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    if not 1 <= a <= b <= n_comp:
        raise ValueError(f"compassos fora da música (1–{n_comp})")
    return a, b


def _oitava_para(ns, centro_lo, centro_hi):
    """Desloca uma linha em oitavas até a mediana cair entre centro_lo e centro_hi (mesmas notas, outra oitava)."""
    if not ns:
        return 0
    med = sorted(n["p"] for n in ns)[len(ns) // 2]
    k = 0
    while med + 12 * k < centro_lo:
        k += 1
    while med + 12 * k > centro_hi:
        k -= 1
    return k


def _ajustar_oitava(ns, ajustar=True) -> dict:
    """Melodia/baixo na oitava confortável (a mesma regra da página). Devolve {mão: oitavas deslocadas}."""
    feito = {}
    if not ajustar:
        return feito
    for mao, lo, hi in (("MD", 62, 76), ("ME", 45, 57)):
        grupo = [n for n in ns if n["mao"] == mao]
        k = _oitava_para(grupo, lo, hi)
        if k:
            feito[mao] = k
            for n in grupo:
                n["p"] += 12 * k
    return feito


def trecho(fonte: dict) -> dict:
    """Notas (b relativo ao início do trecho), compasso, bpm original, título, armadura.
    fonte: musica, voz (melodia|baixo|melodia+baixo|MD|ME|MJ), compassos "a-b",
    grade (padrão: a da peça; 0.5 = simplifica para colcheias), oitava (true = ajusta à pauta, padrão para melodia/baixo)."""
    mus = carregar_musica(fonte["musica"])
    bpc = _bpc(mus["compasso"])
    a, b = _intervalo(fonte.get("compassos"), mus["analise"]["n_compassos"])
    ini, fim = (a - 1) * bpc, b * bpc
    voz = fonte.get("voz") or "melodia"
    grade = float(fonte["grade"]) if fonte.get("grade") else None
    sel, vistos = [], set()
    for n in mus["notas"]:
        if not (ini - 1e-9 <= n["b"] < fim - 1e-9):
            continue
        q = dict(n, b=round(round(n["b"] / grade) * grade, 4)) if grade else dict(n)
        if q["b"] >= fim - 1e-9:
            continue
        chave = (q["mao"], q["b"], q["p"])
        if chave not in vistos:
            vistos.add(chave)
            sel.append(q)
    if voz == "melodia+baixo":
        ns = _linha(sel, "melodia") + _linha(sel, "baixo")
    else:
        ns = _linha(sel, voz)
    simples = voz in ("melodia", "baixo", "melodia+baixo")
    deslocou = bool(_ajustar_oitava(ns, fonte.get("oitava", simples)))
    for n in ns:
        n["nome"] = soletrar_na_tonalidade(n["p"], mus["tonalidade"]["armadura"])
    ns = _ajustar_duracoes(ns, bpc, ini, legato=simples or (grade or 0) >= 0.5)
    for n in ns:
        n["b"] = round(n["b"] - ini, 4)
    nome_voz = {"melodia": "melodia (MD)", "baixo": "baixo (ME)", "melodia+baixo": "melodia + baixo (MJ simples)",
                "MD": "mão direita", "ME": "mão esquerda", "MJ": "mãos juntas (arranjo)"}.get(voz, voz)
    return {"notas": sorted(ns, key=lambda n: (n["b"], n["p"])), "compasso": mus["compasso"],
            "bpm_original": mus["bpm"], "n_compassos": b - a + 1,
            "titulo": f"{mus['titulo']} — c.{a}–{b} — {nome_voz}" + (" (oitava ajustada)" if deslocou else ""),
            "armadura": mus["tonalidade"]["armadura"], "voz": voz, "musica": mus["id"]}


# ----------------------------------------------------------------- notas de cada compasso (catalogo --mostrar --notas)
FIG_SIMBOLO = {4.0: "𝅝", 3.0: "𝅗𝅥.", 2.0: "𝅗𝅥", 1.5: "♩.", 1.0: "♩", 0.75: "♪.", 2 / 3: "♩³", 0.5: "♪", 1 / 3: "♪³",
               0.25: "𝅘𝅥𝅯"}
LEGENDA_FIG = ("𝅝 semibreve · 𝅗𝅥 mínima · ♩ semínima · ♪ colcheia · 𝅘𝅥𝅯 semicolcheia · . pontuada · ³ tercina · "
               "~ ligadura · 𝄽 pausa")
VOZES_NOTAS = ("melodia", "baixo", "MD", "ME")


def _figuras(d):
    """Duração em figuras escrevíveis (a maior que cabe primeiro): 2,5 → [2, 0,5]."""
    out, resto = [], d
    while resto > 1e-3:
        f = next((f for f in sorted(FIG_SIMBOLO, reverse=True) if f <= resto + 1e-3), None)
        if f is None:
            break
        out.append(f)
        resto -= f
    return out


def _vozes_pedidas(vozes):
    out = []
    for v in vozes:
        for x in {"MJ": ("MD", "ME"), "melodia+baixo": ("melodia", "baixo")}.get(v, (v,)):
            if x not in VOZES_NOTAS:
                raise ValueError(f"voz '{x}' desconhecida (use {', '.join(VOZES_NOTAS)}, MJ ou melodia+baixo)")
            if x not in out:
                out.append(x)
    return out


def notas_por_compasso(ident: str, vozes=("MD", "ME"), compassos=None) -> dict:
    """Notas de cada compasso por voz, como a página mostra o trecho: mesmas vozes do `"fonte"` e, em melodia/baixo,
    a mesma oitava ajustada (calculada sobre os compassos pedidos). Duração = até o próximo ataque da mesma linha
    (melodia/baixo seguram até a próxima nota, como na página); nota que passa da barra vira ligadura (~); os
    buracos são pausas. `igual_a` = compasso anterior com as mesmas notas e o mesmo ritmo naquela voz."""
    mus = carregar_musica(ident)
    bpc = _bpc(mus["compasso"])
    n_comp = mus["analise"]["n_compassos"]
    a, b = _intervalo(compassos or f"1-{n_comp}", n_comp)
    arm = mus["tonalidade"]["armadura"]
    from teoria import ler_nota
    out = {"id": mus["id"], "titulo": mus["titulo"], "compasso": mus["compasso"], "de": a, "ate": b, "vozes": []}
    for voz in _vozes_pedidas(vozes):
        ns = _linha(mus["notas"], voz)
        simples = voz in ("melodia", "baixo")
        no_trecho = [n for n in ns if (a - 1) * bpc - 1e-9 <= n["b"] < b * bpc - 1e-9]
        k = _oitava_para(no_trecho, *((62, 76) if voz in ("melodia", "MD") else (45, 57))) if simples else 0
        ataques = sorted({n["b"] for n in ns})
        prox = {x: (ataques[i + 1] if i + 1 < len(ataques) else None) for i, x in enumerate(ataques)}
        grupos = {}
        for n in ns:
            grupos.setdefault(n["b"], []).append(n["p"] + 12 * k)
        eventos = []
        for x in ataques:
            d = min(n["d"] for n in ns if n["b"] == x)
            gap = prox[x]
            if gap is not None:
                gap -= x
                d = gap if (simples and gap <= max(2.0, d + 0.5)) else min(d, gap)
            nomes = [ler_nota(soletrar_na_tonalidade(p, arm)).pt() for p in sorted(grupos[x])]
            eventos.append((x, d, nomes))
        # linha do tempo da voz, cortada nas barras (ligadura na nota que passa)
        segs = {c: [] for c in range(1, n_comp + 1)}
        cursor = 0.0
        for x, d, nomes in eventos + [(n_comp * bpc, 0.0, None)]:
            if x > cursor + 1e-6:
                _cortar(segs, bpc, cursor, x - cursor, None)
            if nomes:
                _cortar(segs, bpc, x, d, nomes)
            cursor = max(cursor, x + d)
        linhas, vistos = [], {}
        for c in range(1, b + 1):
            chave = tuple((round(s_["t"], 3), round(s_["d"], 3), tuple(s_["notas"] or ()), s_["liga_antes"],
                           s_["liga_depois"]) for s_ in segs.get(c, []))
            so_pausa = all(s_["notas"] is None for s_ in segs.get(c, []))
            igual = vistos.get(chave) if not so_pausa else None
            if chave not in vistos and not so_pausa:
                vistos[chave] = c
            if c >= a:
                linhas.append({"c": c, "itens": segs.get(c, []), "igual_a": igual,
                               "texto": "  ".join(_texto_seg(s_) for s_ in segs.get(c, []))})
        out["vozes"].append({"voz": voz, "oitava_ajustada": k or None, "compassos": linhas})
    return out


def _cortar(segs, bpc, b, d, nomes):
    """Põe um evento (nota/acorde ou pausa) nos compassos, cortando na barra."""
    fim, primeiro = b + d, True
    while b < fim - 1e-6:
        c = int(math.floor(b / bpc + 1e-9)) + 1
        ate = min(fim, c * bpc)
        if c in segs:
            segs[c].append({"t": round(b - (c - 1) * bpc + 1, 4), "d": round(ate - b, 4), "notas": nomes,
                            "liga_antes": bool(nomes) and not primeiro, "liga_depois": bool(nomes) and ate < fim - 1e-6})
        b, primeiro = ate, False


def _texto_seg(s_):
    figs = _figuras(s_["d"]) or [s_["d"]]
    if s_["notas"] is None:
        return "  ".join(f"𝄽 {FIG_SIMBOLO.get(f, _fmt_t(f))}" for f in figs)
    nome = s_["notas"][0] if len(s_["notas"]) == 1 else "[" + " ".join(s_["notas"]) + "]"
    fig = "~".join(FIG_SIMBOLO.get(f, _fmt_t(f)) for f in figs)
    return f"{'~' if s_['liga_antes'] else ''}{nome} {fig}{'~' if s_['liga_depois'] else ''}"


def _fmt_t(x):
    return f"{round(x, 2):g}t"


def texto_notas_por_compasso(r: dict) -> str:
    L = [f"{r['titulo']}  [{r['id']}] — notas por compasso, c.{r['de']}–{r['ate']} ({r['compasso']})",
         f"  figuras: {LEGENDA_FIG}"]
    for v in r["vozes"]:
        if v["oitava_ajustada"]:
            k = v["oitava_ajustada"]
            L.append(f"  {v['voz']}: oitava ajustada {'+' if k > 0 else ''}{k} (como a página mostra estes compassos)")
    largura = max(len(v["voz"]) for v in r["vozes"])
    for i in range(r["ate"] - r["de"] + 1):
        for v in r["vozes"]:
            ln = v["compassos"][i]
            txt = ln["texto"] or "—"
            igual = f"   (= c.{ln['igual_a']})" if ln["igual_a"] else ""
            L.append(f"  c.{ln['c']:<3} {v['voz']:<{largura}}  {txt}{igual}")
    return "\n".join(L)
