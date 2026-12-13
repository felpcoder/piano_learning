# -*- coding: utf-8 -*-
"""Avalia a busca (top-3 híbrido × só palavras) e calibra o limiar do "não encontrei" — roda na .venv-busca.

Numa CÓPIA temporária (nada do índice real é tocado): o material do tutor + musicas/ (só leitura) + resumos e
históricos de aula SIMULADOS (ainda não há aulas reais). Grava o resultado e o limiar em avaliacao-busca.json.
"""
import json
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent
TUTOR = AQUI.parent
sys.path.insert(0, str(AQUI))
import busca as B  # noqa: E402

SIMULADOS = {
    "historico/resumos/2026-12-18-1000.md": """# Resumo da aula de 2026-12-18 (aula-1000)

Tags: #dificuldade #micro

- [métrica] 52 min gravados · 14 execuções válidas (9 aprovadas)
- [métrica] Escala de Sol maior — mão direita — 1 oitava (ESC-02 · D3): 5 tentativas, 3 aprovadas, melhor ♩=60, desvio 31 ms #micro
- [métrica] passagem do polegar atrasada/desigual: c.1 MD em Escala de Sol maior (4×) #dificuldade
- [dito na aula] prioridade: polegar atrasa ~60 ms no Dó da subida (passagem 3→1) #dificuldade
""",
    "historico/resumos/2026-12-19-1000.md": """# Resumo da aula de 2026-12-19 (aula-1000)

Tags: #dificuldade #macro #micro

- [métrica] 58 min gravados · 12 execuções válidas (7 aprovadas)
- [métrica] Ode à Alegria (Beethoven) — mãos juntas (REP-02 · D2): 4 tentativas, 2 aprovadas, melhor ♩=56, desvio 44 ms #micro
- [dito na aula] macro: Semana 4 · 2/5 objetivos centrais fechados #macro
- [dito na aula] prioridade: segurar o pulso no c. 3 da Ode (acelera ao entrar a mão esquerda) #dificuldade
""",
    "historico/resumos/2026-12-20-1000.md": """# Resumo da aula de 2026-12-20 (aula-1000)

Tags: #micro #saturou

- [métrica] 60 min gravados · 15 execuções válidas (12 aprovadas)
- [métrica] Escala de Dó maior — mãos juntas (ESC-01 · D4): 6 tentativas, 6 aprovadas, melhor ♩=72, desvio 22 ms #micro
- [dito na aula] a escala de Dó em mãos juntas saturou: deixou de ser desafio em D4 #saturou
""",
    "historico/2026-12-19.md": """# Aula de 2026-12-19 — semana 4 da ementa

## Observações do professor
- Pontos fortes (com número): MD estável, desvio 28 ms.
- Prioridade 1: na Ode à Alegria, segurar o pulso no compasso 3, quando a mão esquerda entra.
- Decisões: manter ♩=56 até 3 limpas seguidas.
""",
    "historico/2026-12-20.md": """# Aula de 2026-12-20 — semana 4 da ementa

## Objetivos
- **Micro** (habilidades): ESC-01 chegou em D4 e saturou; amanhã teste a frio (D5).
""",
}


def montar():
    d = Path(tempfile.mkdtemp(prefix="aval-busca-"))
    raiz = d / "tutor"
    raiz.mkdir()
    (raiz / "modelos").symlink_to(TUTOR / "modelos")
    for f in list(TUTOR.glob("*.md")) + [TUTOR / "exercicios" / "habilidades.json"]:
        dst = raiz / f.relative_to(TUTOR)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
    for pasta in ("planos", "exercicios/pecas", "catalogo"):
        if (TUTOR / pasta).exists():
            shutil.copytree(TUTOR / pasta, raiz / pasta, ignore=shutil.ignore_patterns("pecas") if pasta == "catalogo" else None)
    for rel, txt in SIMULADOS.items():
        (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
        (raiz / rel).write_text(txt, encoding="utf-8")
    return d, raiz, TUTOR.parent / "musicas"


def acertou(res, esperado, k=3):
    for r in res[:k]:
        for arq, sec in esperado:
            if r["arquivo"] == arq and (not sec or sec.lower() in (r["secao"] or "").lower()):
                return True
    return False


def calibrar(pos, neg):
    """Limiar que mais separa: positivos (com acerto) acima, negativos abaixo. Empate → meio do intervalo."""
    cands = sorted(set(pos + neg))
    melhor = None
    for i in range(len(cands) + 1):
        lo = cands[i - 1] if i > 0 else cands[0] - 0.01
        hi = cands[i] if i < len(cands) else cands[-1] + 0.01
        t = (lo + hi) / 2
        certo = sum(p >= t for p in pos) + sum(n < t for n in neg)
        if melhor is None or certo > melhor[0] or (certo == melhor[0] and hi - lo > melhor[2]):
            melhor = (certo, round(t, 3), hi - lo)
    return melhor[1], melhor[0]


def main():
    arq = TUTOR / "avaliacao-busca.json"
    cfg = json.loads(arq.read_text(encoding="utf-8"))
    d, raiz, mus = montar()
    try:
        B.indexar(raiz, mus)
        con = B.conectar(raiz)
        det = []
        for p in cfg["perguntas"]:
            h = B.buscar(raiz, p["q"], k=3, modo="hibrido", con=con)
            w = B.buscar(raiz, p["q"], k=3, modo="palavras", con=con)
            det.append({"q": p["q"], "negativa": bool(p.get("negativa")),
                        "hibrido_top3": None if p.get("negativa") else acertou(h["resultados"], p["esperado"]),
                        "palavras_top3": None if p.get("negativa") else acertou(w["resultados"], p["esperado"]),
                        "confianca": h["confianca"], "palavras_achou_algo": bool(w["resultados"]),
                        "top1": h["resultados"][0]["fonte"] if h["resultados"] else None})
        con.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    pos = [x for x in det if not x["negativa"]]
    neg = [x for x in det if x["negativa"]]
    lim, certos = calibrar([x["confianca"] for x in pos if x["hibrido_top3"]], [x["confianca"] for x in neg])
    res = {
        "data": date.today().isoformat(), "modelo": "intfloat/multilingual-e5-small (local)",
        "top3_hibrido": f"{sum(x['hibrido_top3'] for x in pos)}/{len(pos)}",
        "top3_so_palavras": f"{sum(x['palavras_top3'] for x in pos)}/{len(pos)}",
        "limiar": lim,
        "positivos_acima_do_limiar": f"{sum(x['confianca'] >= lim for x in pos)}/{len(pos)}",
        "negativas_abaixo_do_limiar": f"{sum(x['confianca'] < lim for x in neg)}/{len(neg)}",
        "so_palavras_negativas_sem_resultado": f"{sum(not x['palavras_achou_algo'] for x in neg)}/{len(neg)}",
        "detalhe": det,
    }
    cfg["resultado"] = res
    cfg["limiar"] = lim
    arq.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "detalhe"}, ensure_ascii=False, indent=1))
    for x in det:
        marca = "neg" if x["negativa"] else ("✓" if x["hibrido_top3"] else "✗") + ("/✓" if x["palavras_top3"] else "/✗")
        print(f"  {marca:5s} {x['confianca']:.3f}  {x['q'][:60]:60s} → {x['top1']}")


if __name__ == "__main__":
    main()
