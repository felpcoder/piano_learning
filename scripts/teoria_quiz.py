# -*- coding: utf-8 -*-
"""Teoria respondida no piano: o aluno lê a pergunta e responde TOCANDO.

Tipos de pergunta (semanas 1–2 da ementa: tom/semitom; tríade maior/menor 4+3 / 3+4):
  passo     — "um semitom / um tom ACIMA (ou ABAIXO) de Mi4"   → 1 nota, altura exata
  intervalo — "uma 3ª maior acima de Lá♭3"                       → 1 nota, altura exata
  triade    — "tríade de Ré menor"                                → 3 notas JUNTAS (até 300 ms), qualquer oitava;
              por padrão em estado fundamental (a fundamental embaixo); nota a mais/dobrada = errado
  escala    — "escala de Ré maior pela fórmula T-T-S-T-T-T-S"    → 8 notas subindo, a partir de qualquer Ré

A régua é a pergunta: tocou outra coisa, está errado, e o motivo diz o que era (avaliador rigoroso).
Enarmonia é aceita pela tecla (Fá♯ = Sol♭), mas o retorno mostra a grafia certa.
"""
from __future__ import annotations

import random

from teoria import LETRAS, PC, Nota, escala, ler_nota, soletrar

JANELA_ACORDE_S = 0.30
INTERVALOS = {  # nome → (número, semitons)
    "2m": (2, 1), "2M": (2, 2), "3m": (3, 3), "3M": (3, 4), "4J": (4, 5), "5J": (5, 7),
    "6m": (6, 8), "6M": (6, 9), "7m": (7, 10), "7M": (7, 11), "8J": (8, 12),
}
NOME_INTERVALO = {"2m": "2ª menor", "2M": "2ª maior", "3m": "3ª menor", "3M": "3ª maior", "4J": "4ª justa",
                  "5J": "5ª justa", "6m": "6ª menor", "6M": "6ª maior", "7m": "7ª menor", "7M": "7ª maior",
                  "8J": "8ª justa"}
TRIADES = {"M": ("maior", "3M", "5J"), "m": ("menor", "3m", "5J")}
FORMULA = "T T S T T T S"
TIPOS = ("passo", "intervalo", "triade", "escala")
RAIZES_BRANCAS = ["C", "D", "E", "F", "G", "A", "B"]


def acima(n: Nota, intervalo: str) -> Nota:
    """Nota soletrada um intervalo acima (Lá♭ + 3M = Dó; Mi + 2m = Fá; Si + 2m = Dó)."""
    num, semi = INTERVALOS[intervalo]
    li = LETRAS.index(n.letra) + (num - 1)
    letra, oit = LETRAS[li % 7], n.oit + li // 7
    alvo = n.midi + semi
    return Nota(letra, alvo - (12 * (oit + 1) + PC[letra]), oit)


def _pt(n: Nota, oitava=True) -> str:
    return n.pt(oitava).replace("#", "♯").replace("b", "♭") if n.acid else n.pt(oitava)


def _pt_midi(p: int) -> str:
    a, b = soletrar(p), soletrar(p, bemol=True)
    return _pt(a) if a.acid == 0 else f"{_pt(a)}/{_pt(b)}"


def pergunta(tipo: str, raiz: Nota, **k) -> dict:
    """Monta uma pergunta com a resposta esperada."""
    if tipo == "passo":
        semi = 1 if k.get("passo", 1) == 1 else 2
        direcao = k.get("direcao", "acima")
        alvo_p = raiz.midi + (semi if direcao == "acima" else -semi)
        nome = "semitom" if semi == 1 else "tom"
        return {"tipo": tipo, "texto": f"Toque um {nome} {direcao.upper()} de {_pt(raiz)}", "raiz": raiz.en(),
                "esperado": [alvo_p], "resposta": _pt_midi(alvo_p), "mostrar": [raiz.midi],
                "explicacao": f"{nome} = {semi} tecla{'s' if semi > 1 else ''} vizinha{'s' if semi > 1 else ''} "
                              f"({'contando as pretas' if semi == 1 else 'pulando uma'})"}
    if tipo == "intervalo":
        iv = k.get("intervalo", "3M")
        alvo = acima(raiz, iv)
        return {"tipo": tipo, "texto": f"Toque uma {NOME_INTERVALO[iv]} ACIMA de {_pt(raiz)}", "raiz": raiz.en(),
                "esperado": [alvo.midi], "resposta": _pt(alvo), "mostrar": [raiz.midi],
                "explicacao": f"{NOME_INTERVALO[iv]} = {INTERVALOS[iv][1]} semitons e {INTERVALOS[iv][0]} nomes de nota"}
    if tipo == "triade":
        q = k.get("qualidade", "M")
        nome, i3, i5 = TRIADES[q]
        notas = [raiz, acima(raiz, i3), acima(raiz, i5)]
        return {"tipo": tipo, "texto": f"Toque a tríade de {_pt(raiz, False)} {nome}"
                                       + ("" if not k.get("fundamental", True) else " (estado fundamental)"),
                "raiz": raiz.en(), "esperado": [n.midi for n in notas], "pcs": sorted({n.midi % 12 for n in notas}),
                "nomes": [_pt(n, False) for n in notas],
                "fundamental": k.get("fundamental", True), "resposta": "–".join(_pt(n, False) for n in notas),
                "mostrar": [], "explicacao": f"{nome} = {'4 + 3' if q == 'M' else '3 + 4'} semitons, "
                                             f"{'3ª maior + 3ª menor' if q == 'M' else '3ª menor + 3ª maior'}"}
    if tipo == "escala":
        notas = escala(raiz, "maior", 1)
        return {"tipo": tipo, "texto": f"Toque a escala de {_pt(raiz, False)} maior subindo, pela fórmula {FORMULA}",
                "raiz": raiz.en(), "esperado": [n.midi for n in notas], "nomes": [_pt(n, False) for n in notas],
                "resposta": " ".join(_pt(n, False) for n in notas),
                "mostrar": [], "explicacao": f"maior = {FORMULA} (T = tom, S = semitom)"}
    raise ValueError(f"tipo de pergunta desconhecido: {tipo}")


def gerar(tipos=("passo",), n=10, rng=None, raizes=None, oitava=4, intervalos=None, qualidades=("M", "m"),
          fundamental=True) -> list[dict]:
    """n perguntas sorteadas (determinístico com rng). Não repete a mesma pergunta em seguida (salvo se só
    existir uma: uma raiz, um tipo, uma qualidade)."""
    rng = rng or random.Random()
    tipos = [t for t in tipos if t in TIPOS] or ["passo"]
    raizes = raizes or RAIZES_BRANCAS
    intervalos = intervalos or ["2m", "2M", "3m", "3M", "4J", "5J"]
    out, ultima, repetidas = [], None, 0
    while len(out) < n:
        t = rng.choice(tipos)
        r = ler_nota(rng.choice(raizes), oitava)
        if t == "passo":
            p = pergunta(t, r, passo=rng.choice([1, 2]), direcao=rng.choice(["acima", "abaixo"]))
        elif t == "intervalo":
            p = pergunta(t, r, intervalo=rng.choice(intervalos))
        elif t == "triade":
            p = pergunta(t, r, qualidade=rng.choice(list(qualidades)), fundamental=fundamental)
        else:
            p = pergunta(t, r)
        if p["texto"] == ultima and repetidas < 50:       # só há uma pergunta possível? aí repete
            repetidas += 1
            continue
        ultima, repetidas = p["texto"], 0
        out.append(p)
    return out


# ----------------------------------------------------------------- correção
def corrigir(p: dict, tocadas: list[dict], agora: float | None = None) -> dict:
    """tocadas = ataques desde o começo da tentativa [{t, p}] (t em s). `agora` = relógio atual (para a janela
    do acorde); None = a tentativa terminou. Devolve {"status": esperando|certo|errado, "motivo", "tocado"}."""
    if not tocadas:
        return {"status": "esperando"}
    nomes = " ".join(_pt_midi(x["p"]) for x in tocadas)
    t = p["tipo"]
    if t in ("passo", "intervalo"):
        x = tocadas[0]["p"]
        if x == p["esperado"][0]:
            return {"status": "certo", "tocado": nomes}
        dif = x - ler_nota(p["raiz"]).midi
        return {"status": "errado", "tocado": _pt_midi(x),
                "motivo": f"tocou {_pt_midi(x)} ({abs(dif)} {'semitom' if abs(dif) == 1 else 'semitons'} "
                          f"{'acima' if dif > 0 else 'abaixo'}); era {p['resposta']}. {p['explicacao']}."}
    if t == "triade":
        t0 = tocadas[0]["t"]
        grupo = [x for x in tocadas if x["t"] <= t0 + JANELA_ACORDE_S]
        depois = [x for x in tocadas if x["t"] > t0 + JANELA_ACORDE_S]
        if agora is not None and agora < t0 + JANELA_ACORDE_S and len(grupo) <= 3:
            return {"status": "esperando"}
        ps = [x["p"] for x in grupo]
        tocado = "–".join(_pt_midi(q) for q in sorted(ps))
        if len(ps) < 3 and depois:
            return {"status": "errado", "tocado": nomes,
                    "motivo": f"as notas não vieram juntas ({tocado} e depois {' '.join(_pt_midi(x['p']) for x in depois[:3])}): "
                              f"toque as 3 ao mesmo tempo. Era {p['resposta']}."}
        pcs = {q % 12 for q in ps}
        faltam = [k for k, q in enumerate(p["esperado"]) if q % 12 not in pcs]
        sobram = [q for q in ps if q % 12 not in p["pcs"]]
        if sobram or faltam:
            partes = []
            if sobram:
                partes.append("nota(s) que não são do acorde: " + ", ".join(_pt_midi(q) for q in sobram))
            if faltam:
                partes.append("faltou " + ", ".join(p["nomes"][k] for k in faltam))
            return {"status": "errado", "tocado": tocado,
                    "motivo": f"tocou {tocado}: " + "; ".join(partes) + f". Era {p['resposta']}; {p['explicacao']}."}
        if len(ps) > 3:
            return {"status": "errado", "tocado": tocado,
                    "motivo": f"tocou {len(ps)} notas ({tocado}): a tríade tem 3, sem dobrar nenhuma."}
        if p.get("fundamental") and min(ps) % 12 != p["esperado"][0] % 12:
            return {"status": "errado", "tocado": tocado,
                    "motivo": f"notas certas, mas invertida ({_pt_midi(min(ps))} embaixo): pedi estado fundamental, "
                              f"com {p['nomes'][0]} embaixo."}
        esp = round((max(x["t"] for x in grupo) - t0) * 1000)
        return {"status": "certo", "tocado": tocado, "espalhamento_ms": esp}
    if t == "escala":
        esperado = p["esperado"]
        base = tocadas[0]["p"]
        if base % 12 != esperado[0] % 12:
            return {"status": "errado", "tocado": nomes,
                    "motivo": f"começou em {_pt_midi(base)}; a escala de {p['nomes'][0]} começa no {p['nomes'][0]}."}
        desloc = base - esperado[0]
        for k, x in enumerate(tocadas[:8]):
            if x["p"] != esperado[k] + desloc:
                passo = FORMULA.split()[k - 1] if k else "?"
                return {"status": "errado", "tocado": nomes,
                        "motivo": f"{k + 1}ª nota: tocou {_pt_midi(x['p'])}; era {p['nomes'][k]} "
                                  f"(do {k}º para o {k + 1}º grau é {'um tom' if passo == 'T' else 'um semitom'}: {FORMULA})."}
        if len(tocadas) < 8:
            return {"status": "esperando"}
        return {"status": "certo", "tocado": nomes}
    raise ValueError(t)


def resposta_certa(p: dict, oitava_desloc: int = 0) -> list[int]:
    """As alturas de uma resposta certa (para simulação e testes)."""
    return [q + 12 * oitava_desloc for q in p["esperado"]]


# ----------------------------------------------------------------- sessão (a mesma na página e no terminal)
CRITERIOS_PADRAO = {"acerto_min_pct": 90, "tempo_medio_max_s": 4.0}


class Sessao:
    """Recebe os ataques (t, altura) e conduz as perguntas: certo → próxima; errado → registra a tentativa e
    a mesma pergunta fica (como em `notas`). Tempo de cada pergunta = do momento em que ela apareceu até a
    1ª nota da resposta certa (o tempo de pensar, não o de tocar a escala inteira)."""

    def __init__(self, perguntas: list[dict], criterios: dict | None = None, inicio: float = 0.0, tirados=()):
        self.perguntas = perguntas
        self.crit = {k: v for k, v in dict(CRITERIOS_PADRAO, **(criterios or {})).items()
                     if v is not None and k not in tirados}      # `null` no plano tira até o padrão
        self.idx = 0
        self.marcas = [{"status": "pendente", "tentativas": [], "tempo_s": None, "tocado": None} for _ in perguntas]
        self.buf: list[dict] = []
        self.t_pergunta = inicio
        self.ignorar_ate = float("-inf")

    @property
    def fim(self) -> bool:
        return self.idx >= len(self.perguntas)

    @property
    def atual(self) -> dict | None:
        return None if self.fim else self.perguntas[self.idx]

    def receber(self, t: float, p: int):
        if self.fim or t < self.ignorar_ate:
            return None
        self.buf.append({"t": t, "p": p})
        return self._avaliar(t)

    def tick(self, agora: float):
        """Chame de tempos em tempos: fecha a janela do acorde quando ninguém mais toca."""
        if self.fim or not self.buf:
            return None
        return self._avaliar(agora)

    def _avaliar(self, agora: float):
        per = self.perguntas[self.idx]
        r = corrigir(per, self.buf, agora)
        if r["status"] == "esperando":
            return None
        m = self.marcas[self.idx]
        sobra = 0.15 if per["tipo"] == "triade" else 0.0      # nota atrasada do mesmo acorde não vira resposta
        if r["status"] == "errado":
            m["tentativas"].append({"tocado": r.get("tocado"), "motivo": r.get("motivo")})
            self.buf, self.ignorar_ate = [], agora + sobra       # o resto do acorde errado não vira outra tentativa
            return {"evento": "errado", "idx": self.idx, **r}
        m["status"] = "ok" if not m["tentativas"] else "corrigida"
        m["tempo_s"] = round(max(0.0, self.buf[0]["t"] - self.t_pergunta), 2)
        m["tocado"] = r.get("tocado")
        idx = self.idx
        self.idx += 1
        self.buf, self.t_pergunta, self.ignorar_ate = [], agora, agora + sobra
        return {"evento": "certo", "idx": idx, **r}

    def resultado(self) -> dict:
        n = len(self.perguntas)
        feitas = [m for m in self.marcas if m["status"] != "pendente"]
        certas = sum(1 for m in self.marcas if m["status"] == "ok")
        tempos = [m["tempo_s"] for m in feitas if m["tempo_s"] is not None]
        acerto = round(100 * certas / n, 1) if n else 0.0
        tmed = round(sum(tempos) / len(tempos), 2) if tempos else None
        c = self.crit
        criterios = {
            "acerto_min_pct": {"valor": acerto, "alvo": c["acerto_min_pct"], "ok": acerto >= c["acerto_min_pct"],
                               "desc": f"certas de primeira ≥ {c['acerto_min_pct']}%"},
            "tempo_medio_max_s": {"valor": tmed, "alvo": c["tempo_medio_max_s"],
                                  "ok": tmed is not None and tmed <= c["tempo_medio_max_s"],
                                  "desc": f"tempo médio para responder ≤ {c['tempo_medio_max_s']} s"},
        }
        obs = []
        for per, m in zip(self.perguntas, self.marcas):
            if m["tentativas"]:
                obs.append(f"{per['texto']}: {m['tentativas'][0]['motivo']}")
        lentas = [per["texto"] for per, m in zip(self.perguntas, self.marcas)
                  if m["tempo_s"] is not None and m["tempo_s"] > c["tempo_medio_max_s"] * 1.5]
        if lentas:
            obs.append("Demorou em: " + "; ".join(lentas))
        if len(feitas) < n:
            obs.append(f"Parou antes do fim ({len(feitas)}/{n}).")
        return {"aprovado": len(feitas) == n and all(x["ok"] for x in criterios.values()),
                "acerto_pct": acerto, "tempo_medio_s": tmed, "certas": certas, "total": n,
                "erradas": sum(1 for m in self.marcas if m["tentativas"]), "faltando": n - len(feitas),
                "criterios": criterios, "observacoes": obs}
