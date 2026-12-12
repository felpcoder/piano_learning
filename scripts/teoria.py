# -*- coding: utf-8 -*-
"""Teoria musical do tutor: nomes de notas, escalas, arpejos, acordes, dedilhados
e a mini-linguagem (DSL) usada nos arquivos de exercício.

Puro Python, sem dependências: roda no Python do Windows e no do WSL.

Convenções
- Altura em MIDI (Dó central = C4 = 60). Oitava científica: C4 é o Dó central.
- Tempo em "tempos de semínima" (beats): semínima = 1, colcheia = 0.5 etc.
- Mãos: "MD" (mão direita) e "ME" (mão esquerda).
"""
from __future__ import annotations

import math
import re
import unicodedata

LETRAS = "CDEFGAB"
PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SOLFEJO = {"C": "Dó", "D": "Ré", "E": "Mi", "F": "Fá", "G": "Sol", "A": "Lá", "B": "Si"}
_SOLF_IN = {"do": "C", "re": "D", "mi": "E", "fa": "F", "sol": "G", "la": "A", "si": "B"}
ACID_TXT = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}
_RE_NOTA = re.compile(r"^(do|re|mi|fa|sol|la|si|[a-g])(##|bb|#|b)?(-?\d)?$")


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


class Nota:
    """Nota soletrada (letra + acidente + oitava). Ex.: Nota('F', 1, 4) = Fá#4."""

    __slots__ = ("letra", "acid", "oit")

    def __init__(self, letra: str, acid: int = 0, oit: int = 4):
        self.letra, self.acid, self.oit = letra, acid, oit

    @property
    def midi(self) -> int:
        return 12 * (self.oit + 1) + PC[self.letra] + self.acid

    @property
    def pos(self) -> int:
        """Posição diatônica na pauta (cada linha/espaço = 1). Mi4 = 30 (1ª linha da clave de Sol)."""
        return LETRAS.index(self.letra) + 7 * self.oit

    def pt(self, oitava: bool = True) -> str:
        return SOLFEJO[self.letra] + ACID_TXT[self.acid] + (str(self.oit) if oitava else "")

    def en(self, oitava: bool = True) -> str:
        return self.letra + ACID_TXT[self.acid] + (str(self.oit) if oitava else "")

    def __repr__(self):
        return f"Nota({self.en()})"


def ler_nota(txt: str, oitava_padrao: int | None = None) -> Nota:
    """Aceita 'C4', 'F#3', 'Bb2', 'Dó4', 'Re#3', 'Sib3', 'sol5'."""
    s = sem_acento(txt.strip()).lower().replace("♯", "#").replace("♭", "b")
    m = _RE_NOTA.match(s)
    if not m:
        raise ValueError(f"nota inválida: {txt!r}")
    l, a, o = m.groups()
    letra = _SOLF_IN.get(l, l.upper())
    acid = {None: 0, "#": 1, "##": 2, "b": -1, "bb": -2}[a]
    if o is None:
        if oitava_padrao is None:
            raise ValueError(f"falta a oitava em {txt!r} (ex.: C4)")
        o = oitava_padrao
    return Nota(letra, acid, int(o))


def nota_midi(txt: str) -> int:
    return ler_nota(txt).midi


_SUST = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_BEM = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]


def soletrar(midi: int, bemol: bool = False) -> Nota:
    nome = (_BEM if bemol else _SUST)[midi % 12]
    acid = {"#": 1, "b": -1}.get(nome[1:], 0)
    return Nota(nome[0], acid, midi // 12 - 1)


def nome_pt(midi: int | None, bemol: bool = False) -> str:
    if midi is None:
        return "—"
    return soletrar(midi, bemol).pt()


def eh_tecla_preta(midi: int) -> bool:
    return (midi % 12) in (1, 3, 6, 8, 10)


# ---------------------------------------------------------------- escalas
MODOS = {
    "maior": [2, 2, 1, 2, 2, 2, 1],
    "menor": [2, 1, 2, 2, 1, 2, 2],              # menor natural
    "menor-harmonica": [2, 1, 2, 2, 1, 3, 1],
    "menor-melodica": [2, 1, 2, 2, 2, 2, 1],     # forma ascendente
}
NOME_MODO = {"maior": "maior", "menor": "menor natural", "menor-harmonica": "menor harmônica",
             "menor-melodica": "menor melódica"}


def escala(tonica: Nota, modo: str = "maior", oitavas: int = 1) -> list[Nota]:
    """Notas ascendentes (inclui a tônica do topo), soletradas corretamente."""
    passos = MODOS[modo]
    notas = [tonica]
    li, oit, midi = LETRAS.index(tonica.letra), tonica.oit, tonica.midi
    for k in range(7 * oitavas):
        midi += passos[k % 7]
        li += 1
        if li == 7:
            li, oit = 0, oit + 1
        letra = LETRAS[li]
        notas.append(Nota(letra, midi - (12 * (oit + 1) + PC[letra]), oit))
    return notas


_GRUPO_DO = {"maior": {"C", "G", "D", "A", "E"}, "menor": {"A", "E", "D"}}


def dedilhado_escala(tonica: Nota, modo: str, oitavas: int, mao: str) -> list[int] | None:
    """Dedilhado padrão ascendente (a descida é o inverso). None se o tom não estiver na tabela."""
    tom = tonica.en(False)
    base = "maior" if modo == "maior" else "menor"
    if mao == "MD":
        if base == "maior" and tom == "F":
            return [1, 2, 3, 4, 1, 2, 3] * oitavas + [4]
        if tom in _GRUPO_DO[base]:
            return [1, 2, 3, 1, 2, 3, 4] * oitavas + [5]
        return None
    if tom in _GRUPO_DO[base] or (base == "maior" and tom == "F"):
        return [5, 4, 3, 2, 1, 3, 2] + [1, 4, 3, 2, 1, 3, 2] * (oitavas - 1) + [1]
    return None


def arpejo(tonica: Nota, modo: str = "maior", oitavas: int = 1) -> list[Nota]:
    esc = escala(tonica, "maior" if modo == "maior" else "menor", oitavas)
    return [esc[7 * o + g] for o in range(oitavas) for g in (0, 2, 4)] + [esc[7 * oitavas]]


def dedilhado_arpejo(tonica: Nota, modo: str, oitavas: int, mao: str) -> list[int]:
    if mao == "MD":
        return [1, 2, 3, 5] if oitavas == 1 else [1, 2, 3] * oitavas + [5]
    if oitavas == 1:
        return [5, 3, 2, 1]
    meio = 3 if (modo == "maior" and tonica.en(False) in ("D", "A", "E")) else 4
    return [5, meio, 2] + [1, meio, 2] * (oitavas - 1) + [1]


# ---------------------------------------------------------------- acordes
# graus da escala (0 = tônica); negativos = abaixo da tônica
VOZES = {
    # nome: (graus MD, dedos MD, dedos ME, grau da fundamental)
    "I": ([0, 2, 4], [1, 3, 5], [5, 3, 1], 0),
    "ii": ([1, 3, 5], [1, 3, 5], [5, 3, 1], 1),
    "iii": ([2, 4, 6], [1, 3, 5], [5, 3, 1], 2),
    "IV": ([3, 5, 7], [1, 3, 5], [5, 3, 1], 3),
    "V": ([4, 6, 8], [1, 3, 5], [5, 3, 1], 4),
    "vi": ([5, 7, 9], [1, 3, 5], [5, 3, 1], 5),
    "IV64": ([0, 3, 5], [1, 4, 5], [5, 2, 1], 3),    # IV na 2ª inversão (Dó-Fá-Lá)
    "V6": ([-1, 1, 4], [1, 2, 5], [5, 3, 1], 4),     # V na 1ª inversão (Si-Ré-Sol)
    "V7": ([-1, 3, 4], [1, 4, 5], [5, 2, 1], 4),     # V7 reduzido (Si-Fá-Sol)
}
NOME_GRAU = {"I": "I", "ii": "ii", "iii": "iii", "IV": "IV", "V": "V", "vi": "vi",
             "IV64": "IV (2ª inv.)", "V6": "V (1ª inv.)", "V7": "V7"}


def _escala_larga(tonica: Nota, modo: str) -> list[Nota]:
    """Escala de 4 oitavas começando 2 oitavas abaixo da tônica: tônica = índice 14."""
    return escala(Nota(tonica.letra, tonica.acid, tonica.oit - 2), "maior" if modo == "maior" else "menor-harmonica", 4)


def acorde_grau(tonica: Nota, modo: str, grau: str, mao: str = "MD"):
    """Devolve (notas, dedos, baixo) para o grau no tom. MD na oitava da tônica; ME uma oitava abaixo."""
    graus, dmd, dme, raiz = VOZES[grau]
    esc = _escala_larga(tonica, modo)
    desloc = 14 if mao == "MD" else 7
    notas = [esc[desloc + g] for g in graus]
    baixo = esc[7 + raiz] if raiz <= 2 else esc[raiz]
    return notas, (dmd if mao == "MD" else dme), baixo


def triade_inversoes(tonica: Nota, modo: str, mao: str = "MD"):
    """Fundamental → 1ª → 2ª → fundamental 8ª acima → 2ª → 1ª → fundamental."""
    esc = _escala_larga(tonica, "maior" if modo == "maior" else "menor")
    desloc = 14 if mao == "MD" else 7
    formas = [([0, 2, 4], "fundamental"), ([2, 4, 7], "1ª inversão"), ([4, 7, 9], "2ª inversão"),
              ([7, 9, 11], "fundamental (8ª acima)")]
    dedos_md = {"fundamental": [1, 3, 5], "1ª inversão": [1, 2, 5], "2ª inversão": [1, 3, 5],
                "fundamental (8ª acima)": [1, 3, 5]}
    dedos_me = {"fundamental": [5, 3, 1], "1ª inversão": [5, 3, 1], "2ª inversão": [5, 2, 1],
                "fundamental (8ª acima)": [5, 3, 1]}
    seq = formas + formas[-2::-1]
    out = []
    for graus, nome in seq:
        notas = [esc[desloc + g] for g in graus]
        out.append((notas, (dedos_md if mao == "MD" else dedos_me)[nome], nome))
    return out


# ---------------------------------------------------------------- DSL
DUR_COD = {"w": 4.0, "h": 2.0, "q": 1.0, "e": 0.5, "s": 0.25}
NOME_DUR = {4.0: "semibreve", 3.0: "mínima pontuada", 2.0: "mínima", 1.5: "semínima pontuada",
            1.0: "semínima", 0.75: "colcheia pontuada", 0.5: "colcheia", 0.25: "semicolcheia",
            round(1 / 3, 4): "colcheia de tercina", round(2 / 3, 4): "semínima de tercina"}
DINAMICAS = ["pp", "p", "mp", "mf", "f", "ff"]
_RE_TOKEN = re.compile(
    r"^(?P<alt>\[[^\]]+\]|[^/\s]+)/(?P<dur>\d+(?:\.\d+)?(?:/\d+)?|[whqes]\.?t?)"
    r"(?P<s1>[>'~]*)(?:@(?P<dedos>[\d,]+))?(?P<s2>[>'~]*)$")


def ler_duracao(cod: str) -> float:
    cod = cod.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?/\d+", cod):
        a, b = cod.split("/")
        return float(a) / float(b)
    if re.fullmatch(r"\d+(?:\.\d+)?", cod):
        return float(cod)
    m = re.fullmatch(r"([whqes])(\.?)(t?)", cod)
    if not m:
        raise ValueError(f"duração inválida: {cod!r}")
    d = DUR_COD[m.group(1)]
    if m.group(2):
        d *= 1.5
    if m.group(3):
        d *= 2 / 3
    return d


def nome_duracao(d: float) -> str:
    return NOME_DUR.get(round(d, 4), f"{d:g} tempos")


def ler_compasso(c) -> tuple[int, int]:
    if isinstance(c, (list, tuple)):
        return int(c[0]), int(c[1])
    a, b = str(c).split("/")
    return int(a), int(b)


def tempos_por_compasso(compasso) -> float:
    a, b = ler_compasso(compasso)
    return a * 4.0 / b


def unidade_clique(compasso) -> float:
    """Em compassos compostos (6/8, 9/8, 12/8) o clique cai na semínima pontuada."""
    a, b = ler_compasso(compasso)
    return 1.5 if (b == 8 and a % 3 == 0 and a > 3) else 4.0 / b if b == 8 else 1.0


def localizar(b: float, compasso, anacruse: float = 0.0) -> tuple[int, float]:
    """(compasso 1-based, tempo dentro do compasso 1-based). Anacruse fica no compasso 0."""
    bpc = tempos_por_compasso(compasso)
    x = b - anacruse
    comp = math.floor(x / bpc + 1e-9)
    tempo = x - comp * bpc
    return comp + 1, round(tempo + 1, 3)


def parse_linha(texto: str, mao: str | None, compasso="4/4", anacruse: float = 0.0):
    """Converte uma linha da DSL em notas. Devolve (notas, dinamicas, avisos, duracao_total).

    Tokens: 'C4/q'  'F#3/h.'  '[C3,E3,G3]/h@5,3,1'  'r/q' (pausa)  'x/e' (qualquer tecla)
    sufixos: "'" staccato · '>' acento · '~' ligadura para a próxima nota igual · '@3' dedo
    marcas:  '|' barra · 'pp p mp mf f ff' · 'cresc' 'dim' · '(' ')' = legato (ligadura de expressão)
    """
    bpc = tempos_por_compasso(compasso)
    b = 0.0
    notas, dinamicas, avisos = [], [], []
    din_atual, legato, ligadas = None, False, {}
    span = None
    for tok in texto.replace("\n", " ").split():
        if tok == "|":
            x = b - anacruse
            if x > 1e-6 and abs(x / bpc - round(x / bpc)) > 1e-6:
                c, t = localizar(b, compasso, anacruse)
                avisos.append(f"{mao or ''}: barra fora do lugar (compasso {c}, tempo {t:g})")
            continue
        if tok in DINAMICAS or tok in ("cresc", "dim"):
            if span:
                span["ate_b"] = b
                dinamicas.append(span)
            span = {"de_b": b, "ate_b": None, "tipo": tok, "mao": mao}
            if tok in DINAMICAS:
                din_atual = tok
            continue
        if tok == "(":
            legato = True
            continue
        if tok == ")":
            legato = False
            if notas:
                notas[-1]["fim_ligadura"] = True
            continue
        m = _RE_TOKEN.match(tok)
        if not m:
            raise ValueError(f"token inválido na mão {mao}: {tok!r}")
        alt, d = m.group("alt"), ler_duracao(m.group("dur"))
        suf = (m.group("s1") or "") + (m.group("s2") or "")
        dedos = [int(x) for x in m.group("dedos").split(",")] if m.group("dedos") else []
        if alt.lower() == "r":
            b += d
            continue
        if alt.startswith("["):
            alturas = [ler_nota(x) for x in alt[1:-1].split(",") if x.strip()]
        elif alt.lower() == "x":
            alturas = [None]
        else:
            alturas = [ler_nota(alt)]
        # ligadura de valor: soma a duração na nota anterior
        chave = tuple(a.midi if a else None for a in alturas)
        if chave in ligadas:
            lista = ligadas.pop(chave)
            for n in lista:
                n["d"] += d
            if "~" in suf:
                ligadas[chave] = lista
            b += d
            continue
        novas = []
        for k, a in enumerate(alturas):
            c, t = localizar(b, compasso, anacruse)
            n = {"b": round(b, 6), "d": d, "p": a.midi if a else None, "nome": a.en() if a else None,
                 "mao": mao, "dedo": dedos[k] if k < len(dedos) else None,
                 "art": "st" if "'" in suf else ("leg" if legato else None),
                 "acento": ">" in suf, "din": din_atual, "comp": c, "tempo": t}
            novas.append(n)
        notas.extend(novas)
        if "~" in suf:
            ligadas[chave] = novas
        b += d
    if span:
        span["ate_b"] = b
        dinamicas.append(span)
    x = b - anacruse
    if x > 1e-6 and abs(x / bpc - round(x / bpc)) > 1e-6:
        avisos.append(f"{mao or ''}: a linha não termina em fim de compasso ({b:g} tempos)")
    return notas, dinamicas, avisos, b
