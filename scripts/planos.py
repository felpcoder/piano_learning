"""Planos de sessão: roteiros que o professor escreve e a página (`./piano web`) executa em loop.

Arquivo `planos/<id>.json`:
{
  "id": "2026-12-15-leitura-do-sol",          (opcional: padrão = nome do arquivo)
  "titulo": "Leitura Dó–Sol com semínimas",
  "aula": "aula 2 - 20261215",                (opcional: id da aula, "aula N - AAAAMMDD"; sem ela, a sessão vai
                                               para a aula gravando na hora; com ela, vale esta mesmo com outra gravando)
  "habilidade": "LEI-PV1",                    (opcional: vale nas etapas sem a sua)
  "degrau": "D2",                             (opcional: D1–D5 da escada de saturação; vale para as etapas
                                               que não tiverem o seu; sem ele fica "não informado")
  "comentario": "Texto do professor mostrado antes de começar.",
  "etapas": [
    {"titulo": "Aquecimento", "comentario": "...",
     "habilidade": "LEI-01", "degrau": "D1",  (opcionais: a habilidade da etapa, senão a do plano; os critérios dela
                                               no catálogo são a régua de cada rodada, em todos os modos — só os
                                               que o modo mede; "criterios" da etapa ainda vencem)
     "conduta": "ensino",                     (ensino | primeira_vista | a_frio | aquecimento — conduta-exercicios.md;
                                               padrão ensino; "primeira_vista": true = sinônimo antigo)
     "explicacao": "...", "instrucoes": ["...", "..."],   (opcionais: troca o texto
                                               "O que é / Como fazer" que aparece antes da partitura)
     "lembretes": ["...", "..."],             (opcional: frases curtas que ficam à vista até durante a rodada)
     "teoria": "...",                         (opcional: explicação teórica, recolhida em "📖 Teoria";
                                               aceita **negrito**, linhas "- item" e quebras de linha)
     "exercicio": {"modo": "notas", "de": "C4", "ate": "G4", "n": 8},
     "rodadas": 2, "min_aprovadas": 1},
    {"titulo": "Leitura", "exercicio": {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 2, "bpm": 60},
     "rodadas": 5, "min_aprovadas": 4, "criterios": {"pct_bom_min": 85}},
                                              ("criterios" da etapa vencem os do exercício e os da habilidade;
                                               `null` tira um critério herdado da habilidade (ou o padrão), ex.:
                                               {"legato_min_pct": null, "staccato_min_pct": 80} num staccato de
                                               habilidade de legato; critério desconhecido = plano inválido)
    {"titulo": "Até passar 3", "exercicio": {...}, "ate_aprovar": true, "min_aprovadas": 3, "max_rodadas": 12},
    {"titulo": "Escala subindo o ♩", "exercicio": {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e"},
     "andamento": {"ini": 44, "alvo": 60, "passo": 4, "limpas": 3, "falhas": 2}, "min_aprovadas": 2}
  ],
  "aceite": {"todas_etapas": true}            (ou {"min_etapas": 2}; opcional "pct_rodadas_min": 80)
}
`exercicio` usa os mesmos campos da página: modo (leitura|notas|ritmo), faixa ou de/ate, acidentes
(nenhum|alguns|G|D|A|E|F|Bb|Eb), juntas (1 soltas|12 algumas duplas|123 duplas e triplas|2 só duplas|23|3 só triplas),
nivel, saltos (1–7 graus: 2 = 3ª, 4 = 5ª, 7 = 8ª), compasso, compassos, n, bpm, partitura, armadura.
Exercícios de tocar (os mesmos do terminal):
  {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60"}   (escala … | acordes …)
  {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-4", "so_mao": "MD", "bpm": 60}
  {"modo": "teoria", "tipos": "passo,triade", "n": 10, "qualidades": "M,m", "fundamental": true, "raizes": "C,D,E"}
      tipos: passo (tom/semitom), intervalo, triade, escala (maior pela fórmula); responde tocando
`andamento` (opcional, qualquer modo com ♩): começa em `ini` (padrão 70% do alvo); `limpas` rodadas aprovadas
seguidas → +`passo`; `falhas` reprovadas seguidas → −`passo` (não abaixo de `piso`; padrão max(30, ini − 3×passo) —
escreva o piso: ♩ lento demais também atrapalha). A etapa vira "até aprovar":
precisa de `min_aprovadas` (padrão = limpas) aprovadas NO ♩ alvo; `max_rodadas` padrão 30.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path

from arquivos import IndiceJson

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
        e["conduta"] = conduta_de(e)
        if e["conduta"] == "a_frio":
            e.setdefault("rodadas", 1)                   # a frio: uma tentativa (validar recusa outra coisa)
        if e.get("andamento"):
            problemas = erros_andamento(e["andamento"])
            if problemas:
                raise ValueError(f"etapa {k + 1} ({e['titulo']}): " + "; ".join(problemas))
            e["andamento"] = normalizar_andamento(e["andamento"])
            e["ate_aprovar"] = True                  # com andamento, a etapa vai até aprovar no ♩ alvo
            e.setdefault("min_aprovadas", e["andamento"]["limpas"])
            e.setdefault("max_rodadas", 30)
        ate = bool(e.get("ate_aprovar"))
        e["ate_aprovar"] = ate
        n = int(e.get("rodadas") or (0 if ate else 5))
        e["min_aprovadas"] = int(e.get("min_aprovadas") or (math.ceil(0.8 * n) if n else 3))
        e["rodadas"] = n if not ate else 0
        e["max_rodadas"] = int(e.get("max_rodadas") or (max(3 * e["min_aprovadas"], n) if ate else n))
        etapas.append(e)
    p["etapas"] = etapas
    return p


# ----------------------------------------------------------------- regra de andamento (ementa/processo)
# "Comece a 60–70% do alvo. Três tentativas limpas seguidas → +4 a +6 BPM. Duas falhas seguidas → volte 4–6 BPM."
# A etapa só é aprovada com rodadas aprovadas NO ♩ ALVO (abaixo dele não conta).
def normalizar_andamento(a: dict) -> dict:
    a = dict(a)
    a["alvo"] = float(a["alvo"])
    a["ini"] = float(a.get("ini") or round(a["alvo"] * 0.7))
    a["passo"] = float(a.get("passo") or 4)
    a["limpas"] = int(a.get("limpas") or 3)
    a["falhas"] = int(a.get("falhas") or 2)
    a["piso"] = float(a.get("piso") or max(30.0, a["ini"] - 3 * a["passo"]))
    return a


def erros_andamento(a: dict) -> list[str]:
    erros = []
    try:
        a = normalizar_andamento(a)
    except (KeyError, TypeError, ValueError):
        return ["andamento precisa de 'alvo' numérico (e opcionais ini, passo, limpas, falhas, piso)"]
    if a["ini"] > a["alvo"]:
        erros.append(f"andamento: ini ({a['ini']:g}) maior que o alvo ({a['alvo']:g})")
    if a["piso"] > a["ini"]:
        erros.append(f"andamento: piso ({a['piso']:g}) maior que ini ({a['ini']:g})")
    if a["passo"] <= 0 or a["limpas"] < 1 or a["falhas"] < 1:
        erros.append("andamento: passo > 0, limpas ≥ 1 e falhas ≥ 1")
    if not (20 <= a["piso"] and a["alvo"] <= 240):
        erros.append("andamento: ♩ entre 20 e 240")
    return erros


def andamento_estado(a: dict, rodadas: list[dict]) -> dict:
    """Aplica a regra às rodadas feitas (cada uma com 'aprovado' e 'bpm') → ♩ da próxima rodada."""
    a = normalizar_andamento(a)
    bpm, limpas, falhas, trilha = a["ini"], 0, 0, []
    for r in rodadas:
        if r.get("aprovado"):
            limpas, falhas = limpas + 1, 0
            if limpas >= a["limpas"] and bpm < a["alvo"]:
                bpm, limpas = min(a["alvo"], bpm + a["passo"]), 0
        else:
            falhas, limpas = falhas + 1, 0
            if falhas >= a["falhas"]:
                bpm, falhas = max(a["piso"], bpm - a["passo"]), 0
        trilha.append(bpm)
    no_alvo = [r for r in rodadas if r.get("bpm") is not None and float(r["bpm"]) >= a["alvo"] - 0.01]
    return {"bpm": bpm, "alvo": a["alvo"], "ini": a["ini"], "limpas_seguidas": limpas, "falhas_seguidas": falhas,
            "trilha": trilha, "aprovadas_no_alvo": sum(1 for r in no_alvo if r.get("aprovado")),
            "bpm_max_aprovado": max((float(r["bpm"]) for r in rodadas if r.get("aprovado") and r.get("bpm")),
                                    default=None)}


def carregar(ident: str) -> dict:
    f = (PLANOS / f"{ident}.json").resolve()
    if PLANOS.resolve() not in f.parents or not f.is_file():
        raise ValueError(f"plano '{ident}' não existe em planos/")
    return normalizar(json.loads(f.read_text(encoding="utf-8")), f.stem)


DEGRAUS = ("D1", "D2", "D3", "D4", "D5")
CONDUTAS = ("ensino", "primeira_vista", "a_frio", "aquecimento")     # conduta-exercicios.md
MODOS_PRIMEIRA_VISTA = ("leitura", "notas", "ritmo")


def conduta_de(e: dict) -> str:
    """Conduta de uma etapa (ou do exercício dentro dela). Sem nada → ensino. "primeira_vista": true = sinônimo."""
    ex = e.get("exercicio") if isinstance(e.get("exercicio"), dict) else {}
    c = e.get("conduta") or ex.get("conduta")
    if c:
        return str(c)
    if e.get("primeira_vista") or ex.get("primeira_vista"):
        return "primeira_vista"
    return "ensino"


def erros_conduta(e: dict, k: int) -> list[str]:
    c, modo, ex = e["conduta"], e["exercicio"].get("modo", "leitura"), e["exercicio"]
    if c not in CONDUTAS:
        return [f"etapa {k + 1}: conduta '{c}' inválida (use {', '.join(CONDUTAS)})"]
    erros = []
    if c == "a_frio":
        if e.get("ate_aprovar") or e.get("andamento") or e.get("rodadas") != 1:
            erros.append(f"etapa {k + 1}: conduta a_frio é UMA tentativa — rodadas = 1, sem ate_aprovar nem andamento")
    if c == "primeira_vista":
        if modo not in MODOS_PRIMEIRA_VISTA:
            erros.append(f"etapa {k + 1}: primeira_vista só em {', '.join(MODOS_PRIMEIRA_VISTA)} (partitura gerada "
                         f"ou trecho de música), não em '{modo}'")
        if ex.get("semente") is not None:
            erros.append(f"etapa {k + 1}: primeira_vista não aceita 'semente' fixa (cada rodada sorteia partitura nova)")
        if (ex.get("fonte") or ex.get("partitura")) and (e.get("ate_aprovar") or e.get("max_rodadas", 1) > 1):
            erros.append(f"etapa {k + 1}: primeira_vista com trecho fixo ('fonte'/'partitura') repete a mesma "
                         "partitura entre rodadas — use 1 rodada (ou uma etapa por trecho)")
    return erros


def criterios_na_etapa(par: dict, e: dict) -> dict:
    """Põe os `criterios` da etapa nos do exercício (`par`), ainda crus: o `null` segue até a montagem, que tira o
    critério herdado ANTES de checar articulação e de chegar ao avaliador. Página e validação usam esta mesma
    função, para o que valida ser o que roda."""
    if e.get("criterios"):
        par["criterios"] = {**(par.get("criterios") or {}), **e["criterios"]}
    return par


def habilidade_da_etapa(p: dict, e: dict) -> str | None:
    """A habilidade que vale numa etapa: a do exercício (avulso), senão a da etapa, senão a do plano."""
    return e["exercicio"].get("habilidade") or e.get("habilidade") or p.get("habilidade")


def _habilidades() -> dict:
    from exercicios import carregar_habilidades
    return carregar_habilidades()


def avisos(p: dict) -> list[str]:
    """Avisos da validação (não impedem o plano)."""
    out = []
    for k, e in enumerate(p["etapas"]):
        if (e.get("degrau") or p.get("degrau")) == "D5" and e.get("conduta") != "a_frio":
            out.append(f"etapa {k + 1} ({e['titulo']}): degrau D5 sem conduta a_frio — o teste de retenção vale "
                       "a frio (conduta-exercicios.md)")
    return out


def validar(p: dict, construir) -> list[str]:
    """`construir(params)` deve montar o exercício (levanta erro se inválido)."""
    erros = []
    if not p["etapas"]:
        erros.append("sem etapas")
    if p.get("aula") and not aula_ok(p["aula"]):
        erros.append(f"aula '{p['aula']}' não é um id de aula ({FORMATO_AULA})")
    if p.get("degrau") is not None and p["degrau"] not in DEGRAUS:
        erros.append(f"degrau '{p['degrau']}' inválido (use {', '.join(DEGRAUS)})")
    for k, e in enumerate(p["etapas"]):
        if e["exercicio"].get("modo", "leitura") not in ("leitura", "notas", "ritmo", "tecnica", "peca", "teoria"):
            erros.append(f"etapa {k + 1}: modo inválido")
            continue
        try:
            par = dict(e["exercicio"])
            hab = habilidade_da_etapa(p, e)             # como a página monta: a da etapa, senão a do plano
            if hab:
                par["habilidade"] = hab
                if hab not in _habilidades():
                    erros.append(f"etapa {k + 1} ({e['titulo']}): habilidade '{hab}' não existe em "
                                 "exercicios/habilidades.json")
            criterios_na_etapa(par, e)                  # como a página monta a rodada
            construir(par)
        except Exception as x:
            erros.append(f"etapa {k + 1} ({e['titulo']}): {x}")
        if e.get("andamento"):
            if e["exercicio"].get("modo", "leitura") in ("notas", "teoria"):
                erros.append(f"etapa {k + 1}: andamento não vale no modo '{e['exercicio'].get('modo')}' (não tem ♩)")
            erros += [f"etapa {k + 1}: {m}" for m in erros_andamento(e["andamento"])]
        if e.get("degrau") is not None and e["degrau"] not in DEGRAUS:
            erros.append(f"etapa {k + 1}: degrau '{e['degrau']}' inválido (use {', '.join(DEGRAUS)})")
        erros += erros_conduta(e, k)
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
    d += {"alguns": 0.25, "G": 0.15, "F": 0.15, "D": 0.2, "A": 0.25, "Bb": 0.25, "E": 0.3, "Eb": 0.3}.get(
        ex.get("acidentes") or "nenhum", 0.0)
    d += {"12": 0.15, "123": 0.25, "2": 0.3, "23": 0.4, "3": 0.45}.get(str(ex.get("juntas") or "1"), 0.0)
    d += 0.08 * max(0, int(ex.get("saltos") or 2) - 2)
    faixa = ex.get("faixa") or ""
    if "dupla" in faixa or "ampla" in faixa:
        d += 0.15
    return round(d, 2)


def custo_rodada(ex: dict) -> dict:
    modo = ex.get("modo", "leitura")
    dif = dificuldade(ex)
    if modo in ("tecnica", "peca"):
        try:
            import web as W                          # monta o exercício de verdade para saber a duração
            mont = W.exercicio_de_tocar(ex)
            dur_b, bpm, bpc = mont["duracao_b"], float(mont["bpm"]), _bpc(mont["compasso"])
            n_notas = len(mont["notas"])
        except Exception:
            dur_b, bpm, bpc, n_notas = 16.0, float(ex.get("bpm") or 60), 4.0, 16
        contagem = int(ex.get("contagem") or 1)
        tocar = (dur_b + contagem * bpc) * 60.0 / bpm
        ler = 0.0 if modo == "tecnica" else n_notas * 0.25      # técnica é conhecida; peça: olhar a partitura
        return {"tocar_s": tocar, "ler_s": ler, "resultado_s": VER_RESULTADO_S, "dificuldade": dif,
                "total_s": tocar + ler + VER_RESULTADO_S}
    if modo == "teoria":                                 # ler a pergunta, pensar, tocar (escala: 8 notas)
        n = int(ex.get("n") or 10)
        tipos = [t for t in str(ex.get("tipos") or "passo").split(",") if t]
        por = sum({"passo": 4.0, "intervalo": 6.0, "triade": 7.0, "escala": 12.0}.get(t.strip(), 6.0)
                  for t in tipos) / max(1, len(tipos))
        return {"tocar_s": n * 1.5, "ler_s": n * (por - 1.5), "resultado_s": VER_RESULTADO_S, "dificuldade": 1.0,
                "total_s": n * por + VER_RESULTADO_S}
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
    if e.get("andamento"):
        a = normalizar_andamento(e["andamento"])
        degraus = math.ceil(max(0.0, a["alvo"] - a["ini"]) / a["passo"])
        return min(e["max_rodadas"], math.ceil((degraus * a["limpas"] + e["min_aprovadas"]) / 0.8))
    if not e["ate_aprovar"]:
        return e["rodadas"]
    chance = min(0.9, max(0.35, 0.75 / dificuldade(e["exercicio"])))
    return min(e["max_rodadas"], math.ceil(e["min_aprovadas"] / chance))


def _resumo_execucao(d: dict) -> dict:
    """O que a lista de planos usa de uma sessão de plano gravada (o resto não fica na memória)."""
    razoes = []                                         # real ÷ estimado de cada etapa concluída
    for e in d.get("etapas", []):
        real, est = e.get("duracao_s"), e.get("estimado_modelo_s")
        if real and est and (e.get("veredito") or {}).get("concluida"):
            razoes.append(real / est)
    return {"tipo": d.get("tipo"), "plano": d.get("plano"), "razoes": razoes,
            "execucao": {"quando": d.get("quando"), "aprovado": (d.get("veredito") or {}).get("aprovado"),
                         "status": d.get("status"), "duracao_s": d.get("duracao_s"),
                         "comentario_professor": d.get("comentario_professor")}}


EXECUCOES = IndiceJson(_resumo_execucao, lambda pasta, nome: "plano" in nome)


def fator_aluno() -> dict:
    """Mediana de (real ÷ estimado pelo modelo) nas etapas já feitas; 1.0 até haver 2 amostras."""
    amostras = []
    for f, d in EXECUCOES.ler(GRAV):
        if "plano-sessao" in f.name:
            amostras += d["razoes"]
    if len(amostras) < 2:
        return {"fator": 1.0, "amostras": len(amostras)}
    amostras.sort()
    m = amostras[len(amostras) // 2] if len(amostras) % 2 else (amostras[len(amostras) // 2 - 1] + amostras[len(amostras) // 2]) / 2
    return {"fator": round(min(2.5, max(0.5, m)), 2), "amostras": len(amostras)}


def estimar(p: dict, fator: dict | None = None) -> dict:
    fator = fator or fator_aluno()
    etapas, modelo, partes = [], [], {"tocar_s": 0.0, "ler_s": 0.0, "resultado_s": 0.0}
    for e in p["etapas"]:
        exr = dict(e["exercicio"])
        if e.get("andamento"):                       # ♩ médio da subida
            a = normalizar_andamento(e["andamento"])
            exr["bpm"] = (a["ini"] + a["alvo"]) / 2
        c = custo_rodada(exr)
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
    andam = andamento_estado(e["andamento"], rodadas) if e.get("andamento") else None
    if andam:
        aprov = andam["aprovadas_no_alvo"]           # abaixo do ♩ alvo não conta para aprovar a etapa
    alvo = e["max_rodadas"] if e["ate_aprovar"] else e["rodadas"]
    if e["ate_aprovar"]:
        concluida = aprov >= e["min_aprovadas"] or feitas >= e["max_rodadas"]
    else:
        concluida = feitas >= e["rodadas"]
    out = {"feitas": feitas, "aprovadas": aprov, "alvo": alvo, "min_aprovadas": e["min_aprovadas"],
           "concluida": concluida, "passou": aprov >= e["min_aprovadas"]}
    if andam:
        out["andamento"] = andam
    return out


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
        if e.get("andamento"):
            a = e["andamento"]
            out.append(f"{e['titulo']}: {e['min_aprovadas']} aprovadas no ♩={a['alvo']:g} (começa em ♩={a['ini']:g}; "
                       f"{a['limpas']} limpas seguidas → +{a['passo']:g}, {a['falhas']} falhas → −{a['passo']:g}; "
                       f"até {e['max_rodadas']} rodadas)")
        elif e["ate_aprovar"]:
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
    for f, d in EXECUCOES.ler(GRAV):
        if d["tipo"] == "plano-sessao":
            out.setdefault(d["plano"], []).append({"arquivo": f.relative_to(RAIZ).as_posix(), **d["execucao"]})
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
    out.sort(key=lambda x: (bool(x.get("aprovado_alguma_vez")), -(numero_aula(x.get("aula")) or 0), x["id"]))
    return out


# ----------------------------------------------------------------- id da aula
# Cada aula tem um id "aula N - AAAAMMDD": N = nº da aula (1ª, 2ª…, contando só as que valem como aula) e a data
# em que ela começou. É o que vai no campo "aula" de sessões, rodadas e planos. Fica no .json da gravação da aula
# (gravacoes/AAAA-MM-DD/aula-HHMM.json, campo "id"), dado na hora em que ela começa a gravar.
FORMATO_AULA = '"aula N - AAAAMMDD"'
_ID_AULA = re.compile(r"^aula (\d+) - (\d{8})$")


def aula_ok(s) -> bool:
    m = _ID_AULA.match(s or "") if isinstance(s, str) else None
    if not m:
        return False
    try:
        date(int(m[2][:4]), int(m[2][4:6]), int(m[2][6:]))
        return True
    except ValueError:
        return False


def numero_aula(s) -> int | None:
    m = _ID_AULA.match(s or "") if isinstance(s, str) else None
    return int(m[1]) if m else None


def id_aula(n: int, dia) -> str:
    return f"aula {n} - {dia:%Y%m%d}"


def aula_nao_conta(d: dict) -> bool:
    """Aula que não conta como aula (não ganha número, nem entra em aulas/memória/resumo/"última aula"):
    interrompida sem nenhuma nota ("vazia") ou descartada pelo professor (tentativa que não era a aula)."""
    if d.get("vazia") or d.get("descartada"):
        return True
    return d.get("estado") == "interrompida" and (d.get("resumo") or {}).get("notas") == 0


def aulas_gravadas(grav: Path | None = None, raiz: Path | None = None) -> list[dict]:
    """As aulas que contam, da mais antiga para a mais nova: [{"id", "arquivo", "inicio"}]. A gravando conta.
    `grav`/`raiz`: as pastas do piano.py (P.GRAV/P.RAIZ), que os testes trocam."""
    grav, raiz = grav or GRAV, raiz or RAIZ
    arqs = set(grav.glob("*/aula-*.json")) | {j.with_suffix(".json") for j in grav.glob("*/aula-*.jsonl")}
    out = []
    for f in arqs:
        if f.parent.name.startswith("_"):
            continue
        d = None
        if f.exists():
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                d = None
        if d is None:                                   # só o .jsonl (aula que acabou de começar): o cabeçalho
            try:
                d = json.loads(f.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines()[0])
                d.setdefault("estado", "gravando")
            except Exception:
                continue
        if d.get("tipo", "aula") != "aula" or aula_nao_conta(d):
            continue
        out.append({"id": d.get("id"), "arquivo": f.relative_to(raiz).as_posix(),
                    "inicio": d.get("inicio") or f"{f.parent.name}T{f.stem[5:7]}:{f.stem[7:9]}"})
    out.sort(key=lambda a: a["inicio"])
    for k, a in enumerate(out, 1):                     # gravações antigas sem "id": numeradas pela ordem
        if not a["id"]:
            a["id"] = id_aula(k, date.fromisoformat(a["inicio"][:10]))
    return out


def proximo_id_aula(dia=None, grav: Path | None = None, raiz: Path | None = None) -> str:
    gs = aulas_gravadas(grav, raiz)
    n = max([numero_aula(a["id"]) or 0 for a in gs] + [len(gs)]) + 1
    return id_aula(n, dia or date.today())


def aulas(grav: Path | None = None, raiz: Path | None = None) -> list[str]:
    """Opções do seletor "aula" da página: as aulas gravadas (mais nova primeiro) + a próxima, se não for hoje
    a mais nova (para marcar algo antes de ligar a gravação)."""
    ids = [a["id"] for a in aulas_gravadas(grav, raiz)][::-1]
    hoje = f"{date.today():%Y%m%d}"
    if not ids or not ids[0].endswith(hoje):
        ids.insert(0, proximo_id_aula(None, grav, raiz))
    return ids
