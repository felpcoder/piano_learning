# -*- coding: utf-8 -*-
"""Progresso do aluno e repetição espaçada (caixas de Leitner). Roda no python3 do WSL.

Fonte da verdade: progresso.json (estado) + exercicios/habilidades.json (catálogo da ementa).
progresso.md é gerado a partir deles (não edite à mão).

Estados: novo → em_estudo → revisao → dominado
  - aprovado (cumpriu TODOS os critérios): sobe uma caixa (no máx. 1 vez por dia)
  - parcial (perto, ou cumpriu só parte): desce uma caixa (mín. 1)
  - reprovado: volta para a caixa 1 (dominado volta para a 2)
Intervalo até a próxima revisão pela caixa: 1→1 dia, 2→2, 3→4, 4→7, 5→14, 6→30.
dominado = caixa ≥ 4 com aprovações em ≥ 4 dias diferentes (ou marcado no diagnóstico).

Uso:
  python3 progresso.py hoje                      # o que revisar/estudar hoje
  python3 progresso.py registrar ESC-01 aprovado --valor "MD 61 BPM, 0 erros, 28 ms" [--obs ...] [--data AAAA-MM-DD]
  python3 progresso.py estado ESC-01 dominado    # força estado (ex.: diagnóstico)
  python3 progresso.py iniciar [--data AAAA-MM-DD]
  python3 progresso.py aula --minutos 50 --arquivo historico/2026-12-13.md
  python3 progresso.py item ESC-01
  python3 progresso.py adicionar REP-07 --nome "..." --area repertorio --semana 6 --criterio "..."
  python3 progresso.py md                        # regenera progresso.md
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(os.path.abspath(__file__)).parent.parent
ARQ = RAIZ / "progresso.json"
MD = RAIZ / "progresso.md"
HAB = RAIZ / "exercicios" / "habilidades.json"
HIST = RAIZ / "historico"
INTERVALO = {0: 0, 1: 1, 2: 2, 3: 4, 4: 7, 5: 14, 6: 30}
AREAS = ["leitura", "ritmo", "teoria", "tecnica", "escalas", "acordes", "independencia", "repertorio"]
NOME_AREA = {"leitura": "Leitura de notas", "ritmo": "Ritmo", "teoria": "Teoria no piano", "tecnica": "Técnica (5 dedos)",
             "escalas": "Escalas e arpejos", "acordes": "Acordes e cadências",
             "independencia": "Independência, dinâmica e articulação", "repertorio": "Repertório"}
NOME_ESTADO = {"novo": "novo", "em_estudo": "em estudo", "revisao": "revisão", "dominado": "DOMINADO"}


def hoje_str(d: str | None = None) -> str:
    return d or date.today().isoformat()


def carregar() -> dict:
    if ARQ.exists():
        return json.loads(ARQ.read_text(encoding="utf-8"))
    return {"aluno": {}, "inicio_curso": None, "aulas": [], "habilidades": {}}


def catalogo() -> dict:
    return json.loads(HAB.read_text(encoding="utf-8"))


def salvar(st: dict):
    ARQ.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    gerar_md(st)


def item(st: dict, hid: str) -> dict:
    return st["habilidades"].setdefault(hid, {"estado": "novo", "caixa": 0, "ultima_pratica": None,
                                              "proxima_revisao": None, "aprovacoes": [], "historico": []})


def semana_atual(st: dict, d: str) -> int | None:
    if not st.get("inicio_curso"):
        return None
    return (date.fromisoformat(d) - date.fromisoformat(st["inicio_curso"])).days // 7 + 1


def _recalcular_estado(it: dict):
    if it.get("forcado") == "dominado" and it["caixa"] >= 4:
        it["estado"] = "dominado"
    elif it["caixa"] >= 4 and len(it["aprovacoes"]) >= 4:
        it["estado"] = "dominado"
    elif it["aprovacoes"] and it["caixa"] >= 2:
        it["estado"] = "revisao"
    elif it["historico"]:
        it["estado"] = "em_estudo"
    else:
        it["estado"] = "novo"


def registrar(st, hid, resultado, valor=None, obs=None, d=None):
    cat = catalogo()
    if hid not in cat:
        sys.exit(f"'{hid}' não existe em exercicios/habilidades.json (use 'adicionar' primeiro).")
    d = hoje_str(d)
    it = item(st, hid)
    if resultado == "aprovado":
        if d not in it["aprovacoes"]:
            it["aprovacoes"].append(d)
            it["caixa"] = min(6, it["caixa"] + 1)
    elif resultado == "parcial":
        it["caixa"] = max(1, it["caixa"] - 1)
    elif resultado == "reprovado":
        it["caixa"] = 2 if it["estado"] == "dominado" else 1
        it.pop("forcado", None)
    else:
        sys.exit("resultado deve ser: aprovado | parcial | reprovado")
    it["historico"].append({"data": d, "resultado": resultado, "valor": valor, "obs": obs})
    it["historico"] = it["historico"][-25:]
    if not it["ultima_pratica"] or d >= it["ultima_pratica"]:
        it["ultima_pratica"] = d
    it["proxima_revisao"] = (date.fromisoformat(d) + timedelta(days=INTERVALO[it["caixa"]])).isoformat()
    if valor and resultado == "aprovado":
        it["ultimo_aprovado"] = {"data": d, "valor": valor}
    _recalcular_estado(it)
    return it


def ultimo_historico() -> Path | None:
    arqs = sorted(p for p in HIST.glob("*.md") if re.match(r"\d{4}-\d{2}-\d{2}", p.name))
    return arqs[-1] if arqs else None


def dever_de_casa(p: Path) -> str | None:
    txt = p.read_text(encoding="utf-8")
    m = re.search(r"^##\s*Dever de casa.*?$(.*?)(?=^##\s|\Z)", txt, re.S | re.M | re.I)
    return m.group(1).strip() if m else None


def cmd_hoje(st, args):
    d = hoje_str(args.data)
    cat = catalogo()
    sem = semana_atual(st, d)
    print(f"# Hoje: {d}")
    if st.get("inicio_curso"):
        print(f"Curso iniciado em {st['inicio_curso']} → semana {sem} de 12 da ementa.")
    else:
        print("Curso ainda não iniciado (primeira aula: rode `progresso.py iniciar` depois do diagnóstico).")
    if st["aulas"]:
        ult = st["aulas"][-1]
        dias = (date.fromisoformat(d) - date.fromisoformat(ult["data"])).days
        print(f"Última aula: {ult['data']} (há {dias} dia(s)); total de aulas: {len(st['aulas'])}.")
    h = ultimo_historico()
    if h:
        dc = dever_de_casa(h)
        if dc:
            print(f"\n## Dever de casa passado ({h.name})\n{dc}")
    vencidas, estudo, novas = [], [], []
    for hid, c in cat.items():
        it = st["habilidades"].get(hid)
        if it and it.get("proxima_revisao") and it["proxima_revisao"] <= d and it["estado"] != "novo":
            vencidas.append((it["proxima_revisao"], hid, c, it))
        elif it and it["estado"] == "em_estudo":
            estudo.append((hid, c, it))
        elif (not it or it["estado"] == "novo") and sem is not None and c.get("semana", 99) <= sem:
            novas.append((c.get("semana"), hid, c))
    print("\n## Revisões vencidas (prioridade: mais atrasadas primeiro)")
    for pr, hid, c, it in sorted(vencidas):
        print(f"- {hid} [{NOME_ESTADO[it['estado']]}, caixa {it['caixa']}, venceu {pr}] {c['nome']}")
    if not vencidas:
        print("- nenhuma")
    print("\n## Em estudo (ainda sem aprovação estável)")
    for hid, c, it in estudo:
        ult = it["historico"][-1] if it["historico"] else {}
        print(f"- {hid} {c['nome']} — último: {ult.get('data')} {ult.get('resultado')} {ult.get('valor') or ''}")
    if not estudo:
        print("- nenhuma")
    print("\n## Conteúdo novo liberado até a semana atual (ainda não iniciado)")
    for s, hid, c in sorted(novas):
        print(f"- S{s} {hid} {c['nome']}")
    if not novas:
        print("- nenhum" if sem is not None else "- (defina o início do curso)")
    prox = sorted((it["proxima_revisao"], hid) for hid, it in st["habilidades"].items()
                  if it.get("proxima_revisao") and d < it["proxima_revisao"] <= (date.fromisoformat(d) + timedelta(days=7)).isoformat())
    if prox:
        print("\n## Próximas revisões (7 dias): " + ", ".join(f"{h} {p[5:]}" for p, h in prox))


def gerar_md(st: dict):
    cat = catalogo()
    d = date.today().isoformat()
    sem = semana_atual(st, d)
    cont = {k: 0 for k in NOME_ESTADO}
    for hid in cat:
        cont[st["habilidades"].get(hid, {}).get("estado", "novo")] += 1
    L = ["# Progresso", "",
         "> Gerado por `scripts/progresso.py` a partir de `progresso.json` e `exercicios/habilidades.json`. Não edite à mão.", "",
         f"- Atualizado em: {d}",
         f"- Início do curso: {st.get('inicio_curso') or '—'}" + (f" · semana atual: {sem} de 12" if sem else ""),
         f"- Aulas registradas: {len(st['aulas'])}" + (f" · última: {st['aulas'][-1]['data']}" if st["aulas"] else ""),
         f"- Habilidades: **{cont['dominado']} dominadas** · {cont['revisao']} em revisão · {cont['em_estudo']} em estudo · {cont['novo']} novas",
         ""]
    venc = sorted((it["proxima_revisao"], hid) for hid, it in st["habilidades"].items()
                  if it.get("proxima_revisao") and it["estado"] != "novo")
    if venc:
        L += ["## Próximas revisões", ""] + [f"- {p}: {h} — {cat.get(h, {}).get('nome', '')}" for p, h in venc[:12]] + [""]
    for area in AREAS:
        itens = [(hid, c) for hid, c in cat.items() if c.get("area") == area]
        if not itens:
            continue
        L += [f"## {NOME_AREA[area]}", "",
              "| ID | Habilidade | Sem. | Estado | Caixa | Última prática | Próxima revisão | Último resultado |",
              "|---|---|---|---|---|---|---|---|"]
        for hid, c in sorted(itens, key=lambda x: (x[1].get("semana", 99), x[0])):
            it = st["habilidades"].get(hid, {})
            ult = it.get("historico", [])[-1] if it.get("historico") else None
            res = f"{ult['resultado']} — {ult.get('valor') or ''}".strip(" —") if ult else ""
            L.append(f"| {hid} | {c['nome']} | {c.get('semana', '')} | {NOME_ESTADO[it.get('estado', 'novo')]} | "
                     f"{it.get('caixa', 0)} | {it.get('ultima_pratica') or ''} | {it.get('proxima_revisao') or ''} | {res} |")
        L.append("")
    MD.write_text("\n".join(L), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Progresso e repetição espaçada do tutor de piano")
    sp = ap.add_subparsers(dest="cmd")
    p = sp.add_parser("hoje")
    p.add_argument("--data")
    p = sp.add_parser("registrar")
    p.add_argument("id")
    p.add_argument("resultado", choices=["aprovado", "parcial", "reprovado"])
    p.add_argument("--valor", help="resumo objetivo, ex.: 'MD 61 BPM, 0 erros, desvio 28 ms'")
    p.add_argument("--obs")
    p.add_argument("--data")
    p = sp.add_parser("estado")
    p.add_argument("id")
    p.add_argument("estado", choices=["novo", "em_estudo", "revisao", "dominado"])
    p.add_argument("--data")
    p = sp.add_parser("iniciar")
    p.add_argument("--data")
    p = sp.add_parser("aula")
    p.add_argument("--data")
    p.add_argument("--minutos", type=int)
    p.add_argument("--arquivo")
    p = sp.add_parser("item")
    p.add_argument("id")
    p = sp.add_parser("adicionar")
    p.add_argument("id")
    p.add_argument("--nome", required=True)
    p.add_argument("--area", required=True, choices=AREAS)
    p.add_argument("--semana", type=int, default=1)
    p.add_argument("--criterio", default="")
    p.add_argument("--treino", action="append", default=[], help="comando do ./piano (sem o './piano'); pode repetir")
    sp.add_parser("md")
    args = ap.parse_args()
    st = carregar()
    if args.cmd == "hoje":
        cmd_hoje(st, args)
    elif args.cmd == "registrar":
        it = registrar(st, args.id, args.resultado, args.valor, args.obs, args.data)
        salvar(st)
        print(f"{args.id}: {NOME_ESTADO[it['estado']]} · caixa {it['caixa']} · próxima revisão {it['proxima_revisao']}")
    elif args.cmd == "estado":
        d = hoje_str(args.data)
        it = item(st, args.id)
        if args.estado == "dominado":
            it.update(caixa=max(it["caixa"], 4), forcado="dominado")
        elif args.estado == "revisao":
            it.update(caixa=max(it["caixa"], 2))
        elif args.estado == "novo":
            it.update(caixa=0, aprovacoes=[], historico=[], proxima_revisao=None, ultima_pratica=None)
        else:
            it.update(caixa=min(it["caixa"], 1))
        it["historico"].append({"data": d, "resultado": f"estado→{args.estado}", "valor": None, "obs": "ajuste manual"}) \
            if args.estado != "novo" else None
        it["estado"] = args.estado
        if args.estado != "novo":
            it["proxima_revisao"] = (date.fromisoformat(d) + timedelta(days=INTERVALO[it["caixa"]])).isoformat()
        salvar(st)
        print(f"{args.id}: {NOME_ESTADO[it['estado']]} · caixa {it['caixa']} · próxima revisão {it['proxima_revisao']}")
    elif args.cmd == "iniciar":
        st["inicio_curso"] = hoje_str(args.data)
        salvar(st)
        print(f"Curso iniciado em {st['inicio_curso']}.")
    elif args.cmd == "aula":
        st["aulas"].append({"data": hoje_str(args.data), "minutos": args.minutos, "arquivo": args.arquivo})
        salvar(st)
        print(f"Aula registrada ({len(st['aulas'])} no total).")
    elif args.cmd == "item":
        c = catalogo().get(args.id, {})
        print(json.dumps({"catalogo": c, "estado": st["habilidades"].get(args.id)}, ensure_ascii=False, indent=1))
    elif args.cmd == "adicionar":
        cat = catalogo()
        if args.id in cat:
            sys.exit(f"{args.id} já existe.")
        cat[args.id] = {"nome": args.nome, "area": args.area, "semana": args.semana, "criterio": args.criterio,
                        "treino": args.treino}
        HAB.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        gerar_md(st)
        print(f"{args.id} adicionado ao catálogo.")
    elif args.cmd == "md":
        gerar_md(st)
        print(f"{MD} atualizado.")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
