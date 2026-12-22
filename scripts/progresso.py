# -*- coding: utf-8 -*-
"""Progresso do aluno e repetição espaçada (caixas de Leitner). Roda no python3 do WSL.

Fonte da verdade: progresso.json (estado) + exercicios/habilidades.json (catálogo de habilidades: área e nível,
sem calendário) + ementa.json (calendário: em que semana cada habilidade entra — escrita DEPOIS da aula de
investigação e só vale quando o aluno aprova). progresso.md e a tabela de catalogo-habilidades.md são gerados
a partir deles (não edite à mão).

Estados: novo → em_estudo → revisao → dominado
  - aprovado (cumpriu TODOS os critérios): sobe uma caixa (no máx. 1 vez por dia)
  - parcial (perto, ou cumpriu só parte): desce uma caixa (mín. 1). Num degrau acima do que já passou (--degrau D2 com
    o D1 aprovado) a caixa fica: tropeçar no degrau novo não é desaprender o anterior; volta no dia seguinte
  - reprovado: volta para a caixa 1, "em estudo" (também o dominado)
Intervalo até a próxima revisão pela caixa: 1→1 dia, 2→2, 3→4, 4→7, 5→14, 6→30.
dominado = caixa ≥ 4, aprovações em ≥ 4 dias diferentes ao longo de uma semana ou mais, D4 aprovado e D5 (a frio)
aprovado num dia depois do D4 (processo-aula.md, "habilidade fechada") — ou marcado no diagnóstico. O degrau vem do
--degrau: aprovação sem ele sobe a caixa, mas não prova D4 nem D5.

Uso:
  python3 progresso.py hoje                      # o que revisar/estudar hoje
  python3 progresso.py registrar ESC-01 aprovado --degrau D1 --valor "MD 61 BPM, 0 erros, 28 ms" [--obs ...] [--data AAAA-MM-DD]
  python3 progresso.py estado ESC-01 dominado    # força estado (ex.: diagnóstico)
  python3 progresso.py iniciar [--data AAAA-MM-DD]
  python3 progresso.py aula --minutos 50 --arquivo historico/2026-12-13.md
  python3 progresso.py item ESC-01
  python3 progresso.py adicionar REP-07 --nome "..." --area repertorio --nivel 7 --criterio "..."
  python3 progresso.py ementa                    # estado da ementa (ementa.json): valida IDs, mostra semanas
  python3 progresso.py ementa --aprovar          # registra que o aluno aprovou a ementa (só então ela vale)
  python3 progresso.py md                        # regenera progresso.md e a tabela de catalogo-habilidades.md

ementa.json (só existe depois da investigação):
  {"inicio": "AAAA-MM-DD", "aprovada_em": null, "base": "historico/AAAA-MM-DD.md",
   "semanas": {"LEI-02": 1, "RIT-02": 1, "ESC-02": 2, ...}}   # habilidade → semana em que entra
  Habilidade fora de "semanas" não está neste trimestre. Já dominada na investigação: não precisa entrar.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from arquivos import gravar_json, gravar_texto

RAIZ = Path(os.path.abspath(__file__)).parent.parent
ARQ = RAIZ / "progresso.json"
MD = RAIZ / "progresso.md"
HAB = RAIZ / "exercicios" / "habilidades.json"
EMENTA = RAIZ / "ementa.json"
CAT_MD = RAIZ / "catalogo-habilidades.md"
MARCA_TABELA = "<!-- tabela gerada por progresso.py: não edite abaixo desta linha -->"
HIST = RAIZ / "historico"
DEGRAUS = ("D1", "D2", "D3", "D4", "D5")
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
    gravar_json(ARQ, st, final="\n")
    gerar_md(st)


def item(st: dict, hid: str) -> dict:
    return st["habilidades"].setdefault(hid, {"estado": "novo", "caixa": 0, "ultima_pratica": None,
                                              "proxima_revisao": None, "aprovacoes": [], "historico": []})


def carregar_ementa() -> dict | None:
    """A ementa em vigor (aprovada pelo aluno) ou None. Rascunho não aprovado não vale."""
    if not EMENTA.exists():
        return None
    e = json.loads(EMENTA.read_text(encoding="utf-8"))
    return e if e.get("aprovada_em") and e.get("inicio") else None


def problemas_ementa(e: dict, cat: dict) -> list[str]:
    out = []
    if not e.get("inicio"):
        out.append("falta 'inicio' (data da semana 1)")
    sem = e.get("semanas") or {}
    if not sem:
        out.append("'semanas' vazio")
    for hid, w in sem.items():
        if hid not in cat:
            out.append(f"{hid} não existe em exercicios/habilidades.json")
        if not isinstance(w, int) or w < 1:
            out.append(f"{hid}: semana inválida ({w!r})")
    return out


def semana_atual(st: dict, d: str) -> int | None:
    e = carregar_ementa()
    if not e:
        return None
    return (date.fromisoformat(d) - date.fromisoformat(e["inicio"])).days // 7 + 1


def semana_da(hid: str) -> int | None:
    e = carregar_ementa()
    return (e.get("semanas") or {}).get(hid) if e else None


def falta_para_dominado(it: dict) -> list[str]:
    """O que ainda falta para a habilidade contar como dominada (vazio = nada). Não olha o "dominado" do diagnóstico."""
    falta, dias = [], sorted(it["aprovacoes"])
    if it["caixa"] < 4 or len(dias) < 4:
        falta.append(f"aprovações em 4 dias diferentes (tem {len(dias)}; caixa {it['caixa']} de 4)")
    elif (date.fromisoformat(dias[-1]) - date.fromisoformat(dias[0])).days < 7:
        falta.append(f"uma semana entre a 1ª e a última aprovação (a 1ª foi em {dias[0]})")
    degraus = it.get("degraus") or {}
    d4 = degraus.get("D4") or []
    if not d4:
        falta.append("D4 aprovado")
    if not d4 or not any(d > min(d4) for d in degraus.get("D5") or []):
        falta.append("D5 (a frio) aprovado num dia depois do D4")
    return falta


def degrau_novo(it: dict, degrau: str | None) -> bool:
    """`degrau` está acima do que o aluno já passou? D5 não é degrau novo: é o teste a frio do que já passou, e falhar
    nele é regressão. Aprovação registrada sem degrau vale como D1 (o critério do catálogo)."""
    if not it["aprovacoes"] or degrau in (None, "D5"):
        return False
    return degrau > max([g for g in it.get("degraus") or {} if g != "D5"], default="D1")


def _recalcular_estado(it: dict):
    if it.get("forcado") == "dominado" and it["caixa"] >= 4:
        it["estado"] = "dominado"
    elif not falta_para_dominado(it):
        it["estado"] = "dominado"
    elif it["aprovacoes"] and it["caixa"] >= 2:
        it["estado"] = "revisao"
    elif it["historico"]:
        it["estado"] = "em_estudo"
    else:
        it["estado"] = "novo"


def registrar(st, hid, resultado, valor=None, obs=None, d=None, degrau=None):
    cat = catalogo()
    if hid not in cat:
        sys.exit(f"'{hid}' não existe em exercicios/habilidades.json (use 'adicionar' primeiro).")
    d = hoje_str(d)
    it = item(st, hid)
    dias_ate = None                      # None = o intervalo da caixa
    if resultado == "aprovado":
        if d not in it["aprovacoes"]:
            it["aprovacoes"].append(d)
            it["caixa"] = min(6, it["caixa"] + 1)
        if degrau:                       # fora do histórico, que só guarda os 25 últimos registros
            dias = it.setdefault("degraus", {}).setdefault(degrau, [])
            if d not in dias:
                dias.append(d)
    elif resultado == "parcial":
        if degrau_novo(it, degrau):
            dias_ate = 1                 # a caixa fica, mas o degrau em aberto volta na próxima aula
        else:
            it["caixa"] = max(1, it["caixa"] - 1)
    elif resultado == "reprovado":
        it["caixa"] = 1                  # regressão (dominado/revisão que falhou) volta para "em estudo" (processo-aula.md)
        it.pop("forcado", None)
    else:
        sys.exit("resultado deve ser: aprovado | parcial | reprovado")
    it["historico"].append({"data": d, "resultado": resultado, "valor": valor, "obs": obs,
                            **({"degrau": degrau} if degrau else {})})
    it["historico"] = it["historico"][-25:]
    if not it["ultima_pratica"] or d >= it["ultima_pratica"]:
        it["ultima_pratica"] = d
    it["proxima_revisao"] = (date.fromisoformat(d) + timedelta(days=dias_ate or INTERVALO[it["caixa"]])).isoformat()
    if valor and resultado == "aprovado":
        it["ultimo_aprovado"] = {"data": d, "valor": valor}
    _recalcular_estado(it)
    return it


def ultimo_historico(ate: str | None = None) -> Path | None:
    arqs = sorted(p for p in HIST.glob("*.md") if re.match(r"\d{4}-\d{2}-\d{2}", p.name)
                  and (ate is None or p.name[:10] <= ate))
    return arqs[-1] if arqs else None


def _secao_proxima_aula(txt: str) -> str:
    """Corpo da última seção "Próxima aula" (## ou ###: com 2 aulas no dia, vale a da última)."""
    achadas = re.findall(r"^#{2,3}\s*Próxima aula[^\n]*\n(.*?)(?=^#{1,3}\s|\Z)", txt, re.S | re.M | re.I)
    return achadas[-1].strip() if achadas else ""


def proxima_aula(p: Path) -> str | None:
    """O que o professor deixou previsto no histórico (testes a frio, assunto), sem as linhas do modelo vazias.
    (O processo não tem dever de casa: tudo acontece dentro da aula.)"""
    modelo = HIST / "_modelo.md"
    vazias = ({ln.strip() for ln in _secao_proxima_aula(modelo.read_text(encoding="utf-8")).splitlines()}
              if modelo.exists() else set())
    linhas = [ln for ln in _secao_proxima_aula(p.read_text(encoding="utf-8")).splitlines()
              if ln.strip() and ln.strip() not in vazias]
    return "\n".join(linhas) or None


def cmd_hoje(st, args):
    d = hoje_str(args.data)
    cat = catalogo()
    sem = semana_atual(st, d)
    print(f"# Hoje: {d}")
    if sem is not None:
        print(f"Ementa em vigor desde {carregar_ementa()['inicio']} → semana {sem}.")
    elif not st["aulas"]:
        print("Nenhuma aula ainda → a próxima é a Aula 1: INVESTIGAÇÃO (processo-aula.md). Não há ementa: ela é "
              "escrita depois da investigação, a partir da fronteira de cada área.")
    elif EMENTA.exists():
        print("Ementa escrita mas ainda NÃO aprovada pelo aluno (ementa.json sem 'aprovada_em'): apresente e peça "
              "aprovação; depois `progresso.py ementa --aprovar`.")
    else:
        print("Sem ementa ainda: escreva ementa.md + ementa.json a partir da investigação e peça aprovação ao aluno.")
    if st["aulas"]:
        ult = st["aulas"][-1]
        dias = (date.fromisoformat(d) - date.fromisoformat(ult["data"])).days
        print(f"Última aula: {ult['data']} (há {dias} dia(s)); total de aulas: {len(st['aulas'])}.")
    h = ultimo_historico(d)
    if h:
        pa = proxima_aula(h)
        if pa:
            print(f"\n## Previsto na última aula ({h.name}, \"Próxima aula\") — testes a frio primeiro\n{pa}")
    vencidas, estudo, novas = [], [], []
    for hid, c in cat.items():
        it = st["habilidades"].get(hid)
        if it and it.get("proxima_revisao") and it["proxima_revisao"] <= d and it["estado"] != "novo":
            vencidas.append((it["proxima_revisao"], hid, c, it))
        elif it and it["estado"] == "em_estudo":
            estudo.append((hid, c, it))
        elif (not it or it["estado"] == "novo") and sem is not None and (semana_da(hid) or 99) <= sem:
            novas.append((semana_da(hid), hid, c))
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
        print("- nenhum" if sem is not None else "- (sem ementa em vigor)")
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
         f"- Início do curso: {st.get('inicio_curso') or '—'}",
         "- Ementa: " + (f"em vigor desde {carregar_ementa()['inicio']} · semana atual: {sem}" if sem
                          else ("escrita, aguardando aprovação do aluno" if EMENTA.exists()
                                else "ainda não existe (é escrita depois da aula de investigação)")),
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
              "| ID | Habilidade | Nível | Sem. | Estado | Caixa | Última prática | Próxima revisão | Último resultado |",
              "|---|---|---|---|---|---|---|---|---|"]
        for hid, c in sorted(itens, key=lambda x: (x[1].get("nivel", 99), x[0])):
            it = st["habilidades"].get(hid, {})
            ult = it.get("historico", [])[-1] if it.get("historico") else None
            res = (f"{ult['resultado']}{' ' + ult['degrau'] if ult.get('degrau') else ''} — "
                   f"{ult.get('valor') or ''}").strip(" —") if ult else ""
            L.append(f"| {hid} | {c['nome']} | {c.get('nivel', '')} | {semana_da(hid) or ''} | {NOME_ESTADO[it.get('estado', 'novo')]} | "
                     f"{it.get('caixa', 0)} | {it.get('ultima_pratica') or ''} | {it.get('proxima_revisao') or ''} | {res} |")
        L.append("")
    gravar_texto(MD, "\n".join(L))
    gerar_tabela_catalogo(cat)


def gerar_tabela_catalogo(cat: dict | None = None):
    """Reescreve a parte gerada de catalogo-habilidades.md (o texto acima da marca é escrito à mão)."""
    if not CAT_MD.exists():
        return
    cat = cat or catalogo()
    topo = CAT_MD.read_text(encoding="utf-8").split(MARCA_TABELA)[0].rstrip() + "\n\n" + MARCA_TABELA + "\n"
    L = []
    for area in AREAS:
        itens = sorted(((hid, c) for hid, c in cat.items() if c.get("area") == area),
                       key=lambda x: (x[1].get("nivel", 99), x[0]))
        if not itens:
            continue
        L += ["", f"### {NOME_AREA[area]}", "", "| Nível | ID | Habilidade | Critério de domínio | Como treinar |",
              "|---|---|---|---|---|"]
        for hid, c in itens:
            tr = "; ".join(f"`./piano {t}`" for t in c.get("treino") or [])
            if c.get("pagina"):
                tr = (tr + "; " if tr else "") + "página: `" + json.dumps(c["pagina"], ensure_ascii=False) + "`"
            cel = lambda x: str(x).replace("|", "\\|")  # noqa: E731
            L.append(f"| {c.get('nivel', '')} | {hid} | {cel(c['nome'])} | {cel(c.get('criterio', ''))} | "
                     f"{cel(tr or 'em aula')} |")
    gravar_texto(CAT_MD, topo + "\n".join(L) + "\n")


def construir_parser():
    ap = argparse.ArgumentParser(description="Progresso e repetição espaçada do tutor de piano")
    sp = ap.add_subparsers(dest="cmd")
    p = sp.add_parser("hoje")
    p.add_argument("--data")
    p = sp.add_parser("registrar")
    p.add_argument("id")
    p.add_argument("resultado", choices=["aprovado", "parcial", "reprovado"])
    p.add_argument("--degrau", choices=DEGRAUS, help="degrau da escada em que foi (D5 = a frio, com a conduta respeitada); "
                                                     "dominado só com D4 e, noutro dia, D5")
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
    p.add_argument("--nivel", type=int, default=1, help="ordem dentro da área (1 = mais básico)")
    p.add_argument("--criterio", default="")
    p.add_argument("--treino", action="append", default=[], help="comando do ./piano (sem o './piano'); pode repetir")
    p = sp.add_parser("ementa")
    p.add_argument("--aprovar", action="store_true", help="registra a aprovação do aluno (a ementa passa a valer)")
    p.add_argument("--data")
    sp.add_parser("md")
    return ap


def main():
    args = construir_parser().parse_args()
    st = carregar()
    if args.cmd == "hoje":
        cmd_hoje(st, args)
    elif args.cmd == "registrar":
        it = registrar(st, args.id, args.resultado, args.valor, args.obs, args.data, args.degrau)
        salvar(st)
        print(f"{args.id}: {NOME_ESTADO[it['estado']]} · caixa {it['caixa']} · próxima revisão {it['proxima_revisao']}")
        if it["estado"] != "dominado" and it["caixa"] >= 4:
            print("  Falta para dominado: " + "; ".join(falta_para_dominado(it)))
    elif args.cmd == "estado":
        d = hoje_str(args.data)
        it = item(st, args.id)
        if args.estado == "dominado":
            it.update(caixa=max(it["caixa"], 4), forcado="dominado")
        elif args.estado == "revisao":
            it.update(caixa=max(it["caixa"], 2))
        elif args.estado == "novo":
            it.update(caixa=0, aprovacoes=[], historico=[], proxima_revisao=None, ultima_pratica=None)
            it.pop("degraus", None)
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
        cat[args.id] = {"nome": args.nome, "area": args.area, "nivel": args.nivel, "criterio": args.criterio,
                        "treino": args.treino}
        gravar_json(HAB, cat, final="\n")
        gerar_md(st)
        print(f"{args.id} adicionado ao catálogo.")
    elif args.cmd == "ementa":
        if not EMENTA.exists():
            print("Ainda não há ementa (ementa.json). Ela é escrita depois da aula de investigação.")
            return
        e = json.loads(EMENTA.read_text(encoding="utf-8"))
        cat = catalogo()
        erros = problemas_ementa(e, cat)
        for x in erros:
            print(f"✗ {x}")
        por_sem = {}
        for hid, w in (e.get("semanas") or {}).items():
            por_sem.setdefault(w, []).append(hid)
        for w in sorted(por_sem):
            print(f"Semana {w}: " + ", ".join(por_sem[w]))
        fora = [h for h in cat if h not in (e.get("semanas") or {})]
        if fora:
            print("Fora deste trimestre (ou já dominadas): " + ", ".join(fora))
        if args.aprovar:
            if erros:
                sys.exit("Corrija os erros antes de aprovar.")
            e["aprovada_em"] = hoje_str(args.data)
            gravar_json(EMENTA, e, final="\n")
            gerar_md(st)
            print(f"Ementa aprovada em {e['aprovada_em']}; semana 1 começa em {e.get('inicio')}.")
        else:
            print(f"Aprovada pelo aluno: {e.get('aprovada_em') or 'NÃO (não vale ainda)'}")
    elif args.cmd == "md":
        gerar_md(st)
        print(f"{MD} atualizado.")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
