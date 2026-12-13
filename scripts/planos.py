"""Planos de sessão: roteiros que o professor escreve e a página (`./piano web`) executa em loop.

Arquivo `planos/<id>.json`:
{
  "id": "2026-12-15-leitura-do-sol",          (opcional: padrão = nome do arquivo)
  "titulo": "Leitura Dó–Sol com semínimas",
  "aula": "2026-12-15",                       (data da aula em historico/; null = sem aula)
  "habilidade": "LEI-PV1",                    (opcional)
  "comentario": "Texto do professor mostrado antes de começar.",
  "etapas": [
    {"titulo": "Aquecimento", "comentario": "...",
     "exercicio": {"modo": "notas", "de": "C4", "ate": "G4", "n": 8},
     "rodadas": 2, "min_aprovadas": 1},
    {"titulo": "Leitura", "exercicio": {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 2, "bpm": 60},
     "rodadas": 5, "min_aprovadas": 4, "criterios": {"pct_bom_min": 85}},
    {"titulo": "Até passar 3", "exercicio": {...}, "ate_aprovar": true, "min_aprovadas": 3, "max_rodadas": 12}
  ],
  "aceite": {"todas_etapas": true}            (ou {"min_etapas": 2}; opcional "pct_rodadas_min": 80)
}
`exercicio` usa os mesmos campos da página: modo (leitura|notas|ritmo), faixa ou de/ate, acidentes,
nivel, saltos, compasso, compassos, n, bpm, partitura, armadura.
Exercícios de tocar (os mesmos do terminal):
  {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60"}   (escala … | acordes …)
  {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-4", "so_mao": "MD", "bpm": 60}
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PLANOS = RAIZ / "planos"
GRAV = RAIZ / "gravacoes"
HIST = RAIZ / "historico"


def normalizar(p: dict, ident: str | None = None) -> dict:
    p = dict(p)
    p["id"] = p.get("id") or ident
    p.setdefault("titulo", p["id"])
    p.setdefault("aula", None)
    p.setdefault("comentario", "")
    p.setdefault("aceite", {"todas_etapas": True})
    etapas = []
    for k, e in enumerate(p.get("etapas") or []):
        e = dict(e)
        e.setdefault("titulo", f"Etapa {k + 1}")
        e.setdefault("comentario", "")
        e["exercicio"] = dict(e.get("exercicio") or {})
        ate = bool(e.get("ate_aprovar"))
        e["ate_aprovar"] = ate
        n = int(e.get("rodadas") or (0 if ate else 5))
        e["min_aprovadas"] = int(e.get("min_aprovadas") or (math.ceil(0.8 * n) if n else 3))
        e["rodadas"] = n if not ate else 0
        e["max_rodadas"] = int(e.get("max_rodadas") or (max(3 * e["min_aprovadas"], n) if ate else n))
        etapas.append(e)
    p["etapas"] = etapas
    return p


def carregar(ident: str) -> dict:
    f = (PLANOS / f"{ident}.json").resolve()
    if PLANOS.resolve() not in f.parents or not f.is_file():
        raise ValueError(f"plano '{ident}' não existe em planos/")
    return normalizar(json.loads(f.read_text(encoding="utf-8")), f.stem)


def validar(p: dict, construir) -> list[str]:
    """`construir(params)` deve montar o exercício (levanta erro se inválido)."""
    erros = []
    if not p["etapas"]:
        erros.append("sem etapas")
    if p.get("aula") and not _data_ok(p["aula"]):
        erros.append(f"aula '{p['aula']}' não é uma data AAAA-MM-DD")
    for k, e in enumerate(p["etapas"]):
        if e["exercicio"].get("modo", "leitura") not in ("leitura", "notas", "ritmo", "tecnica", "peca"):
            erros.append(f"etapa {k + 1}: modo inválido")
            continue
        try:
            construir(e["exercicio"])
        except Exception as x:
            erros.append(f"etapa {k + 1} ({e['titulo']}): {x}")
        if e["min_aprovadas"] > e["max_rodadas"]:
            erros.append(f"etapa {k + 1}: min_aprovadas > rodadas")
    return erros


def _data_ok(s: str) -> bool:
    try:
        date.fromisoformat(s)
        return True
    except (TypeError, ValueError):
        return False


# ----------------------------------------------------------------- tempo estimado
# Por rodada:  tocar (duração mínima: contagem + compassos no andamento)
#            + ler à primeira vista (s por nota × dificuldade)
#            + ver o resultado (fixo)
# Por etapa:   × rodadas previstas (nas "até aprovar", pela chance de aprovar, que cai com a dificuldade)
# No fim:      × fator do aluno = mediana (tempo real ÷ estimado) das etapas que ele já fez (aprende sozinho).
NOTAS_POR_TEMPO = {1: 0.6, 2: 0.55, 3: 0.55, 4: 1.1, 5: 1.0, 6: 1.1, 7: 1.9, 8: 1.9}
LER_S_POR_NOTA = 0.6         # olhar a nota antes de tocar (primeira vista)
NOTAS_S_POR_NOTA = 2.0       # modo "só notas": o alvo de tempo de resposta
VER_RESULTADO_S = 6.0


def _bpc(compasso):
    n, d = (compasso or "4/4").split("/")
    return int(n) * 4 / int(d)


def dificuldade(ex: dict) -> float:
    d = 1.0
    nivel = int(ex.get("nivel") or 1)
    d += 0.05 * (nivel - 1)
    d += {"alguns": 0.25, "G": 0.15, "F": 0.15, "D": 0.2}.get(ex.get("acidentes") or "nenhum", 0.0)
    d += 0.08 * max(0, int(ex.get("saltos") or 2) - 2)
    faixa = ex.get("faixa") or ""
    if "dupla" in faixa or "ampla" in faixa:
        d += 0.15
    return round(d, 2)


def custo_rodada(ex: dict) -> dict:
    modo = ex.get("modo", "leitura")
    dif = dificuldade(ex)
    if modo == "notas":
        n = int(ex.get("n") or 8)
        tocar, ler = n * 1.0, n * (NOTAS_S_POR_NOTA - 1.0) * dif
    else:
        bpm = float(ex.get("bpm") or 60)
        bpc = _bpc(ex.get("compasso") or "4/4")
        compassos = int(ex.get("compassos") or 2)
        contagem = int(ex.get("contagem") or 1)
        tocar = (compassos + contagem) * bpc * 60.0 / bpm
        n_notas = compassos * bpc * NOTAS_POR_TEMPO.get(int(ex.get("nivel") or 1), 1.0)
        ler = 0.0 if modo == "ritmo" else n_notas * LER_S_POR_NOTA * dif
        if modo == "ritmo":
            ler = compassos * 1.5 * dif            # ler a figura rítmica
    return {"tocar_s": tocar, "ler_s": ler, "resultado_s": VER_RESULTADO_S, "dificuldade": dif,
            "total_s": tocar + ler + VER_RESULTADO_S}


def rodadas_previstas(e: dict) -> float:
    if not e["ate_aprovar"]:
        return e["rodadas"]
    chance = min(0.9, max(0.35, 0.75 / dificuldade(e["exercicio"])))
    return min(e["max_rodadas"], math.ceil(e["min_aprovadas"] / chance))


def fator_aluno() -> dict:
    """Mediana de (real ÷ estimado pelo modelo) nas etapas já feitas; 1.0 até haver 2 amostras."""
    amostras = []
    for f in GRAV.glob("*/*plano-sessao*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for e in d.get("etapas", []):
            real, est = e.get("duracao_s"), e.get("estimado_modelo_s")
            if real and est and (e.get("veredito") or {}).get("concluida"):
                amostras.append(real / est)
    if len(amostras) < 2:
        return {"fator": 1.0, "amostras": len(amostras)}
    amostras.sort()
    m = amostras[len(amostras) // 2] if len(amostras) % 2 else (amostras[len(amostras) // 2 - 1] + amostras[len(amostras) // 2]) / 2
    return {"fator": round(min(2.5, max(0.5, m)), 2), "amostras": len(amostras)}


def estimar(p: dict, fator: dict | None = None) -> dict:
    fator = fator or fator_aluno()
    etapas, modelo, partes = [], [], {"tocar_s": 0.0, "ler_s": 0.0, "resultado_s": 0.0}
    for e in p["etapas"]:
        c = custo_rodada(e["exercicio"])
        r = rodadas_previstas(e)
        bruto = r * c["total_s"]
        modelo.append(round(bruto))
        etapas.append(round(bruto * fator["fator"]))
        for k in partes:
            partes[k] += r * c[k] * fator["fator"]
    total = sum(etapas)
    if p.get("tempo_estimado_min"):                  # o professor pode fixar
        total = int(float(p["tempo_estimado_min"]) * 60)
    return {"total_s": total, "etapas_s": etapas, "etapas_modelo_s": modelo, "fator": fator["fator"],
            "amostras": fator["amostras"], "partes_s": {k: round(v) for k, v in partes.items()},
            "fixado_pelo_professor": bool(p.get("tempo_estimado_min"))}


def fmt_min(seg) -> str:
    if seg is None:
        return "-"
    m = seg / 60
    return f"{m:.0f} min" if m >= 1 else f"{seg:.0f} s"


# ----------------------------------------------------------------- vereditos
def estado_etapa(e: dict, rodadas: list[dict]) -> dict:
    feitas = len(rodadas)
    aprov = sum(1 for r in rodadas if r.get("aprovado"))
    alvo = e["max_rodadas"] if e["ate_aprovar"] else e["rodadas"]
    if e["ate_aprovar"]:
        concluida = aprov >= e["min_aprovadas"] or feitas >= e["max_rodadas"]
    else:
        concluida = feitas >= e["rodadas"]
    return {"feitas": feitas, "aprovadas": aprov, "alvo": alvo, "min_aprovadas": e["min_aprovadas"],
            "concluida": concluida, "passou": aprov >= e["min_aprovadas"]}


def veredito(p: dict, etapas_rodadas: list[list[dict]], completa: bool = True) -> dict:
    est = [estado_etapa(e, r) for e, r in zip(p["etapas"], etapas_rodadas)]
    passaram = sum(1 for s in est if s["passou"])
    ac = p.get("aceite") or {}
    motivos, ok = [], True
    if not completa:
        ok = False
        motivos.append("sessão interrompida antes do fim")
    if ac.get("todas_etapas", "min_etapas" not in ac):
        if passaram < len(est):
            ok = False
            falhas = [p["etapas"][k]["titulo"] for k, s in enumerate(est) if not s["passou"]]
            motivos.append("etapas sem o mínimo de aprovadas: " + ", ".join(falhas))
    if "min_etapas" in ac and passaram < int(ac["min_etapas"]):
        ok = False
        motivos.append(f"só {passaram} etapa(s) aprovada(s); mínimo {ac['min_etapas']}")
    todas = [r for rs in etapas_rodadas for r in rs]
    if ac.get("pct_rodadas_min") is not None and todas:
        pct = 100 * sum(1 for r in todas if r.get("aprovado")) / len(todas)
        if pct < float(ac["pct_rodadas_min"]):
            ok = False
            motivos.append(f"{pct:.0f}% das rodadas aprovadas; mínimo {ac['pct_rodadas_min']}%")
    return {"aprovado": ok, "etapas_aprovadas": passaram, "etapas": est, "motivos": motivos}


def descrever_aceite(p: dict) -> list[str]:
    out = []
    for e in p["etapas"]:
        if e["ate_aprovar"]:
            out.append(f"{e['titulo']}: {e['min_aprovadas']} aprovadas (até {e['max_rodadas']} rodadas)")
        else:
            out.append(f"{e['titulo']}: {e['min_aprovadas']} de {e['rodadas']} rodadas aprovadas")
    ac = p.get("aceite") or {}
    if "min_etapas" in ac:
        out.append(f"Sessão: pelo menos {ac['min_etapas']} etapa(s) aprovada(s)")
    else:
        out.append("Sessão: todas as etapas aprovadas")
    if ac.get("pct_rodadas_min") is not None:
        out.append(f"Sessão: ≥ {ac['pct_rodadas_min']}% de todas as rodadas aprovadas")
    return out


# ----------------------------------------------------------------- listas
def execucoes() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f in sorted(GRAV.glob("*/*plano*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("tipo") != "plano-sessao":
            continue
        out.setdefault(d.get("plano"), []).append({"arquivo": f.relative_to(RAIZ).as_posix(), "quando": d.get("quando"),
                                                   "aprovado": (d.get("veredito") or {}).get("aprovado"),
                                                   "status": d.get("status"), "duracao_s": d.get("duracao_s"),
                                                   "comentario_professor": d.get("comentario_professor")})
    return out


def listar() -> list[dict]:
    ex = execucoes()
    fator = fator_aluno()
    out = []
    for f in sorted(PLANOS.glob("*.json")):
        try:
            p = normalizar(json.loads(f.read_text(encoding="utf-8")), f.stem)
        except Exception as e:
            out.append({"id": f.stem, "titulo": f.stem, "erro": str(e)})
            continue
        ex_p = ex.get(p["id"], [])
        out.append({"id": p["id"], "titulo": p["titulo"], "aula": p["aula"], "habilidade": p.get("habilidade"),
                    "comentario": p["comentario"], "n_etapas": len(p["etapas"]),
                    "etapas": [e["titulo"] for e in p["etapas"]], "aceite": descrever_aceite(p),
                    "execucoes": len(ex_p), "ultima": ex_p[-1] if ex_p else None,
                    "estimativa": estimar(p, fator),
                    "retorno": next((x["comentario_professor"] for x in reversed(ex_p) if x.get("comentario_professor")),
                                    None),
                    "aprovado_alguma_vez": any(x["aprovado"] for x in ex_p)})
    # pendentes primeiro, depois por aula (mais nova primeiro)
    out.sort(key=lambda x: (bool(x.get("aprovado_alguma_vez")), -(int((x.get("aula") or "0").replace("-", "")
                                                                         or 0)), x["id"]))
    return out


def aulas() -> list[str]:
    datas = {f.stem for f in HIST.glob("*.md") if _data_ok(f.stem)}
    datas.add(date.today().isoformat())
    return sorted(datas, reverse=True)
