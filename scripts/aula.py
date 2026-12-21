# -*- coding: utf-8 -*-
"""Gravação da aula inteira e ponte do piano entre a página e os comandos de terminal.

No Windows (WinMM) a entrada do piano só abre em **um processo de cada vez**. Por isso:

- Quem segura o piano é o servidor da página (`./piano web`). Cada evento que chega nele vai para o `Hub`, que
  (1) grava na **aula em curso** (`GravacaoAula`) e (2) repassa a quem estiver ouvindo por
  `GET /api/terminal/eventos` (long-poll em 127.0.0.1).
- Os comandos de terminal (`escala`, `acordes`, `tocar`, `treino`, `capturar`, `notas`, `ritmo`, `leitura`,
  `calibrar`, `portas --teste`) chamam `piano.abrir_entrada()`: se a página está aberta, recebem uma
  `EntradaRemota` (mesma interface da `Entrada`) em vez de abrir o piano. O clique continua local.
  Os tempos chegam exatos: o servidor manda o `perf_counter()` do instante em que a nota chegou, e no Windows
  esse relógio (QueryPerformanceCounter) é o mesmo para todos os processos.

Arquivos da aula (`gravacoes/AAAA-MM-DD/`):
- `aula-HHMM.jsonl` — escrito a cada ~1 s enquanto a aula grava (1ª linha = cabeçalho; depois
  `{"k": "ev", ...}` e `{"k": "marca", ...}`). É o que salva a aula se o processo cair. Some no fechamento.
- `aula-HHMM.json` — a aula consolidada (reescrita a cada ~15 s e no fim):
  `{"tipo": "aula", "id": "aula N - AAAAMMDD", "estado": "gravando|encerrada|interrompida", "inicio", "fim",
    "duracao_s", "porta",
    "eventos": [{"t", "tipo", "nota", "vel", "canal"} | {"t", "tipo": "cc", "cc", "valor"}],
    "marcas": [{"t", "hora", "tipo", ...}], "resumo": {...}}` com `t` = segundos desde o início da aula.
  Marcas: `aula_inicio`, `exercicio_inicio` (rotulo, origem), `exercicio_fim` (arquivo, aprovado),
  `registro` (sessões salvas sem eventos), `terminal_abriu`/`terminal_fechou` (comando), `aula_fim`.
- `aula-HHMM.mid` — tudo o que foi tocado, com o tempo zero no início da aula.
"""
from __future__ import annotations

import itertools
import json
import os
import statistics as st
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import piano as P  # noqa: E402
import planos as PL  # noqa: E402
from arquivos import gravar_json  # noqa: E402
from midi_io import BaseEntrada, SemPiano  # noqa: E402
from teoria import nome_pt  # noqa: E402

FLUSH_S = 1.0          # jsonl
JSON_S = 15.0          # reescreve o .json consolidado
TERMINAL_VIVO_S = 5.0  # sem long-poll por mais que isso = o comando de terminal sumiu
ACORDE_S = 0.035       # ataques mais próximos que isso = um acorde (na leitura do trecho)


AULA_MIN_MIN = 45        # pedido do aluno (2026-12-20): a aula só pode ser encerrada depois de 45 min


def minimo_aula_s(cfg: dict | None) -> float:
    """Duração mínima (s) para `aula encerrar`: `"aula_min_min"` do config.json (padrão 45; 0 ou null = sem trava)."""
    m = (cfg or {}).get("aula_min_min", AULA_MIN_MIN)
    return max(0.0, float(m or 0)) * 60


def texto_trava(decorrido_s: float, minimo_s: float) -> str:
    falta = minimo_s - decorrido_s
    return (f"a aula tem {decorrido_s / 60:.1f} min; só pode ser encerrada a partir de {minimo_s / 60:.0f} min "
            f"(faltam {falta / 60:.1f} min, às {(datetime.now() + timedelta(seconds=falta)).strftime('%H:%M')}). "
            "Continue a aula. Só se o aluno pedir para parar antes: "
            "./piano aula encerrar --forcar --motivo \"o que ele disse\"")


def aula_vazia(d: dict) -> bool:
    """Aula interrompida sem nenhuma nota (ou descartada pelo professor): o arquivo fica, mas não conta como aula
    (./piano aulas, memória, resumo, "última aula", número da aula). Vale também para gravações antigas."""
    return PL.aula_nao_conta(d)


def estado_servidor() -> Path:
    return P.RAIZ / ".servidor.json"


def _hora(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S.") + f"{dt.microsecond // 10000:02d}"


class Relogio:
    """t da aula (s, relógio monotônico: intervalos exatos) ↔ horário de parede.
    Se o relógio do sistema for ajustado no meio da aula (sincronização), entra uma âncora nova; os horários
    mostrados batem com o relógio da máquina (e com os nomes das gravações) e os intervalos continuam exatos."""

    def __init__(self, ancoras):
        self.ancoras = sorted(([float(t), datetime.fromisoformat(w) if isinstance(w, str) else w]
                               for t, w in ancoras), key=lambda a: a[0])

    def parede(self, t: float) -> datetime:
        base = self.ancoras[0]
        for a in self.ancoras:
            if a[0] <= t:
                base = a
        return base[1] + timedelta(seconds=t - base[0])

    def t_de(self, w: datetime) -> float:
        base = self.ancoras[0]
        for a in self.ancoras:
            if a[1] <= w:
                base = a
        return base[0] + (w - base[1]).total_seconds()

    def hora(self, t: float) -> str:
        return _hora(self.parede(t))


def _ev_limpo(ev: dict, t: float) -> dict:
    out = {"t": round(t, 4), "tipo": ev["tipo"]}
    if ev["tipo"] == "cc":
        out.update(cc=ev["cc"], valor=ev["valor"])
    else:
        out.update(nota=ev["nota"], vel=ev["vel"])
    out["canal"] = ev.get("canal", 0)
    return out


# ================================================================= gravação da aula (no servidor)
class GravacaoAula:
    def __init__(self, porta: str | None, origem: str = "página"):
        agora = datetime.now()
        pasta = P.GRAV / agora.strftime("%Y-%m-%d")
        pasta.mkdir(parents=True, exist_ok=True)
        base = pasta / f"aula-{agora:%H%M}"
        k = 2
        while base.with_suffix(".json").exists() or base.with_suffix(".jsonl").exists():
            base = pasta / f"aula-{agora:%H%M}-{k}"
            k += 1
        self.base = base
        self.inicio = agora
        self.id = PL.proximo_id_aula(agora.date(), P.GRAV, P.RAIZ)       # "aula N - AAAAMMDD": vai no "aula" das sessões
        self.perf0 = time.perf_counter()
        self.porta = porta
        self.estado = "gravando"
        self.eventos: list[dict] = []
        self.marcas: list[dict] = []
        self.relogio = Relogio([(0.0, agora)])
        self.lock = threading.Lock()
        self._n_escritos = (0, 0, 1)
        self._ult_json = 0.0
        self._parar = threading.Event()
        self._jsonl = open(base.with_suffix(".jsonl"), "a", encoding="utf-8", newline="\n")
        self._jsonl.write(json.dumps({"k": "cabecalho", "versao": 1, "tipo": "aula", "id": self.id,
                                      "inicio": agora.isoformat(timespec="milliseconds"), "porta": porta,
                                      "pid": os.getpid()}, ensure_ascii=False) + "\n")
        self._jsonl.flush()
        self.marcar("aula_inicio", origem=origem)
        self.salvar_json()
        self._thread = threading.Thread(target=self._laco, daemon=True)
        self._thread.start()

    # ---------------------------------------------------------------- entrada de dados
    @property
    def arquivo(self) -> str:
        return self.base.with_suffix(".json").relative_to(P.RAIZ).as_posix()

    def t(self, perf: float | None = None) -> float:
        return (time.perf_counter() if perf is None else perf) - self.perf0

    def evento(self, ev: dict, perf: float):
        if self.estado != "gravando":
            return
        with self.lock:
            self.eventos.append(_ev_limpo(ev, self.t(perf)))

    def marcar(self, tipo: str, perf: float | None = None, **info):
        t = self.t(perf)
        m = {"t": round(t, 3), "hora": self.relogio.hora(t), "tipo": tipo}
        m.update({k: v for k, v in info.items() if v is not None})
        with self.lock:
            self.marcas.append(m)
        return m

    # ---------------------------------------------------------------- disco
    def _laco(self):
        while not self._parar.wait(FLUSH_S):
            try:
                self._ancorar()
                self._escrever_jsonl()
                if time.time() - self._ult_json > JSON_S:
                    self.salvar_json()
            except Exception as e:  # não derruba a página por causa de disco
                print(f"(gravação da aula: {type(e).__name__}: {e})", flush=True)

    def _ancorar(self):
        t, w = self.t(), datetime.now()
        if abs((w - self.relogio.parede(t)).total_seconds()) > 0.25:
            with self.lock:
                self.relogio.ancoras.append([round(t, 3), w])

    def _ancoras_iso(self):
        return [[t, w.isoformat(timespec="milliseconds")] for t, w in self.relogio.ancoras]

    def _escrever_jsonl(self):
        with self.lock:
            ne, nm, na = self._n_escritos
            novos_e, novas_m = self.eventos[ne:], self.marcas[nm:]
            novas_a = self._ancoras_iso()[na:]
            self._n_escritos = (len(self.eventos), len(self.marcas), len(self.relogio.ancoras))
        if not novos_e and not novas_m and not novas_a:
            return
        linhas = [json.dumps({"k": "ancora", "t": t, "hora": w}) for t, w in novas_a]
        linhas += [json.dumps(dict(e, k="ev"), ensure_ascii=False) for e in novos_e]
        linhas += [json.dumps(dict(m, k="marca"), ensure_ascii=False) for m in novas_m]
        self._jsonl.write("\n".join(linhas) + "\n")
        self._jsonl.flush()

    def dados(self) -> dict:
        with self.lock:
            ev, mc, an = list(self.eventos), list(self.marcas), self._ancoras_iso()
        return montar_dados(self.inicio, self.porta, ev, mc, self.estado,
                            fim=None if self.estado == "gravando" else datetime.now(),
                            duracao_s=self.t(), ancoras=an, id=self.id)

    def salvar_json(self, dados: dict | None = None):
        dados = dados or self.dados()
        _gravar_atomico(self.base.with_suffix(".json"), dados)
        self._ult_json = time.time()

    def encerrar(self, estado: str = "encerrada", motivo: str | None = None) -> dict:
        if self.estado != "gravando":
            return self.dados()
        self._ancorar()
        self.marcar("aula_fim", estado=estado, motivo=motivo)
        self.estado = estado
        self._parar.set()
        self._thread.join(timeout=3)
        self._escrever_jsonl()
        d = self.dados()
        if motivo:
            d["motivo"] = motivo
        if aula_vazia(d):
            d["vazia"] = True
        self.salvar_json(d)
        P.salvar_mid(d["eventos"], self.base.with_suffix(".mid"), None, t_base=0.0)
        self._jsonl.close()
        try:
            self.base.with_suffix(".jsonl").unlink()
        except OSError:
            pass
        return d

    def status(self) -> dict:
        with self.lock:
            n = sum(1 for e in self.eventos if e["tipo"] == "on")
            ult = next((e["t"] for e in reversed(self.eventos) if e["tipo"] == "on"), None)
            ult = None if ult is None else self.relogio.hora(ult)
            n_ex = sum(1 for m in self.marcas if m["tipo"] == "exercicio_fim")
        return {"arquivo": self.arquivo, "id": self.id, "inicio": self.inicio.isoformat(timespec="seconds"),
                "estado": self.estado,
                "decorrido_s": round(self.t(), 1), "notas": n, "exercicios": n_ex,
                "ultima_nota": ult}

    def recente(self, **kw) -> dict:
        return trecho(dict(self.dados(), arquivo=self.arquivo), **kw)


def _gravar_atomico(caminho: Path, dados: dict):
    gravar_json(caminho, dados, indent=0)


def montar_dados(inicio: datetime, porta, eventos, marcas, estado, fim=None, duracao_s=None, ancoras=None,
                 id=None) -> dict:
    ons = [e for e in eventos if e["tipo"] == "on" and e.get("canal") != 9]
    vels = [e["vel"] for e in ons]
    resumo = {"notas": len(ons), "exercicios": sum(1 for m in marcas if m["tipo"] == "exercicio_fim"),
              "vel_media": round(st.mean(vels), 1) if vels else None,
              "extensao": [nome_pt(min(e["nota"] for e in ons)), nome_pt(max(e["nota"] for e in ons))] if ons else None,
              "arquivos_exercicios": [m["arquivo"] for m in marcas if m["tipo"] == "exercicio_fim" and m.get("arquivo")]}
    if duracao_s is None:
        duracao_s = max([e["t"] for e in eventos] + [m["t"] for m in marcas] + [0.0])
    return {"versao": 1, "tipo": "aula", "id": id, "estado": estado, "inicio": inicio.isoformat(timespec="milliseconds"),
            "fim": fim.isoformat(timespec="seconds") if fim else None, "duracao_s": round(duracao_s, 1),
            "porta": porta, "resumo": resumo,
            "ancoras": ancoras or [[0.0, inicio.isoformat(timespec="milliseconds")]],
            "marcas": marcas, "eventos": eventos}


def ler_jsonl(caminho: Path) -> dict:
    """Reconstrói a aula a partir do .jsonl (aula que caiu no meio)."""
    cab, ev, mc, an = {}, [], [], []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        try:
            x = json.loads(linha)
        except json.JSONDecodeError:
            continue                      # última linha cortada no meio
        k = x.pop("k", None)
        if k == "cabecalho":
            cab = x
        elif k == "ev":
            ev.append(x)
        elif k == "marca":
            mc.append(x)
        elif k == "ancora":
            an.append([x["t"], x["hora"]])
    inicio = datetime.fromisoformat(cab["inicio"]) if cab.get("inicio") else datetime.now()
    return montar_dados(inicio, cab.get("porta"), ev, mc, "gravando",
                        ancoras=[[0.0, inicio.isoformat(timespec="milliseconds")]] + an, id=cab.get("id"))


def carregar_aula(caminho: Path) -> dict:
    """Lê aula-HHMM.json; se o .jsonl ainda existe (aula gravando ou que caiu), ele é a fonte mais nova."""
    jl = caminho.with_suffix(".jsonl")
    d = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else None
    if jl.exists():
        dj = ler_jsonl(jl)
        if d is None or len(dj["eventos"]) + len(dj["marcas"]) >= len(d["eventos"]) + len(d["marcas"]):
            dj["estado"] = (d or {}).get("estado", "gravando")
            d = dj
    if d is None:
        raise FileNotFoundError(caminho)
    return d


def recuperar_interrompidas() -> list[str]:
    """Aulas que ficaram 'gravando' porque o processo caiu: fecha como interrompidas (com o que foi salvo)."""
    out = []
    for jl in sorted(P.GRAV.glob("*/aula-*.jsonl")):
        js = jl.with_suffix(".json")
        try:
            d = carregar_aula(js)
            if d["estado"] != "gravando":
                jl.unlink()
                continue
            d["estado"] = "interrompida"
            d["motivo"] = "a página foi fechada sem encerrar a aula (processo caiu ou foi morto)"
            d["fim"] = None
            if aula_vazia(d):
                d["vazia"] = True
            _gravar_atomico(js, d)
            P.salvar_mid(d["eventos"], js.with_suffix(".mid"), None, t_base=0.0)
            jl.unlink()
            out.append(js.relative_to(P.RAIZ).as_posix())
        except Exception as e:
            print(f"(não consegui recuperar {jl.name}: {e})")
    for js in sorted(P.GRAV.glob("*/aula-*.json")):      # json 'gravando' sem jsonl (raro)
        if js.with_suffix(".jsonl").exists():
            continue
        try:
            d = json.loads(js.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("estado") == "gravando":
            d["estado"], d["motivo"] = "interrompida", "a página foi fechada sem encerrar a aula"
            if aula_vazia(d):
                d["vazia"] = True
            _gravar_atomico(js, d)
            out.append(js.relative_to(P.RAIZ).as_posix())
    return out


def ultima_aula() -> Path | None:
    """Última aula gravada (a que está gravando conta; aula vazia não)."""
    gravando = {j.with_suffix(".json") for j in P.GRAV.glob("*/aula-*.jsonl")}
    arqs = sorted(set(P.GRAV.glob("*/aula-*.json")) | gravando, key=lambda p: (p.parent.name, p.stem))
    for a in reversed(arqs):
        if a in gravando:
            return a
        try:
            if aula_vazia(json.loads(a.read_text(encoding="utf-8"))):
                continue
        except Exception:
            pass
        return a
    return None


# ================================================================= trecho recente (o que o professor lê)
def notas_de(eventos: list[dict]) -> list[dict]:
    """Junta on/off em notas {t, nota, vel, dur} (dur None = ainda soando no fim dos dados)."""
    abertas: dict[tuple, list[dict]] = {}
    out = []
    for e in eventos:
        if e.get("canal") == 9 or e["tipo"] not in ("on", "off"):
            continue
        chave = (e.get("canal", 0), e["nota"])
        if e["tipo"] == "on":
            n = {"t": e["t"], "nota": e["nota"], "vel": e["vel"], "dur": None}
            abertas.setdefault(chave, []).append(n)
            out.append(n)
        elif abertas.get(chave):
            n = abertas[chave].pop(0)
            n["dur"] = round(e["t"] - n["t"], 3)
    return out


def trecho(d: dict, s: float | None = None, desde: str | None = None, ate: str | None = None) -> dict:
    """Recorte da aula: os últimos `s` segundos (padrão 30) ou desde um horário 'HH:MM[:SS]' (até outro)."""
    inicio = datetime.fromisoformat(d["inicio"])
    rel = Relogio(d.get("ancoras") or [(0.0, inicio)])
    fim_t = d["duracao_s"] if d.get("estado") != "gravando" else rel.t_de(datetime.now())
    # o relógio de parede (âncoras) pode ficar uns ms atrás do relógio das notas e marcas: o fim nunca corta a mais nova
    fim_t = max([fim_t] + [e["t"] for e in d["eventos"]] + [m["t"] for m in d.get("marcas") or []])

    def t_de(hora: str) -> float:
        partes = [float(x) for x in hora.split(":")]
        h, m, sec = (partes + [0, 0])[:3]
        alvo = inicio.replace(hour=int(h), minute=int(m), second=0, microsecond=0) + timedelta(seconds=sec)
        if alvo < inicio - timedelta(hours=12):
            alvo += timedelta(days=1)
        return rel.t_de(alvo)

    if desde:
        de_t = t_de(desde)
        ate_t = t_de(ate) if ate else fim_t
    else:
        ate_t = fim_t
        de_t = ate_t - (s if s else 30.0)
    de_t = max(0.0, de_t)
    notas = [n for n in notas_de(d["eventos"]) if de_t <= n["t"] <= ate_t]
    pedal = [e for e in d["eventos"] if e["tipo"] == "cc" and e.get("cc") == 64 and de_t <= e["t"] <= ate_t]
    marcas = [m for m in d.get("marcas", []) if de_t <= m["t"] <= ate_t]

    def hora(t):
        return rel.hora(t)

    # ataques agrupados (acordes)
    grupos = []
    for n in notas:
        if grupos and n["t"] - grupos[-1][0]["t"] <= ACORDE_S:
            grupos[-1].append(n)
        else:
            grupos.append([n])
    ataques = []
    for i, g in enumerate(grupos):
        g = sorted(g, key=lambda n: n["nota"])
        ataques.append({"t": round(g[0]["t"], 3), "hora": hora(g[0]["t"]),
                        "delta_ms": None if i == 0 else round((g[0]["t"] - grupos[i - 1][0]["t"]) * 1000),
                        "notas": [{"nota": n["nota"], "nome": nome_pt(n["nota"]), "vel": n["vel"], "dur_s": n["dur"]}
                                  for n in g],
                        "espalhamento_ms": round((max(n["t"] for n in g) - g[0]["t"]) * 1000) if len(g) > 1 else None})
    vels = [n["vel"] for n in notas]
    iois = [a["delta_ms"] for a in ataques if a["delta_ms"] is not None and a["delta_ms"] < 2500]
    resumo = {"notas": len(notas), "ataques": len(ataques),
              "vel_media": round(st.mean(vels), 1) if vels else None,
              "vel_min": min(vels) if vels else None, "vel_max": max(vels) if vels else None,
              "vel_cv_pct": round(100 * st.pstdev(vels) / st.mean(vels), 1) if len(vels) > 1 else None,
              "intervalo_mediano_ms": round(st.median(iois)) if iois else None,
              "extensao": [nome_pt(min(n["nota"] for n in notas)), nome_pt(max(n["nota"] for n in notas))] if notas else None,
              "pedal_baixou": sum(1 for e in pedal if e["valor"] >= 64)}
    return {"aula": {"arquivo": d.get("arquivo"), "id": d.get("id"), "inicio": d["inicio"], "estado": d.get("estado"),
                     "decorrido_s": round(fim_t, 1), "notas_total": sum(1 for e in d["eventos"] if e["tipo"] == "on")},
            "de": hora(de_t), "ate": hora(ate_t), "de_t": round(de_t, 3), "ate_t": round(ate_t, 3),
            "resumo": resumo, "ataques": ataques, "marcas": marcas,
            "pedal": [{"t": e["t"], "hora": hora(e["t"]), "valor": e["valor"]} for e in pedal]}


def texto_trecho(r: dict) -> str:
    a, rs = r["aula"], r["resumo"]
    ini = datetime.fromisoformat(a["inicio"])
    lin = [f"{(a.get('id') or 'Aula').capitalize()} · {ini:%Y-%m-%d %H:%M} · {a['estado']} · {a['decorrido_s'] / 60:.1f} min · {a['notas_total']} notas no total"
           + (f" · {a['arquivo']}" if a.get("arquivo") else ""),
           f"Trecho {r['de']} → {r['ate']} ({r['ate_t'] - r['de_t']:.0f} s): {rs['notas']} notas em {rs['ataques']} ataques"]
    if rs["notas"]:
        lin.append(f"  velocity média {rs['vel_media']} ({rs['vel_min']}–{rs['vel_max']}, CV {rs['vel_cv_pct']}%) · "
                   f"extensão {rs['extensao'][0]}–{rs['extensao'][1]}"
                   + (f" · intervalo mediano entre ataques {rs['intervalo_mediano_ms']} ms"
                      f" (≈ ♩ {60000 / rs['intervalo_mediano_ms']:.0f} se cada ataque fosse uma semínima)"
                      if rs["intervalo_mediano_ms"] else "")
                   + (f" · pedal {rs['pedal_baixou']}×" if rs["pedal_baixou"] else ""))
    itens = [(m["t"], 0, m) for m in r["marcas"]] + [(x["t"], 1, x) for x in r["ataques"]] \
        + [(p["t"], 2, p) for p in r["pedal"]]
    itens.sort(key=lambda x: (x[0], x[1]))
    if itens:
        lin.append("  hora           Δ ms  notas (velocity, duração s)")
    rotulos = {"aula_inicio": "▶ AULA COMEÇOU", "aula_fim": "■ AULA TERMINOU", "exercicio_inicio": "▶ exercício",
               "exercicio_fim": "■ exercício salvo", "exercicio_descartado": "□ exercício descartado", "registro": "· registro salvo", "terminal_abriu": "▷ terminal",
               "terminal_fechou": "◁ terminal", "mensagem": "💬"}
    for _, k, x in itens:
        if k == 0:
            if x["tipo"] == "mensagem":
                lin.append(f"  {x['hora']}        💬 {'aluno' if x.get('de') == 'aluno' else 'professor'}"
                           f" ({x.get('rotulo')}): {x.get('texto')}")
                continue
            info = " ".join(str(x[c]) for c in ("rotulo", "comando", "origem", "arquivo") if x.get(c))
            ok = x.get("aprovado")
            info += "" if ok is None else (" · ✓ aprovado" if ok else " · ✗ não aprovado")
            lin.append(f"  {x['hora']}        {rotulos.get(x['tipo'], x['tipo'])}: {info}".rstrip(": "))
        elif k == 1:
            ns = " + ".join("{} ({}, {})".format(n["nome"], n["vel"], "soando" if n["dur_s"] is None
                                                 else "%.2f" % n["dur_s"]) for n in x["notas"])
            esp = f"  [acorde espalhado {x['espalhamento_ms']} ms]" if x["espalhamento_ms"] else ""
            d = "" if x["delta_ms"] is None else str(x["delta_ms"])
            lin.append(f"  {x['hora']}  {d:>6}  {ns}{esp}")
        else:
            lin.append(f"  {x['hora']}          pedal {'↓' if x['valor'] >= 64 else '↑'}")
    if not itens:
        lin.append("  (nada tocado nesse intervalo)")
    return "\n".join(lin)


# ================================================================= hub (no servidor)
class Hub:
    """Recebe cada evento da entrada do servidor; grava na aula e repassa ao comando de terminal."""

    def __init__(self):
        self.cond = threading.Condition()
        self.buf: deque = deque(maxlen=20000)
        self.seq = 0
        self.aula: GravacaoAula | None = None
        self.terminal: dict | None = None
        self.ultimo_evento: float | None = None      # time.time() do último evento do piano (sinal)
        self.tecla_seq = 0                           # quantas vezes a tecla de comando foi tocada (página: Espaço)
        self.ao_responder = None                     # fn(nome): tecla de resposta ao professor (conversa.py)

    def receber(self, ev: dict, perf: float):
        self.ultimo_evento = time.time()
        a = self.aula
        if ev.get("resposta"):                       # tecla de resposta ao professor: não é música nem vai ao terminal
            if ev.get("tipo") == "on" and self.ao_responder:
                try:
                    self.ao_responder(ev["resposta"])
                except Exception:
                    pass
            return
        if ev.get("comando"):                        # tecla de comando: não é música, não entra na aula
            if ev.get("tipo") == "on" and self.terminal_ativo() is None:
                with self.cond:
                    self.tecla_seq += 1              # (com terminal usando o piano, ela é o Enter dele)
                    self.cond.notify_all()
        elif a is not None:
            a.evento(ev, perf)
        with self.cond:
            self.seq += 1
            x = {k: v for k, v in ev.items() if k != "t"}
            x.update(seq=self.seq, perf=perf)
            self.buf.append(x)
            self.cond.notify_all()

    def tecla_desde(self, seq: int, espera: float) -> int:
        """Long-poll da página: espera a tecla de comando passar de `seq` (ou o tempo acabar)."""
        with self.cond:
            self.cond.wait_for(lambda: self.tecla_seq > seq, timeout=max(0.0, min(espera, 25.0)))
            return self.tecla_seq

    def desde(self, seq: int, espera: float) -> tuple[int, list[dict]]:
        with self.cond:
            self.cond.wait_for(lambda: self.seq > seq, timeout=max(0.0, min(espera, 5.0)))
            if not self.buf or self.seq <= seq:
                return self.seq, []
            primeiro = self.buf[0]["seq"]
            return self.seq, list(itertools.islice(self.buf, max(0, seq + 1 - primeiro), None))

    # ---------------------------------------------------------------- comando de terminal usando o piano
    def terminal_ativo(self) -> dict | None:
        t = self.terminal
        if t and time.time() - t["visto"] > TERMINAL_VIVO_S:
            self.marcar("terminal_fechou", comando=t["comando"], motivo="parou de responder")
            self.terminal = None
            return None
        return t

    def abrir_terminal(self, comando: str) -> dict:
        self.terminal = {"id": uuid.uuid4().hex[:12], "comando": comando, "desde": time.time(), "visto": time.time()}
        self.marcar("terminal_abriu", comando=comando)
        return self.terminal

    def fechar_terminal(self, ident: str):
        t = self.terminal
        if t and t["id"] == ident:
            self.marcar("terminal_fechou", comando=t["comando"])
            self.terminal = None

    def visto(self, ident: str) -> bool:
        t = self.terminal
        if t and t["id"] == ident:
            t["visto"] = time.time()
            return True
        return False

    # ---------------------------------------------------------------- aula
    def marcar(self, tipo: str, **info):
        a = self.aula
        if a is not None and a.estado == "gravando":
            return a.marcar(tipo, **info)
        return None

    def ao_salvar(self, rel: str, dados: dict):
        """Gancho de piano.salvar_gravacao (gravações feitas pelo servidor ou avisadas pelo terminal)."""
        if dados.get("tipo") == "aula":
            return
        av = dados.get("avaliacao") or dados.get("veredito") or dados.get("resumo") or {}
        tipo = "exercicio_fim" if dados.get("eventos") else "registro"
        self.marcar(tipo, arquivo=rel, rotulo=dados.get("tipo"), aprovado=av.get("aprovado"))

    def iniciar_aula(self, porta: str | None, origem: str = "página") -> GravacaoAula:
        if self.aula is not None and self.aula.estado == "gravando":
            return self.aula
        self.aula = GravacaoAula(porta, origem)
        return self.aula

    def encerrar_aula(self, estado: str = "encerrada", motivo: str | None = None) -> dict | None:
        a = self.aula
        if a is None:
            return None
        if self.terminal:
            a.marcar("terminal_fechou", comando=self.terminal["comando"], motivo="aula encerrada com o terminal aberto")
        d = a.encerrar(estado, motivo)
        self.aula = None
        return {"arquivo": a.arquivo, "estado": d["estado"], "duracao_s": d["duracao_s"], "resumo": d["resumo"],
                "motivo": motivo}


# ================================================================= cliente (comandos de terminal / ./piano aula)
class Ocupado(RuntimeError):
    pass


def _req(url: str, dados: dict | None = None, timeout: float = 3.0) -> dict:
    corpo = None if dados is None else json.dumps(dados).encode("utf-8")
    r = urllib.request.Request(url, data=corpo, method="GET" if dados is None else "POST",
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode("utf-8"))
        except Exception:
            out = {"erro": str(e)}
        out["_http"] = e.code
        return out


def servidor_url() -> str | None:
    """URL da página aberta (lida de .servidor.json e confirmada com /api/ping), ou None."""
    try:
        info = json.loads(estado_servidor().read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(info['porta'])}"
        r = _req(url + "/api/ping", timeout=1.0)
        if r.get("ok") and r.get("pid") == info.get("pid"):
            return url
    except Exception:
        pass
    return None


class EntradaRemota(BaseEntrada):
    """Mesma interface da Entrada, mas os eventos vêm do servidor da página (que segura o piano)."""

    def __init__(self, url: str, comando: str):
        self.url = url
        self._iniciar_base()
        a = time.perf_counter()
        r = _req(url + "/api/terminal/abrir", {"comando": comando})
        b = time.perf_counter()
        if r.get("_http") == 409:
            raise Ocupado(r.get("erro"))
        if r.get("erro"):
            raise SemPiano(r["erro"])
        self.cliente, self.seq = r["cliente"], r["seq"]
        self.nome = f"{r['piano']} (pela página)"
        self.aula = r.get("aula")
        self.aula_data = r.get("aula_data")     # id da aula gravando na página: vai no "aula" das gravações deste comando
        off = r["perf"] - (a + b) / 2          # mesmo relógio no Windows → ~0
        self.offset = 0.0 if abs(off) < 0.05 else off
        self.erro = None
        self._fim = threading.Event()
        self._th = threading.Thread(target=self._laco, daemon=True)
        self._th.start()
        global _REMOTA_ATUAL
        _REMOTA_ATUAL = self
        if _avisar_servidor not in P.AO_SALVAR:
            P.AO_SALVAR.append(_avisar_servidor)
        if _aula_remota not in P.AULA_DE:
            P.AULA_DE.append(_aula_remota)

    def _laco(self):
        falhas = 0
        while not self._fim.is_set():
            try:
                r = _req(f"{self.url}/api/terminal/eventos?cliente={self.cliente}&desde={self.seq}&espera=0.5",
                         timeout=3.0)
                if r.get("erro"):
                    raise RuntimeError(r["erro"])
                falhas = 0
            except Exception as e:
                falhas += 1
                if falhas >= 4 and not self.erro:
                    self.erro = f"perdi a conexão com a página ({e}); as notas deste exercício podem estar incompletas"
                    print(f"\n  ✗ {self.erro}", flush=True)
                time.sleep(0.3)
                continue
            for x in r["eventos"]:
                if x["seq"] <= self.seq:
                    continue
                self.seq = x["seq"]
                perf = x["perf"] - self.offset
                ev = {k: v for k, v in x.items() if k not in ("seq", "perf")}
                ev["t"] = perf - self.t0
                self._registrar(ev, perf)
            self.seq = max(self.seq, r.get("seq", self.seq))

    def zerar(self):
        super().zerar()
        self._marca("exercicio_inicio", origem="terminal (tentativa)")

    def _marca(self, tipo, **info):
        try:
            _req(self.url + "/api/aula/marca", dict(info, tipo=tipo), timeout=1.0)
        except Exception:
            pass

    def fechar(self):
        if self._fim.is_set():
            return
        self._fim.set()
        try:
            _req(self.url + "/api/terminal/fechar", {"cliente": self.cliente}, timeout=1.0)
        except Exception:
            pass


_REMOTA_ATUAL: EntradaRemota | None = None


def _aula_remota():
    r = _REMOTA_ATUAL
    return r.aula_data if r is not None else None


def _avisar_servidor(rel, dados):
    """Gancho de piano.salvar_gravacao no processo de terminal: a aula marca o arquivo do exercício
    (vale também depois de fechar a entrada — o `capturar` salva depois de fechar)."""
    r = _REMOTA_ATUAL
    if r is None:
        return
    av = dados.get("avaliacao") or dados.get("resumo") or {}
    r._marca("exercicio_fim" if dados.get("eventos") else "registro", arquivo=rel, rotulo=dados.get("tipo"),
             aprovado=av.get("aprovado"))


# ================================================================= ./piano aula …
def _linha_sinal(s: dict) -> str:
    sp = s.get("piano_sinal")
    return f"\n{'' if sp['ok'] else '⚠ '}{sp['texto']}" if sp else ""


def _formatar_status(s: dict) -> str:
    if not s.get("ativa"):
        return ("Nenhuma aula gravando." + (f" Última: {s['ultima']}" if s.get("ultima") else "")) + _linha_sinal(s)
    a = s["aula"]
    return (f"● {(a.get('id') or 'Aula').capitalize()} gravando desde {a['inicio'][11:16]} ({a['decorrido_s'] / 60:.1f} min) · {a['notas']} notas · "
            f"{a['exercicios']} exercício(s) salvo(s) · última nota {a['ultima_nota'] or '—'}\n  {a['arquivo']}"
            + (f"\n  Encerrar: liberado a partir de {a['minimo_s'] / 60:.0f} min (faltam {a['faltam_s'] / 60:.1f})"
               if a.get("faltam_s") else "")
            + (f"\n  Terminal usando o piano agora: {s['terminal']}" if s.get("terminal") else "")
            + (f"\n  Sessões que terminarem agora ficam na aula {s['data_aula']}" if s.get("data_aula") else "")
            + _linha_sinal(s))


def cmd_aula(args, cfg):
    url = servidor_url()
    if args.acao in ("iniciar", "encerrar", "status") and not url:
        if args.acao == "status":
            u = ultima_aula()
            print("A página não está aberta (nenhuma aula pode estar gravando)."
                  + (f" Última aula: {u.relative_to(P.RAIZ).as_posix()}" if u else ""))
            return
        sys.exit("✗ A página não está aberta. A gravação da aula vive dentro dela: rode ./piano web "
                 "(ou ./piano web --aula, que já começa gravando) com o piano ligado.")
    if args.acao == "iniciar":
        r = _req(url + "/api/aula/iniciar", {})
        if r.get("erro"):
            sys.exit(f"✗ {r['erro']}")
        print(("Já estava gravando: " if r.get("ja_estava") else "● Gravando a aula: ") + r["aula"]["arquivo"])
        return
    if args.acao == "encerrar":
        corpo = {"forcar": True, "motivo": args.motivo} if getattr(args, "forcar", False) else {}
        r = _req(url + "/api/aula/encerrar", corpo)
        if r.get("erro"):
            sys.exit(f"✗ {'Trava de duração mínima: ' if r.get('trava') else ''}{r['erro']}")
        rs = r["resumo"]
        print(f"■ Aula {r['estado']}: {r['arquivo']} (+ .mid) · {r['duracao_s'] / 60:.1f} min · {rs['notas']} notas · "
              f"{rs['exercicios']} exercício(s)" + (f"\n  ⚠ {r['motivo']}" if r.get("motivo") else ""))
        return
    if args.acao == "status":
        r = _req(url + "/api/aula")
        print(json.dumps(r, ensure_ascii=False, indent=1) if args.json else _formatar_status(r))
        return
    # recente
    kw = {"s": args.s, "desde": args.desde, "ate": args.ate}
    r = None
    if url and not args.arquivo:
        q = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in kw.items() if v)
        r = _req(f"{url}/api/aula/recente?{q}")
        if r.get("erro"):
            r = None                       # sem aula ativa: cai para a última gravada
    if r is None:
        caminho = (P.RAIZ / args.arquivo) if args.arquivo else ultima_aula()
        if not caminho:
            sys.exit("Nenhuma gravação de aula ainda.")
        d = carregar_aula(caminho)
        d["arquivo"] = caminho.relative_to(P.RAIZ).as_posix() if caminho.is_relative_to(P.RAIZ) else str(caminho)
        if not args.desde and not args.s:
            kw["s"] = 30
        r = trecho(d, **kw)
        if d["estado"] == "gravando" and not url:
            r["aula"]["estado"] = "gravando? (a página não responde — se caiu, vira 'interrompida' ao reabrir)"
    print(json.dumps(r, ensure_ascii=False, indent=1) if args.json else texto_trecho(r))
