"""Aba "Aulas" da página: lista das aulas feitas e o detalhe de cada uma (o que rolou), só leitura.

Junta, por aula: a gravação inteira (`gravacoes/AAAA-MM-DD/aula-HHMM.json`: marcas e notas por minuto), as sessões
marcadas com o id da aula (os cartões de `web.listar_sessoes()`), o registro do professor
(`historico/AAAA-MM-DD.md`) e o resumo automático (`historico/resumos/AAAA-MM-DD-HHMM.md`).
Nada aqui grava ou altera arquivos. `grav`/`raiz` vêm do piano.py (P.GRAV/P.RAIZ), que os testes trocam.
"""
from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

import aula as A
import planos as PL

DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def _caminho_aula(rel: str, grav: Path, raiz: Path) -> Path:
    """Só aceita `gravacoes/<dia>/aula-*.json` (nada fora de gravacoes/, nada de _testes)."""
    c = (raiz / (rel or "")).resolve()
    if (grav.resolve() not in c.parents or c.parent.parent != grav.resolve() or c.parent.name.startswith("_")
            or not c.name.startswith("aula-") or c.suffix != ".json"):
        raise ValueError("aula precisa ser gravacoes/AAAA-MM-DD/aula-HHMM.json")
    if not c.exists() and not c.with_suffix(".jsonl").exists():
        raise ValueError("essa aula não existe")
    return c


def _ler_md(c: Path) -> str | None:
    try:
        return c.read_text(encoding="utf-8")
    except OSError:
        return None


def _titulo_md(texto: str | None) -> str | None:
    for linha in (texto or "").splitlines():
        if linha.startswith("# "):
            return linha[2:].strip()
    return None


def _historico(c: Path, raiz: Path) -> tuple[str | None, str | None]:
    dia, hhmm = c.parent.name, c.stem[5:]
    return (_ler_md(raiz / "historico" / f"{dia}.md"),
            _ler_md(raiz / "historico" / "resumos" / f"{dia}-{hhmm}.md"))


def _exercicios(marcas: list[dict]) -> list[dict]:
    """Pares exercicio_inicio → exercicio_fim (o fim fecha o último início aberto); início sem fim = sem_fim."""
    out, aberto = [], None
    for m in marcas:
        if m.get("tipo") == "exercicio_inicio":
            if aberto:
                out.append(aberto)
            aberto = {"t_ini": m["t"], "t_fim": None, "hora": m.get("hora"), "rotulo": m.get("rotulo"),
                      "modo": m.get("modo"), "plano": m.get("plano"), "arquivo": None, "aprovado": None,
                      "sem_fim": True}
        elif m.get("tipo") == "exercicio_fim":
            e = aberto or {"t_ini": m["t"], "hora": m.get("hora"), "rotulo": m.get("rotulo"), "modo": None,
                           "plano": None}
            e.update(t_fim=m["t"], arquivo=m.get("arquivo"), aprovado=m.get("aprovado"), sem_fim=False)
            if not e.get("rotulo"):
                e["rotulo"] = m.get("rotulo")
            out.append(e)
            aberto = None
    if aberto:
        out.append(aberto)
    return out


def _notas_por_minuto(eventos: list[dict], dur_s: float) -> list[int]:
    n = max(1, math.ceil(max(dur_s, max((e.get("t", 0) for e in eventos), default=0)) / 60))
    out = [0] * n
    for e in eventos:
        if e.get("tipo") == "on" and (e.get("vel") or 0) > 0:
            out[min(n - 1, int(e["t"] // 60))] += 1
    return out


def _seg_desde(inicio: datetime, quando: str | None) -> float | None:
    try:
        return round((datetime.fromisoformat(quando) - inicio).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


def _rodadas(s: dict) -> list[dict]:
    if s.get("modo") == "plano":
        return [r for e in s.get("etapas", []) for r in e.get("rodadas", [])]
    return s.get("rodadas", [])


def _situacao(s: dict) -> str:
    if s.get("modo") == "plano":
        if s.get("status") == "interrompida":
            return "interrompida"
        return "aprovada" if (s.get("veredito") or {}).get("aprovado") else "reprovada"
    return "aprovada" if (s.get("resumo") or {}).get("aprovado") else "reprovada"


def _sessoes_na_linha(sessoes: list[dict], exs: list[dict], marcas: list[dict], inicio: datetime) -> list[dict]:
    """Põe cada sessão na linha do tempo: início = 1ª rodada dela (pela marca do exercício), senão fim − duração;
    fim = marca de registro da sessão, senão `quando`."""
    ex_por_arq = {e["arquivo"]: e for e in exs if e.get("arquivo")}
    reg = {m["arquivo"]: m["t"] for m in marcas if m.get("tipo") == "registro" and m.get("arquivo")}
    out = []
    for s in sessoes:
        rods = [ex_por_arq[r["arquivo"]] for r in _rodadas(s) if r.get("arquivo") in ex_por_arq]
        t_fim = reg.get(s["arquivo"])
        if t_fim is None:
            t_fim = _seg_desde(inicio, s.get("quando"))
        t_ini = min((e["t_ini"] for e in rods), default=None)
        if t_ini is None and t_fim is not None and s.get("duracao_s"):
            t_ini = round(t_fim - s["duracao_s"], 1)
        if t_fim is not None and rods:
            t_fim = max(t_fim, max(e["t_fim"] or e["t_ini"] for e in rods))
        out.append(dict(s, t_ini=t_ini, t_fim=t_fim, situacao=_situacao(s)))
    out.sort(key=lambda s: (s["t_ini"] if s["t_ini"] is not None else s["t_fim"] or 0))
    return out


def listar(sessoes: list[dict], grav: Path, raiz: Path) -> list[dict]:
    """As aulas que contam, mais nova primeiro, com os números do cartão."""
    out = []
    for a in PL.aulas_gravadas(grav, raiz)[::-1]:
        c = raiz / a["arquivo"]
        try:
            d = A.carregar_aula(c)
        except Exception:
            continue
        exs = [e for e in _exercicios(d.get("marcas", [])) if not e["sem_fim"]]
        ss = [s for s in sessoes if s.get("aula") == a["id"]]
        hist, _ = _historico(c, raiz)
        ini = datetime.fromisoformat(a["inicio"])
        notas = (d.get("resumo") or {}).get("notas")
        if notas is None:
            notas = sum(1 for e in d.get("eventos", []) if e.get("tipo") == "on" and (e.get("vel") or 0) > 0)
        out.append({"id": a["id"], "numero": PL.numero_aula(a["id"]), "arquivo": a["arquivo"], "inicio": a["inicio"],
                    "dia_semana": DIAS[ini.weekday()], "duracao_s": d.get("duracao_s"),
                    "estado": d.get("estado"), "notas": notas,
                    "exercicios": len(exs), "exercicios_ok": sum(1 for e in exs if e["aprovado"]),
                    "sessoes": len(ss), "sessoes_ok": sum(1 for s in ss if _situacao(s) == "aprovada"),
                    "titulo": _titulo_md(hist)})
    return out


def detalhe(rel: str, sessoes: list[dict], grav: Path, raiz: Path) -> dict:
    """Tudo o que a aba mostra de uma aula. `sessoes` = cartões de web.listar_sessoes() (todas; filtro aqui)."""
    c = _caminho_aula(rel, grav, raiz)
    d = A.carregar_aula(c)
    ids = {a["arquivo"]: a["id"] for a in PL.aulas_gravadas(grav, raiz)}
    rel_ok = c.relative_to(raiz.resolve()).as_posix() if c.is_relative_to(raiz.resolve()) else rel
    ident = d.get("id") or ids.get(rel_ok)
    inicio = datetime.fromisoformat(d.get("inicio") or f"{c.parent.name}T{c.stem[5:7]}:{c.stem[7:9]}")
    marcas = d.get("marcas", [])
    eventos = d.get("eventos", [])
    dur = d.get("duracao_s") or max((x.get("t", 0) for x in eventos + marcas), default=0)
    exs = _exercicios(marcas)
    ss = _sessoes_na_linha([s for s in sessoes if ident and s.get("aula") == ident], exs, marcas, inicio)
    hist, resumo = _historico(c, raiz)
    notas_min = _notas_por_minuto(eventos, dur)
    alturas = [e["nota"] for e in eventos if e.get("tipo") == "on" and (e.get("vel") or 0) > 0 and "nota" in e]
    vels = [e["vel"] for e in eventos if e.get("tipo") == "on" and (e.get("vel") or 0) > 0]
    feitos = [e for e in exs if not e["sem_fim"]]
    return {
        "id": ident, "numero": PL.numero_aula(ident), "arquivo": rel_ok, "inicio": inicio.isoformat(timespec="seconds"),
        "dia_semana": DIAS[inicio.weekday()], "fim": d.get("fim"), "duracao_s": round(dur, 1),
        "estado": d.get("estado"), "porta": d.get("porta"),
        "numeros": {"notas": len(alturas), "exercicios": len(feitos),
                    "exercicios_ok": sum(1 for e in feitos if e["aprovado"]),
                    "sessoes": len(ss), "sessoes_ok": sum(1 for s in ss if s["situacao"] == "aprovada"),
                    "vel_media": round(sum(vels) / len(vels), 1) if vels else None,
                    "extensao": [A.nome_pt(min(alturas)), A.nome_pt(max(alturas))] if alturas else None,
                    "mensagens": sum(1 for m in marcas if m.get("tipo") == "mensagem")},
        "notas_por_minuto": notas_min,
        "exercicios": exs,
        "sessoes": ss,
        "mensagens": [{k: m.get(k) for k in ("t", "hora", "de", "rotulo", "texto", "detalhe")}
                      for m in marcas if m.get("tipo") == "mensagem"],
        "historico": hist, "historico_arquivo": f"historico/{c.parent.name}.md" if hist else None,
        "resumo": resumo, "resumo_arquivo": f"historico/resumos/{c.parent.name}-{c.stem[5:]}.md" if resumo else None,
    }
