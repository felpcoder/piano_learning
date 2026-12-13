"""Página de exercícios no navegador: `./piano web`.

Servidor HTTP **só em 127.0.0.1** (nada sai da máquina), rodando no Python do Windows (que enxerga o piano).
A página (web/) desenha a partitura em SVG; aqui ficam o piano, o metrônomo, o avaliador e as gravações —
os mesmos da linha de comando, então `./piano ultimo`, `resumo` e o progresso enxergam tudo.

Modos: leitura (notas + ritmo, com clique) · notas (sem tempo: uma nota por vez) · ritmo (qualquer tecla).
"""
from __future__ import annotations

import contextlib
import heapq
import io
import json
import os
import random
import statistics as st
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import aula as A
import piano as P
import planos as PL
from avaliador import avaliar
from midi_io import BaseEntrada
from exercicios import (NIVEIS_RITMO, NOME_ARMADURA, construir_leitura, construir_ritmo, gerar_leitura, gerar_ritmo,
                        sortear_nomes)
from notacao import clave_para
from teoria import eh_tecla_preta, ler_nota, nome_pt, soletrar

WEB = P.RAIZ / "web"
CRIT = {
    "leitura": {"erros_max": 0, "faltas_max": 0, "extras_max": 0, "pct_bom_min": 85},
    "ritmo": {"pct_bom_min": 85, "faltas_max": 0, "extras_max": 0},
    "notas": {"acerto_min_pct": 90, "tempo_medio_max_s": 2.0},
    "teoria": {"acerto_min_pct": 90, "tempo_medio_max_s": 4.0},
    "tecnica": {},                   # técnica e peça: critérios do próprio exercício + padrão do avaliador por tipo
    "peca": {},
}
NOME_MODO = {"leitura": "Leitura (notas + ritmo)", "notas": "Só notas", "ritmo": "Só ritmo",
             "tecnica": "Técnica (escala/arpejo/acordes)", "peca": "Peça", "teoria": "Teoria no piano"}
MODOS_TOCAR = ("tecnica", "peca")    # exercícios "de tocar" (os mesmos de escala/acordes/tocar no terminal)
TIPOS = {"application/json": True}


# ----------------------------------------------------------------- relógio/entrada simulada (teste sem piano)
class EntradaSimulada(BaseEntrada):
    """Piano de mentira: entrega eventos agendados no instante certo, como o callback do rtmidi faria
    (vão para a rodada, para a gravação da aula e para os comandos de terminal ligados à página)."""

    nome = "piano simulado"

    def __init__(self):
        self._iniciar_base()
        self._pend: list = []
        self._k = 0
        self._cond = threading.Condition()
        threading.Thread(target=self._laco, daemon=True).start()

    def agendar(self, eventos):
        """eventos com 't' no relógio desta entrada (segundos desde t0)."""
        with self._cond:
            for e in eventos:
                self._k += 1
                heapq.heappush(self._pend, (e["t"], self._k, dict(e)))
            self._cond.notify()

    def injetar(self, ev):
        self._registrar(dict(ev, t=self.agora()))

    def _laco(self):
        while True:
            with self._cond:
                while not self._pend:
                    self._cond.wait()
                falta = self._pend[0][0] - self.agora()
                if falta > 0:
                    self._cond.wait(min(falta, 0.05))
                    continue
                _, _, ev = heapq.heappop(self._pend)
            self._registrar(ev)


# ----------------------------------------------------------------- estado
class Estado:
    def __init__(self, cfg, simular=False):
        self.cfg = cfg
        self.simular = simular
        self.lock = threading.Lock()
        self.ent = None
        self.erro_piano = None
        self.ex = None
        self.modo = None
        self.params = {}
        self.fase = "ocioso"         # ocioso · pronto · tocando · avaliando · resultado · erro
        self.grade = None
        self.resultado = None
        self.parar = False
        self.prog = None             # progresso do modo "notas"
        self.sessao = {"modo": None, "rodadas": [], "inicio": None}
        self.rng = random.Random()
        self.plano = None            # {"def", "i", "rodadas": [[...] por etapa], "inicio", "aula"}
        self.plano_fim = None        # resumo do último plano terminado
        self.aula = None             # aula marcada para as sessões livres
        self.t_base = time.perf_counter()
        self.fase_antes = None
        self.sim_proxima = None      # só --simular: roteiro da próxima rodada (testes)
        self.sim_saida = []          # só --simular: o que teria sido enviado ao som/piano (testes do Ouvir)
        # canal professor → página: eventos numerados (fim de rodada / fim de sessão de plano) para o
        # long-poll de /api/professor/aguardar; "base" = até onde o professor já viu; "pedido" = nº de aberturas
        self.prof = {"seq": 0, "eventos": [], "base": 0, "pedido": 0, "aguardando": 0, "ultimo_aberto": None}
        self.prof_cond = threading.Condition()
        self.hub = A.Hub()           # gravação da aula + piano para os comandos de terminal

    def conectar(self):
        if self.ent is not None:
            return True
        if self.simular:
            self.ent = EntradaSimulada()
            self.ent.ouvintes.append(self.hub.receber)
            return True
        from midi_io import Entrada, SemPiano
        try:
            self.ent = Entrada(self.cfg.get("porta_entrada"))
            self.ent.ouvintes.append(self.hub.receber)
            self.erro_piano = None
            return True
        except SemPiano as e:
            self.erro_piano = (f"{e} Se você ligou o piano depois de abrir esta página, clique em Encerrar e "
                               "abra de novo (./piano web): o Windows só mostra o piano para programas abertos depois.")
            return False


E: Estado | None = None


# ----------------------------------------------------------------- exercícios
def _nome(n):
    if n.get("p") is None:
        return None
    return n.get("nome") or soletrar(n["p"]).en()


def ex_publico(ex, modo):
    if modo == "teoria":
        return {"titulo": ex["titulo"], "modo": modo, "perguntas": ex["perguntas"], "compasso": "4/4", "bpm": 60,
                "notas": [], "clave": "sol", "duracao_b": 0, "criterios": ex["criterios"]}
    ps = [n["p"] for n in ex["notas"] if n.get("p") is not None]
    clave = "ritmo" if modo == "ritmo" else (clave_para(ps) if ps else "sol")
    if modo != "ritmo" and {"MD", "ME"} <= {n.get("mao") for n in ex["notas"]}:
        clave = "dupla"
    return {"titulo": ex["titulo"], "compasso": ex["compasso"], "bpm": ex["bpm"], "modo": modo,
            "anacruse": ex.get("anacruse", 0.0) or 0.0, "duracao_b": ex.get("duracao_b"), "clave": clave,
            "armadura": ex.get("armadura") or "C",
            "notas": [{"b": n["b"], "d": n["d"], "p": n.get("p"), "nome": _nome(n), "mao": n.get("mao"),
                       "dedo": n.get("dedo"), "art": n.get("art") or ex.get("art_padrao"), "acento": n.get("acento")}
                      for n in ex["notas"]],
            "dinamicas": [{k: s.get(k) for k in ("tipo", "de_b", "ate_b", "mao")}
                          for s in ex.get("dinamicas") or []],
            "texto": ex.get("texto") or [], "compasso_inicial": ex.get("compasso_inicial") or 1,
            "fonte": ex.get("fonte"), "bpm_original": ex.get("bpm_original"),
            "partitura": ex.get("partitura") or ex.get("padrao"), "comando": ex.get("comando"),
            "peca": ex.get("peca")}


def _faixa(par):
    clave, de, ate = P.FAIXAS.get(par.get("faixa") or "sol-basica", ("sol", "C4", "G4"))
    de = ler_nota(par.get("de") or de).midi
    ate = ler_nota(par.get("ate") or ate).midi
    if ate - de < 4:
        raise ValueError("A faixa precisa ter pelo menos 3 teclas brancas.")
    return de, ate


def gerar_notas_soltas(de, ate, n, saltos, rng, acidentes="nenhum"):
    nomes, armadura = sortear_nomes(n, de, ate, max(1, saltos), acidentes, rng, prob_acidente=0.2)
    toks = []
    for k, nome in enumerate(nomes):
        toks.append(nome + "/q")
        if k % 4 == 3 and k < n - 1:
            toks.append("|")
    return " ".join(toks), armadura


def _sufixo_acid(acidentes):
    if acidentes == "alguns":
        return " — com ♯/♭"
    if acidentes in NOME_ARMADURA and acidentes != "C":
        return f" — {NOME_ARMADURA[acidentes]}"
    return ""


def exercicio_de_tocar(par):
    """Modos `tecnica` e `peca`: o MESMO exercício que o terminal monta (`./piano escala|acordes|tocar`).

    tecnica: {"comando": "escala --tom C --maos MD --figura e --bpm 60"} (o texto dos treinos em habilidades.json)
    peca:    {"nome": "ode-alegria-mj", "compassos": "1-4", "so_mao": "MD"}
    `bpm` (opcional) troca o andamento; critérios = os do exercício + os da habilidade + `criterios` extras.
    """
    import argparse
    import shlex
    from exercicios import carregar_habilidades
    modo = par.get("modo")
    if modo == "tecnica":
        comando = str(par.get("comando") or "").strip()
        if not comando:
            raise ValueError("técnica: falta o comando (ex.: \"escala --tom C --maos MD --bpm 60\")")
        try:
            toks = shlex.split(comando)
        except ValueError as e:
            raise ValueError(f"comando inválido: {e}")
        if not toks or toks[0] not in ("escala", "acordes"):
            raise ValueError(f"técnica aceita só 'escala …' ou 'acordes …' (veio: {comando!r})")
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                sub = P.construir_parser().parse_args(toks)
        except SystemExit:
            msg = (err.getvalue().strip().splitlines() or ["?"])[-1]
            raise ValueError(f"comando inválido ({comando}): {msg}")
        if par.get("bpm"):
            sub.bpm = float(par["bpm"])
        ex = (P.ex_escala if sub.cmd == "escala" else P.ex_acordes)(sub)
        ex["comando"] = comando
    elif modo == "peca":
        nome = str(par.get("nome") or "").strip()
        if not nome:
            raise ValueError("peça: falta o nome (ver /api/pecas)")
        comp = par.get("compassos") or None
        if comp:
            partes = str(comp).split("-")
            if len(partes) != 2 or not all(x.strip().isdigit() for x in partes) or int(partes[0]) > int(partes[1]):
                raise ValueError(f"compassos precisa ser 'a-b' com a ≤ b (veio: {comp!r})")
        so = par.get("so_mao") or None
        if so not in (None, "MD", "ME"):
            raise ValueError("so_mao precisa ser MD ou ME")
        try:
            ex = P.ex_peca(argparse.Namespace(nome=nome, compassos=comp, bpm=float(par["bpm"]) if par.get("bpm") else None,
                                              so_mao=so))
        except FileNotFoundError as e:
            raise ValueError(str(e))
        if not ex["notas"]:
            raise ValueError(f"o trecho {comp} de '{nome}' não tem notas" + (f" na {so}" if so else ""))
        ex["peca"] = {"nome": nome, "compassos": comp, "so_mao": so}
    else:
        raise ValueError(f"modo de tocar desconhecido: {modo}")
    crit = dict(ex.get("criterios") or {})
    hab = par.get("habilidade")
    if hab:
        item = carregar_habilidades().get(hab)
        if item and item.get("criterios"):
            crit.update(item["criterios"])
    crit.update(par.get("criterios") or {})
    ex["criterios"] = crit
    arts = {n.get("art") or ex.get("art_padrao") for n in ex["notas"]}
    for chave, art, nome in (("legato_min_pct", "leg", "legato"), ("staccato_min_pct", "st", "staccato")):
        if crit.get(chave) is not None and art not in arts:
            raise ValueError(f"o critério {chave} não tem como ser medido: o exercício não tem notas em {nome} "
                             f"(use --articulacao {nome} no comando, ou tire o critério)")
    return ex


def listar_pecas():
    """Peças e exercícios na DSL (exercicios/pecas, exercicios/tecnica) para o modo `peca`."""
    from exercicios import PASTA_EX, carregar_peca
    out = []
    for f in sorted(PASTA_EX.glob("*/*.json")):
        if f.parent.name not in ("pecas", "tecnica"):
            continue
        try:
            ex = carregar_peca(str(f))
        except Exception as e:
            out.append({"nome": f.stem, "pasta": f.parent.name, "erro": f"{type(e).__name__}: {e}"})
            continue
        bpc = P.tempos_por_compasso(ex["compasso"])
        n_comp = int(round((ex["duracao_b"] - ex.get("anacruse", 0)) / bpc))
        out.append({"nome": f.stem, "pasta": f.parent.name, "titulo": ex["titulo"], "compasso": ex["compasso"],
                    "bpm": ex["bpm"], "compassos": n_comp, "habilidade": ex.get("habilidade"),
                    "maos": sorted({n.get("mao") for n in ex["notas"] if n.get("mao")})})
    return out


def _chave_sessao(modo, ex):
    """Leitura/ritmo/notas: a sessão junta partituras novas do mesmo modo. Técnica/peça: só o mesmo exercício
    (o ♩ pode mudar dentro da sessão)."""
    if modo == "tecnica":
        import shlex
        toks = shlex.split(ex.get("comando") or "")
        sem_bpm = [t for k, t in enumerate(toks) if t != "--bpm" and (k == 0 or toks[k - 1] != "--bpm")]
        return "tecnica:" + " ".join(sem_bpm)
    if modo == "peca":
        return "peca:" + json.dumps(ex.get("peca"), sort_keys=True)
    if modo == "teoria":
        return "teoria:" + ",".join(ex["params"]["tipos"])
    return modo


def exercicio_de_teoria(par, rng):
    """{"modo": "teoria", "tipos": "passo,triade", "n": 10, "qualidades": "M,m", "fundamental": true, "raizes": "C,D"}"""
    import teoria_quiz as Q
    lista = lambda v: [x.strip() for x in (v.split(",") if isinstance(v, str) else (v or [])) if x.strip()]  # noqa: E731
    tipos = lista(par.get("tipos")) or ["passo"]
    ruins = [t for t in tipos if t not in Q.TIPOS]
    if ruins:
        raise ValueError(f"tipo de pergunta desconhecido: {', '.join(ruins)} (use {', '.join(Q.TIPOS)})")
    qual = lista(par.get("qualidades")) or ["M", "m"]
    if any(q not in Q.TRIADES for q in qual):
        raise ValueError("qualidades: M (maior) e/ou m (menor)")
    n = int(par.get("n") or 10)
    if not 1 <= n <= 40:
        raise ValueError("n entre 1 e 40")
    raizes = lista(par.get("raizes")) or None
    try:
        perguntas = Q.gerar(tipos, n, rng, raizes=raizes, qualidades=qual, fundamental=par.get("fundamental", True)
                            not in (False, "false", "0", 0))
    except ValueError as e:
        raise ValueError(f"teoria: {e}")
    nomes = {"passo": "tom/semitom", "intervalo": "intervalos", "triade": "tríades", "escala": "escalas pela fórmula"}
    return {"titulo": "Teoria no piano — " + ", ".join(nomes[t] for t in tipos) + f" ({n} perguntas)",
            "tipo": "teoria", "perguntas": perguntas, "notas": [], "compasso": "4/4", "bpm": 60,
            "criterios": dict(Q.CRITERIOS_PADRAO), "params": {"tipos": tipos, "n": n, "qualidades": qual}}


def novo_exercicio(par, rng=None):
    modo = par.get("modo", "leitura")
    if modo == "teoria":
        ex = exercicio_de_teoria(par, rng or (E.rng if E else random.Random()))
        if par.get("habilidade"):
            ex["habilidade"] = par["habilidade"]
            from exercicios import carregar_habilidades
            item = carregar_habilidades().get(par["habilidade"]) or {}
            ex["criterios"].update({k: v for k, v in (item.get("criterios") or {}).items()
                                    if k in ("acerto_min_pct", "tempo_medio_max_s")})
        ex["criterios"].update(par.get("criterios") or {})
        return modo, ex
    if modo in MODOS_TOCAR:
        ex = exercicio_de_tocar(par)
        if par.get("habilidade"):
            ex["habilidade"] = par["habilidade"]
        return modo, ex
    if modo not in CRIT:
        raise ValueError(f"modo desconhecido: {modo}")
    bpm = float(par.get("bpm") or 60)
    nivel = int(par.get("nivel") or 1)
    compasso = par.get("compasso") or None
    compassos = int(par.get("compassos") or 2)
    saltos = int(par.get("saltos") or 2)
    acidentes = par.get("acidentes") or "nenhum"
    rng = rng or (E.rng if E else random.Random())
    if par.get("fonte"):
        from exercicios import exercicio_da_musica
        ex = exercicio_da_musica(par["fonte"], modo, bpm)
    elif modo == "ritmo":
        padrao, comp = gerar_ritmo(nivel, compasso, compassos, rng)
        ex = construir_ritmo(padrao, comp, bpm, nivel=nivel)
    elif modo == "notas":
        de, ate = _faixa(par)
        linha, arm = gerar_notas_soltas(de, ate, int(par.get("n") or 8), saltos, rng, acidentes)
        ex = construir_leitura(linha, "4/4", bpm, armadura=arm)
        ex["titulo"] = f"Só notas — {nome_pt(de)} a {nome_pt(ate)}" + _sufixo_acid(acidentes)
    else:
        de, ate = _faixa(par)
        arm = "C"
        if par.get("partitura"):
            linha, comp = par["partitura"], compasso or "4/4"
            arm = par.get("armadura") or "C"
        else:
            linha, comp = gerar_leitura(nivel, de, ate, compasso, compassos, saltos, rng, acidentes)
            arm = gerar_leitura.ultima_armadura
        ex = construir_leitura(linha, comp, bpm, mao="MD" if de >= 57 else "ME", nivel=nivel, armadura=arm)
        ex["titulo"] += _sufixo_acid(acidentes)
    ex["criterios"] = dict(CRIT[modo])
    if par.get("habilidade"):
        ex["habilidade"] = par["habilidade"]
    return modo, ex


# ----------------------------------------------------------------- marcas do resultado
CLASSE = {"perfeito": "ok", "bom": "bom", "aceitavel": "aceitavel", "fora": "fora"}


def marcas_de(av, ex):
    marcas = []
    for d, n in zip(av["detalhe"], ex["notas"]):
        dev = d.get("vs_metronomo_ms", d.get("desvio_ms"))
        m = {"status": d["status"], "classe": d.get("classe"), "desvio_ms": dev}
        if d["status"] == "errada":
            try:
                m["tocada"] = ler_nota(d["tocada"]).en()
            except Exception:
                m["tocada"] = d.get("tocada")
        marcas.append(m)
    extras = []
    for x in av.get("extras") or []:
        try:
            p = ler_nota(x["tocada"]).midi if x.get("tocada") else None
        except Exception:
            p = None
        extras.append({"b": x.get("b"), "p": p, "nome": soletrar(p).en() if p is not None else None})
    return marcas, extras


def resultado_de(av, ex, arquivo):
    marcas, extras = marcas_de(av, ex)
    n = av["notas"]
    return {"aprovado": av["aprovado"], "pontuacao": av.get("pontuacao"),
            "notas": {"certas": n["corretas"], "total": n["esperadas"], "erradas": n["erradas"],
                      "faltando": n["faltando"], "extras": n["extras"]},
            "pct_bom": (av.get("ritmo") or {}).get("pct_bom"),
            "desvio_medio_ms": av["tempo"].get("desvio_medio_ms"),
            "bpm_real": av["tempo"].get("bpm_real"),
            "observacoes": av["observacoes"], "marcas": marcas, "extras": extras, "arquivo": arquivo,
            "tecnica": metricas_tecnica(av)}


def metricas_tecnica(av):
    """O que o avaliador mede além de nota/tempo (mãos, acordes, articulação, volume, polegar, critérios)."""
    out = {}
    t = av.get("tempo") or {}
    for k in ("bpm_alvo", "bpm_real", "desvio_max_ms", "hesitacoes", "tendencia_vs_metronomo_ms"):
        if t.get(k) is not None:
            out[k] = t[k]
    if t.get("deriva"):
        out["deriva"] = t["deriva"]
    if av.get("maos"):
        out["maos"] = av["maos"]
    if av.get("acordes"):
        out["acordes"] = av["acordes"]
    art = {k: v for k, v in (av.get("articulacao") or {}).items() if k in ("legato", "staccato")}
    if art:
        out["articulacao"] = art
    din = av.get("dinamica") or {}
    if din:
        out["dinamica"] = {k: din[k] for k in ("vel_media", "cv_pct", "vel_media_MD", "vel_media_ME", "checagens",
                                                "equilibrio") if k in din}
    ded = av.get("dedilhado")
    if ded:
        out["dedilhado"] = ded
    crit = av.get("criterios") or {}
    if crit:
        out["criterios"] = [{"nome": k, "desc": c.get("desc"), "valor": c.get("valor"), "ok": c.get("ok")}
                            for k, c in crit.items()]
    out["pontuacao"] = av.get("pontuacao")
    return out


# ----------------------------------------------------------------- execução de uma rodada
def _set_grade(g):
    with E.lock:
        E.grade = dict(g)
        E.fase = "tocando"


def _rodada_tempo(ex, modo, click, contagem):
    from midi_io import Clique
    bpm = ex["bpm"]
    if E.simular:
        eventos, grade = _simular_tempo(ex, contagem)
    else:
        clique = Clique(click, E.cfg.get("porta_saida"))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                eventos, grade = P.capturar_exercicio(E.ent, ex, clique, bpm, contagem, False, E.cfg,
                                                      parar=lambda: E.parar, ao_iniciar=_set_grade)
        finally:
            clique.fechar()
    with E.lock:
        E.fase = "avaliando"
    av = avaliar(ex, eventos, grade)
    if modo in MODOS_TOCAR:
        tipo = ex.get("tipo") or modo                  # escala · tecnica · acordes · peca (como no terminal)
    else:
        tipo = "leitura" if modo == "leitura" else "ritmo"
    caminho = P.salvar_gravacao({"tipo": tipo, "modo": modo, "origem": "web", "habilidade": ex.get("habilidade"),
                                 "nivel": ex.get("nivel"), "porta": E.ent.nome, "exercicio": ex, "grade": grade,
                                 "eventos": eventos, "avaliacao": av},
                                f"{tipo}-web", eventos, bpm)
    rel = caminho.relative_to(P.RAIZ).as_posix()
    res = resultado_de(av, ex, rel)
    res["grade"] = {"t0": grade["t0"], "spb": grade["spb"]} if grade else None
    res["tocadas"] = _tocadas(eventos, grade)
    n = av["notas"]
    rodada = {"partitura": ex.get("partitura") or ex.get("padrao"), "compasso": ex["compasso"], "bpm": bpm,
              "arquivo": rel, "aprovado": av["aprovado"], "notas_certas": n["corretas"],
              "notas_total": n["esperadas"], "erros": n["erradas"] + n["faltando"] + n["extras"],
              "pct_bom": (av.get("ritmo") or {}).get("pct_bom"),
              "desvio_medio_ms": av["tempo"].get("desvio_medio_ms")}
    return res, rodada


def _tocadas(eventos, grade):
    if not grade:
        return []
    t0, spb = grade["t0"] + (grade.get("latencia_s") or 0), grade["spb"]
    return [{"b": round((e["t"] - t0) / spb, 4), "p": e["nota"]}
            for e in eventos if e["tipo"] == "on" and e.get("canal") != 9]


def _simular_tempo(ex, contagem):
    from simular import simular
    bpc = P.tempos_por_compasso(ex["compasso"])
    spb = 60.0 / ex["bpm"]
    roteiro, E.sim_proxima = E.sim_proxima, None      # teste: o que a próxima rodada simulada deve "tocar"
    if roteiro is not None:
        erradas = {int(k): ex["notas"][int(k)]["p"] + int(v) for k, v in (roteiro.get("erradas") or {}).items()}
        ev, gr = simular(ex, bpm_real=roteiro.get("bpm_real") or ex["bpm"], jitter_ms=roteiro.get("jitter_ms", 8),
                         com_grade=True, semente=roteiro.get("semente", 1), erradas=erradas,
                         assinc_me_ms=roteiro.get("assinc_me_ms", 0.0))
    else:
        erradas = {}
        if ex["notas"] and ex["notas"][0].get("p") is not None and E.rng.random() < 0.5:
            k = E.rng.randrange(len(ex["notas"]))
            erradas[k] = ex["notas"][k]["p"] + 2
        ev, gr = simular(ex, bpm_real=ex["bpm"], jitter_ms=E.rng.choice([12, 30, 70]), com_grade=True,
                         semente=E.rng.randrange(10 ** 6), erradas=erradas)
    agora = E.ent.agora()
    t0 = agora + 0.4 + contagem * bpc * spb
    desloc = t0 - gr["t0"]
    for e in ev:
        e["t"] += desloc
    gr = dict(gr, t0=t0, contagem_b=contagem * bpc, clique="simulado")
    E.ent.zerar()
    E.ent.agendar(ev)
    _set_grade(gr)
    fim = t0 + (ex["duracao_b"] + 0.5) * spb
    while E.ent.agora() < fim and not E.parar:
        time.sleep(0.03)
    return E.ent.copiar_eventos(), gr


def _rodada_notas(ex):
    """Sem tempo: cada nota acende; tocou certo, avança; errou, fica (e conta como erro)."""
    alvo = [n for n in ex["notas"] if n.get("p") is not None]
    prog = {"idx": 0, "marcas": [{"status": "pendente", "tentativas": [], "tempo_s": None} for _ in alvo]}
    with E.lock:
        E.prog = prog
        E.fase = "tocando"
        E.grade = None
    eventos = []
    if not E.simular:
        E.ent.limpar_fila()
    t_nota = time.perf_counter()
    while prog["idx"] < len(alvo) and not E.parar:
        if E.simular:
            time.sleep(E.rng.uniform(0.6, 1.8))
            p = alvo[prog["idx"]]["p"] if E.rng.random() > 0.2 else alvo[prog["idx"]]["p"] + 1
            ev = {"t": E.ent.agora(), "tipo": "on", "nota": p, "vel": 64, "canal": 0}
            E.ent.injetar(ev)
            E.ent.injetar(dict(ev, tipo="off", vel=0))
        else:
            ev = E.ent.proxima_nota(timeout=0.2)
            if not ev or ev.get("tipo") != "on":
                continue
        eventos.append(ev)
        m = prog["marcas"][prog["idx"]]
        with E.lock:
            if ev["nota"] == alvo[prog["idx"]]["p"]:
                m["status"] = "ok" if not m["tentativas"] else "corrigida"
                m["tempo_s"] = round(time.perf_counter() - t_nota, 2)
                prog["idx"] += 1
                t_nota = time.perf_counter()
            else:
                m["tentativas"].append(soletrar(ev["nota"]).en())
    with E.lock:
        E.fase = "avaliando"
    feitas = [m for m in prog["marcas"] if m["status"] != "pendente"]
    certas = sum(1 for m in feitas if m["status"] == "ok")
    tempos = [m["tempo_s"] for m in feitas if m["tempo_s"] is not None]
    acerto = round(100 * certas / len(alvo), 1) if alvo else 0
    tmed = round(st.mean(tempos), 2) if tempos else None
    crit = ex["criterios"]
    aprovado = (len(feitas) == len(alvo) and acerto >= crit["acerto_min_pct"]
                and tmed is not None and tmed <= crit["tempo_medio_max_s"])
    obs = []
    errou = [(alvo[i], m) for i, m in enumerate(prog["marcas"]) if m["tentativas"]]
    if errou:
        obs.append("Errou: " + "; ".join(f"{nome_pt(n['p'])} (tocou {', '.join(nome_pt(ler_nota(t).midi) for t in m['tentativas'])})"
                                        for n, m in errou))
    lentas = [nome_pt(alvo[i]["p"]) for i, m in enumerate(prog["marcas"])
              if m["tempo_s"] and m["tempo_s"] > crit["tempo_medio_max_s"] * 1.5]
    if lentas:
        obs.append("Demorou nas notas: " + ", ".join(lentas))
    if len(feitas) < len(alvo):
        obs.append(f"Parou antes do fim ({len(feitas)}/{len(alvo)}).")
    caminho = P.salvar_gravacao({"tipo": "leitura-notas", "origem": "web", "habilidade": ex.get("habilidade"),
                                 "porta": E.ent.nome, "exercicio": ex, "eventos": eventos,
                                 "respostas": prog["marcas"],
                                 "avaliacao": {"aprovado": aprovado, "acerto_pct": acerto, "tempo_medio_s": tmed,
                                               "criterios": crit, "observacoes": obs}},
                                "notas-web")
    rel = caminho.relative_to(P.RAIZ).as_posix()
    res = {"aprovado": aprovado, "acerto_pct": acerto, "tempo_medio_s": tmed, "observacoes": obs,
           "marcas": prog["marcas"], "arquivo": rel,
           "notas": {"certas": certas, "total": len(alvo), "erradas": len(errou), "faltando": len(alvo) - len(feitas),
                     "extras": 0}}
    rodada = {"partitura": ex.get("partitura"), "compasso": ex["compasso"], "bpm": None, "arquivo": rel,
              "aprovado": aprovado, "notas_certas": certas, "notas_total": len(alvo), "erros": len(errou),
              "pct_bom": None, "desvio_medio_ms": None, "tempo_medio_s": tmed}
    return res, rodada


def _rodada_teoria(ex):
    """Perguntas de teoria respondidas no piano (sem metrônomo). Errou: a pergunta fica até acertar."""
    import teoria_quiz as Q
    roteiro, E.sim_proxima = E.sim_proxima, None
    # --simular: roteiro["teoria"] = tentativas por pergunta ([[ [alturas], ... ], ...]; "certa" = a resposta
    # certa; pausa_s = tempo de pensar). Sem roteiro: acerta, errando 1 em 5 de primeira.
    plano_sim = (roteiro or {}).get("teoria")
    pausa = float((roteiro or {}).get("pausa_s", 0.8))
    E.ent.limpar_fila()
    s = Q.Sessao(ex["perguntas"], ex["criterios"], inicio=E.ent.agora())
    prog = {"idx": 0, "marcas": s.marcas, "ultimo": None}
    with E.lock:
        E.prog, E.fase, E.grade = prog, "tocando", None
    eventos, respondida = [], -1

    def simular_resposta(idx):                                   # agenda todas as tentativas desta pergunta
        per = s.perguntas[idx]
        if plano_sim is not None:
            tent = plano_sim[idx] if idx < len(plano_sim) else []
        else:
            tent = ([[Q.resposta_certa(per)[0] + 1] + Q.resposta_certa(per)[1:]] if E.rng.random() < 0.2 else [])
            tent.append("certa")
        dt = 0.01 if per["tipo"] == "triade" else 0.15
        t, evs = E.ent.agora(), []
        for alturas in tent:
            alturas = Q.resposta_certa(per) if alturas == "certa" else alturas
            t += pausa
            for k, a in enumerate(alturas):
                evs += [{"t": t + k * dt, "tipo": "on", "nota": a, "vel": 64, "canal": 0},
                        {"t": t + k * dt + 0.1, "tipo": "off", "nota": a, "vel": 0, "canal": 0}]
            t += len(alturas) * dt + Q.JANELA_ACORDE_S + 0.1
        E.ent.agendar(evs)

    while not s.fim and not E.parar:
        if E.simular and respondida != s.idx:
            respondida = s.idx
            simular_resposta(s.idx)
        ev = E.ent.proxima_nota(timeout=0.05)
        if ev and ev.get("tipo") == "on":
            eventos.append(ev)
            r = s.receber(ev["t"], ev["nota"])
        else:
            r = s.tick(E.ent.agora())
        if r:
            with E.lock:
                prog["idx"], prog["ultimo"] = s.idx, {k: r.get(k) for k in ("evento", "idx", "tocado", "motivo")}
    with E.lock:
        E.fase = "avaliando"
    res = s.resultado()
    caminho = P.salvar_gravacao({"tipo": "teoria", "modo": "teoria", "origem": "web", "habilidade": ex.get("habilidade"),
                                 "porta": E.ent.nome, "exercicio": ex, "eventos": eventos, "respostas": s.marcas,
                                 "avaliacao": res}, "teoria-web")
    rel = caminho.relative_to(P.RAIZ).as_posix()
    out = {"aprovado": res["aprovado"], "acerto_pct": res["acerto_pct"], "tempo_medio_s": res["tempo_medio_s"],
           "observacoes": res["observacoes"], "marcas": s.marcas, "arquivo": rel, "criterios": res["criterios"],
           "notas": {"certas": res["certas"], "total": res["total"], "erradas": res["erradas"],
                     "faltando": res["faltando"], "extras": 0}}
    rodada = {"partitura": None, "compasso": "4/4", "bpm": None, "arquivo": rel, "aprovado": res["aprovado"],
              "notas_certas": res["certas"], "notas_total": res["total"], "erros": res["erradas"],
              "pct_bom": None, "desvio_medio_ms": None, "tempo_medio_s": res["tempo_medio_s"],
              "acerto_pct": res["acerto_pct"]}
    return out, rodada


def _agora():
    return E.ent.agora() if E.ent is not None else time.perf_counter() - E.t_base


class _SaidaGravadora:
    """--simular: em vez de tocar, registra (instante, mensagem MIDI) — os testes conferem ordem e tempos."""
    nome = "saída simulada"

    def __init__(self):
        self.mo = self
        E.sim_saida = []

    def send_message(self, msg):
        E.sim_saida.append((time.perf_counter(), list(msg)))

    def nota(self, p, vel=90, canal=0):
        self.send_message([0x90 | canal, p, vel])

    def soltar(self, p, canal=0):
        self.send_message([0x80 | canal, p, 0])

    def fechar(self):
        pass


def _abrir_saida(click):
    if E.simular:
        return _SaidaGravadora()
    from midi_io import Saida
    prefer = E.cfg.get("porta_saida") if click == "piano" else "Microsoft GS Wavetable"
    for p in (prefer, None):
        try:
            return Saida(p)
        except Exception:
            continue
    return None


def ouvir_gravacao_inicio(rel, click):
    """Valida e devolve o que tocar: eventos (ataque, soltura, pedal) da gravação, sem cliques do metrônomo."""
    caminho = (P.RAIZ / rel).resolve()
    if P.GRAV.resolve() not in caminho.parents or caminho.suffix != ".json":
        raise ValueError("arquivo fora de gravacoes/")
    d = json.loads(caminho.read_text(encoding="utf-8"))
    evs = sorted((e for e in d.get("eventos") or [] if e.get("canal") != 9 and
                  (e["tipo"] in ("on", "off") or (e["tipo"] == "cc" and e.get("cc") == 64))), key=lambda e: e["t"])
    if not any(e["tipo"] == "on" for e in evs):
        raise ValueError("essa gravação não tem notas para ouvir")
    gr = d.get("grade") or {}
    t1 = evs[0]["t"]
    b0 = ((t1 - (gr.get("latencia_s") or 0) - gr["t0"]) / gr["spb"]) if gr.get("t0") is not None and gr.get("spb") else None
    return evs, {"dur_s": round(evs[-1]["t"] - t1, 3), "b0": b0, "spb": gr.get("spb")}


def _ouvir_gravacao(evs, click, rel):
    """Toca a gravação (não grava, não conta rodada). Parar solta todas as notas e o pedal."""
    from midi_io import Agenda
    saida = _abrir_saida(click)
    E.hub.marcar("ouvir_gravacao", arquivo=rel, origem="página")
    atraso, t1 = 0.4, evs[0]["t"]
    perf0 = time.perf_counter() + atraso
    soando = set()
    acoes = []
    if saida:
        for e in evs:
            if e["tipo"] == "on":
                f = (lambda p=e["nota"], v=e.get("vel", 80): (saida.nota(p, v, 0), soando.add(p)))
            elif e["tipo"] == "off":
                f = (lambda p=e["nota"]: (saida.soltar(p, 0), soando.discard(p)))
            else:
                f = (lambda v=e.get("valor", 0): saida.mo.send_message([0xB0, 64, v]))
            acoes.append((perf0 + e["t"] - t1, f))
    ag = Agenda(acoes)
    ag.start()
    fim = perf0 + evs[-1]["t"] - t1 + 0.2
    while time.perf_counter() < fim and not E.parar:
        time.sleep(0.02)
    ag.parar()
    if saida:
        for p in sorted(soando):
            saida.soltar(p, 0)
        saida.mo.send_message([0xB0, 64, 0])                  # pedal solto
        saida.mo.send_message([0xB0, 123, 0])                 # todas as notas desligadas
        saida.fechar()
    with E.lock:
        E.fase = E.fase_antes or "pronto"


def _ouvir(click):
    """Toca o exercício atual (sem gravar nada) para o aluno ouvir, com o cursor andando."""
    from midi_io import Agenda
    ex = E.ex
    spb = 60.0 / ex["bpm"]
    saida = None
    if not E.simular:
        from midi_io import Saida
        prefer = E.cfg.get("porta_saida") if click == "piano" else "Microsoft GS Wavetable"
        try:
            saida = Saida(prefer)
        except Exception:
            try:
                saida = Saida(None)
            except Exception:
                saida = None
    atraso = 0.6
    perf0 = time.perf_counter() + atraso
    acoes = []
    if saida:
        for n in ex["notas"]:
            p, canal, vel = (n["p"], 0, 80) if n.get("p") is not None else (76, 9, 100)
            dur = n["d"] if ex.get("tipo") != "ritmo" else min(n["d"], 0.25)
            acoes.append((perf0 + n["b"] * spb, lambda p=p, c=canal, v=vel: saida.nota(p, v, c)))
            acoes.append((perf0 + (n["b"] + dur) * spb - 0.02, lambda p=p, c=canal: saida.soltar(p, c)))
    with E.lock:
        E.grade = {"t0": _agora() + atraso, "spb": spb, "contagem_b": 0}
        E.fase = "ouvindo"
    ag = Agenda(acoes)
    ag.start()
    fim = perf0 + (ex["duracao_b"] + 0.3) * spb
    while time.perf_counter() < fim and not E.parar:
        time.sleep(0.03)
    ag.parar()
    if saida:
        for c in (0, 9):
            saida.mo.send_message([0xB0 | c, 123, 0])     # todas as notas desligadas
        saida.fechar()
    with E.lock:
        E.grade = None
        E.fase = E.fase_antes or "pronto"


def _executar(click, contagem):
    ex, modo = E.ex, E.modo
    E.hub.marcar("exercicio_inicio", rotulo=ex.get("titulo"), origem="página", modo=modo,
                 plano=E.plano["def"].get("id") if E.plano else None)
    try:
        if modo == "notas":
            res, rodada = _rodada_notas(ex)
        elif modo == "teoria":
            res, rodada = _rodada_teoria(ex)
        else:
            res, rodada = _rodada_tempo(ex, modo, click, contagem)
        rodada["params"] = dict(E.params)
        with E.lock:
            if E.plano:
                _plano_registrar(rodada)
                res["plano"] = plano_publico()
                if E.plano_fim and not E.plano:
                    res["plano_fim"] = E.plano_fim
                    # a página diz ao aluno se o professor já está esperando (./piano professor aguardar)
                    res["plano_fim"]["professor_aguardando"] = E.prof["aguardando"] > 0
            else:
                E.sessao["rodadas"].append(rodada)
            E.resultado = res
            E.fase = "resultado"
    except Exception as e:
        traceback.print_exc()
        with E.lock:
            E.resultado = {"erro": f"{type(e).__name__}: {e}"}
            E.fase = "erro"
    _eventos_da_rodada(E.resultado or {}, modo, ex)


# ----------------------------------------------------------------- sessão
def resumo_sessao(s):
    rod = s["rodadas"]
    if not rod:
        return None
    ok = sum(r["aprovado"] for r in rod)
    tot = sum(r["notas_total"] for r in rod)
    certas = sum(r["notas_certas"] for r in rod)
    dm = [r["desvio_medio_ms"] for r in rod if r.get("desvio_medio_ms") is not None]
    tm = [r["tempo_medio_s"] for r in rod if r.get("tempo_medio_s") is not None]
    res = {"rodadas": len(rod), "aprovadas": ok, "pct_aprovadas": round(100 * ok / len(rod)),
           "pct_notas_certas": round(100 * certas / tot, 1) if tot else None,
           "desvio_medio_ms": round(st.mean(dm), 1) if dm else None,
           "tempo_medio_s": round(st.mean(tm), 2) if tm else None}
    res["aprovado"] = res["pct_aprovadas"] >= 80 and len(rod) >= 4
    return res


def fechar_sessao():
    s = E.sessao
    res = resumo_sessao(s)
    arquivo = None
    if res:
        par = s["rodadas"][-1].get("params", {})
        faixa = None
        if s["modo"] in ("leitura", "notas") and not par.get("fonte"):
            try:
                de, ate = _faixa(par)
                faixa = [nome_pt(de), nome_pt(ate)]
            except Exception:
                pass
        caminho = P.salvar_gravacao({"tipo": "leitura-sessao", "origem": "web", "modo": s["modo"],
                                     "aula": E.aula,
                                     "duracao_s": round(time.time() - s["t0"]) if s.get("t0") else None,
                                     "habilidade": par.get("habilidade"), "nivel": par.get("nivel"),
                                     "faixa": faixa or [], "bpm": par.get("bpm"), "inicio": s["inicio"],
                                     "titulo": s.get("titulo"),
                                     "resumo": res, "rodadas": s["rodadas"]},
                                    f"{s['modo']}-sessao-web")
        arquivo = caminho.relative_to(P.RAIZ).as_posix()
    E.sessao = {"modo": None, "rodadas": [], "inicio": None}
    return {"resumo": res, "arquivo": arquivo}


# ----------------------------------------------------------------- planos do professor
# ----------------------------------------------------------------- canal professor → página
def _prof_evento(tipo, dados):
    with E.prof_cond:
        E.prof["seq"] += 1
        ev = {"seq": E.prof["seq"], "tipo": tipo, "quando": time.strftime("%Y-%m-%dT%H:%M:%S"), **dados}
        E.prof["eventos"] = (E.prof["eventos"] + [ev])[-200:]
        E.prof_cond.notify_all()
    return ev


def _eventos_da_rodada(res, modo, ex):
    """Depois de cada rodada: avisa quem está em /api/professor/aguardar (rodada e, se for o caso, fim do plano)."""
    pf = res.get("plano_fim")
    pl = res.get("plano") or {}
    _prof_evento("fim_rodada", {"modo": modo, "titulo": ex.get("titulo") if ex else None,
                                "aprovado": res.get("aprovado"), "arquivo": res.get("arquivo"),
                                "erro": res.get("erro"), "observacoes": (res.get("observacoes") or [])[:5],
                                "plano": pf["id"] if pf else pl.get("id"),
                                "etapa": (pl.get("atual") if pl else None)})
    if pf is not None:
        _prof_evento("fim_sessao", {"plano": pf["id"], "titulo": pf["titulo"], "status": pf["status"],
                                    "aprovado": pf["veredito"]["aprovado"], "arquivo": pf["arquivo"],
                                    "motivos": pf["veredito"].get("motivos", []), "plano_fim": pf})


def _evento_fim_plano(fim):
    """Plano encerrado sem passar por uma rodada (abandonado, página encerrada, substituído pelo professor)."""
    if fim:
        _prof_evento("fim_sessao", {"plano": fim["id"], "titulo": fim["titulo"], "status": fim["status"],
                                    "aprovado": fim["veredito"]["aprovado"], "arquivo": fim["arquivo"],
                                    "motivos": fim["veredito"].get("motivos", []), "plano_fim": fim})


def carimbo_planos():
    """Muda quando um plano é criado, alterado ou apagado em planos/ (a página relê a lista sozinha)."""
    import hashlib
    h = hashlib.sha1()
    for f in sorted(PL.PLANOS.glob("*.json")):
        try:
            st_ = f.stat()
        except OSError:
            continue
        h.update(f"{f.name}:{st_.st_mtime_ns}:{st_.st_size};".encode())
    return h.hexdigest()[:16]


def _ocupado_para_professor():
    if E.fase in ("contagem", "tocando", "avaliando"):
        return "o aluno está no meio de uma rodada; espere ela terminar (./piano professor aguardar --ate fim_rodada)"
    if E.fase == "ouvindo":
        return "a página está tocando o exemplo (Ouvir); tente de novo em alguns segundos"
    t = E.hub.terminal_ativo()
    if t:
        return f"um comando de terminal está usando o piano ({t['comando']}); espere ele terminar"
    return None


def professor_abrir(par):
    """Valida e abre um plano (ou um exercício avulso no formato de uma etapa) já pronto para o aluno tocar."""
    if par.get("plano"):
        d = PL.carregar(str(par["plano"]))
    elif par.get("etapa") or par.get("exercicio"):
        etapa = dict(par.get("etapa") or {"exercicio": par["exercicio"]})
        if "exercicio" not in etapa and "modo" in etapa:      # mandou só o exercício: vira uma etapa
            etapa = {"exercicio": etapa}
        etapa.setdefault("titulo", par.get("titulo") or "Exercício do professor")
        for k in ("rodadas", "ate_aprovar", "min_aprovadas", "max_rodadas", "andamento", "criterios"):
            if k in par and k not in etapa:
                etapa[k] = par[k]
        d = PL.normalizar({"titulo": par.get("titulo") or etapa["titulo"], "comentario": par.get("comentario") or "",
                           "habilidade": par.get("habilidade"), "aula": par.get("aula"), "etapas": [etapa]},
                          "avulso-" + time.strftime("%Y%m%d-%H%M%S"))
    else:
        raise ValueError('diga o plano ({"plano": "<id>"}) ou o exercício ({"etapa": {...}})')
    erros = PL.validar(d, lambda q: novo_exercicio(q, random.Random(0)))
    if erros:
        raise ValueError("plano inválido: " + "; ".join(erros))
    ocupado = _ocupado_para_professor()
    if ocupado:
        return None, ocupado
    if E.plano:
        if not par.get("substituir"):
            pl = E.plano
            return None, (f"a página já tem o plano '{pl['def']['id']}' em andamento (etapa {pl['i'] + 1} de "
                          f"{len(pl['def']['etapas'])}); espere terminar (./piano professor aguardar) ou use "
                          "--substituir (o atual fica salvo como interrompido)")
        _evento_fim_plano(salvar_plano(completa=False))
    iniciar_plano(d)
    modo, ex, q = _exercicio_do_plano()
    with E.lock:
        E.ex, E.modo, E.params = ex, modo, dict(q)
        E.fase, E.resultado, E.prog, E.grade = "pronto", None, None, None
    E.plano["espera_aluno"] = True                     # o relógio do plano começa no 1º Espaço, não agora
    with E.prof_cond:
        E.prof["pedido"] += 1
        E.prof["base"] = E.prof["seq"]
        E.prof["ultimo_aberto"] = {"plano": d["id"], "titulo": d["titulo"], "quando": time.strftime("%Y-%m-%dT%H:%M:%S")}
    return {"ok": True, "plano": plano_publico(), "exercicio": ex["titulo"], "seq": E.prof["seq"]}, None


def professor_aguardar(ate="fim_sessao", timeout=900.0, desde=None):
    """Long-poll: devolve o 1º evento do tipo pedido depois de `desde` (padrão: o que o professor ainda não viu)."""
    if ate not in ("fim_sessao", "fim_rodada"):
        raise ValueError("ate: fim_sessao ou fim_rodada")
    timeout = max(0.0, min(float(timeout), 3600.0))
    fim = time.monotonic() + timeout
    with E.prof_cond:
        base = E.prof["seq"] if desde == "agora" else (int(desde) if desde not in (None, "") else E.prof["base"])
        E.prof["aguardando"] += 1
        try:
            while True:
                ev = next((e for e in E.prof["eventos"] if e["seq"] > base and e["tipo"] == ate), None)
                if ev:
                    E.prof["base"] = max(E.prof["base"], ev["seq"])
                    return {"evento": ate, **ev}
                resta = fim - time.monotonic()
                if resta <= 0:
                    break
                E.prof_cond.wait(min(resta, 1.0))
        finally:
            E.prof["aguardando"] -= 1
    return {"evento": "timeout", "status": professor_status()}


def professor_status():
    pl = plano_publico()
    out = {"fase": E.fase, "modo": E.modo, "exercicio": E.ex.get("titulo") if E.ex else None,
           "bpm": E.ex.get("bpm") if E.ex and E.modo not in ("notas", "teoria") else None,
           "piano": E.ent.nome if E.ent else None, "erro_piano": E.erro_piano,
           "terminal": (E.hub.terminal_ativo() or {}).get("comando"), "gravacao_aula": _aula_status(),
           "aula": E.aula, "seq": E.prof["seq"], "ultimo_aberto": E.prof["ultimo_aberto"],
           "sessao_livre": None, "plano": None}
    if pl:
        et = pl["etapas"][pl["atual"]] if pl["atual"] < len(pl["etapas"]) else None
        out["plano"] = {"id": pl["id"], "titulo": pl["titulo"], "etapa": pl["atual"] + 1, "etapas": len(pl["etapas"]),
                        "etapa_titulo": et["titulo"] if et else None,
                        "rodadas": len(et["rodadas"]) if et else None,
                        "aprovadas": et["aprovadas"] if et else None,
                        "min_aprovadas": et["min_aprovadas"] if et else None,
                        "andamento": et.get("andamento") if et else None,
                        "esperando_aluno_comecar": bool(E.plano and E.plano.get("espera_aluno")),
                        "decorrido_s": pl["decorrido_s"]}
    elif E.sessao["rodadas"]:
        out["sessao_livre"] = {"modo": E.sessao["modo"], **(resumo_sessao(E.sessao) or {})}
    return out


def plano_publico():
    pl = E.plano
    if not pl:
        return None
    d = pl["def"]
    ver = PL.veredito(d, pl["rodadas"], completa=True)
    agora = time.time()
    return {"id": d["id"], "titulo": d["titulo"], "comentario": d["comentario"], "aula": pl["aula"],
            "habilidade": d.get("habilidade"), "atual": pl["i"], "aceite": PL.descrever_aceite(d),
            "retorno": pl.get("retorno"), "esperando_aluno": bool(pl.get("espera_aluno")),
            "decorrido_s": 0 if pl.get("espera_aluno") else round(agora - pl["t0"]),
            "estimado_s": pl["estimativa"]["total_s"],
            "estimativa": pl["estimativa"],
            "etapas": [{"titulo": e["titulo"], "comentario": e["comentario"], "modo": e["exercicio"].get("modo", "leitura"),
                        "ate_aprovar": e["ate_aprovar"], **est,
                        "estimado_s": pl["estimativa"]["etapas_s"][k],
                        "duracao_s": pl["dur_etapa"][k] if pl["dur_etapa"][k] is not None else
                                     (round(agora - pl["t_etapa"][k]) if k == pl["i"] and pl["t_etapa"][k] else None),
                        "rodadas": [bool(r.get("aprovado")) for r in rs]}
                       for k, (e, est, rs) in enumerate(zip(d["etapas"], ver["etapas"], pl["rodadas"]))]}


def iniciar_plano(ident):
    d = ident if isinstance(ident, dict) else PL.carregar(ident)
    erros = PL.validar(d, lambda par: novo_exercicio(par, random.Random(0)))
    if erros:
        raise ValueError("Plano com problema: " + "; ".join(erros))
    if E.sessao["rodadas"]:
        fechar_sessao()
    E.plano = {"def": d, "i": 0, "rodadas": [[] for _ in d["etapas"]],
               "inicio": time.strftime("%Y-%m-%dT%H:%M:%S"), "aula": d.get("aula") or E.aula,
               "t0": time.time(), "t_etapa": [None] * len(d["etapas"]), "dur_etapa": [None] * len(d["etapas"]),
               "estimativa": PL.estimar(d),
               "retorno": next((x["comentario_professor"] for x in reversed(PL.execucoes().get(d["id"], []))
                                if x.get("comentario_professor")), None)}
    E.plano["t_etapa"][0] = time.time()
    E.plano_fim = None


def _plano_registrar(rodada):
    pl = E.plano
    d = pl["def"]
    pl["rodadas"][pl["i"]].append(rodada)
    est = PL.estado_etapa(d["etapas"][pl["i"]], pl["rodadas"][pl["i"]])
    if est["concluida"]:
        agora = time.time()
        pl["dur_etapa"][pl["i"]] = round(agora - pl["t_etapa"][pl["i"]])
        pl["i"] += 1
        if pl["i"] < len(d["etapas"]):
            pl["t_etapa"][pl["i"]] = agora
        if pl["i"] >= len(d["etapas"]):
            E.plano_fim = salvar_plano(completa=True)


def salvar_plano(completa):
    pl = E.plano
    d = pl["def"]
    ver = PL.veredito(d, pl["rodadas"], completa=completa)
    todas = [r for rs in pl["rodadas"] for r in rs]
    resumo = resumo_sessao({"rodadas": todas}) if todas else {"rodadas": 0, "aprovadas": 0, "pct_aprovadas": 0,
                                                             "pct_notas_certas": None, "desvio_medio_ms": None,
                                                             "tempo_medio_s": None}
    resumo["aprovado"] = ver["aprovado"]
    agora = time.time()
    if pl["i"] < len(d["etapas"]) and pl["t_etapa"][pl["i"]] and pl["dur_etapa"][pl["i"]] is None:
        pl["dur_etapa"][pl["i"]] = round(agora - pl["t_etapa"][pl["i"]])
    duracao = round(agora - pl["t0"])
    estimado = pl["estimativa"]["total_s"]
    arquivo = None
    if todas:
        caminho = P.salvar_gravacao({"tipo": "plano-sessao", "origem": "web", "plano": d["id"], "titulo": d["titulo"],
                                     "aula": pl["aula"], "habilidade": d.get("habilidade"),
                                     "comentario": d["comentario"], "aceite": PL.descrever_aceite(d),
                                     "status": "concluida" if completa else "interrompida", "inicio": pl["inicio"],
                                     "duracao_s": duracao, "estimado_s": estimado,
                                     "degrau": d.get("degrau"),
                                     "etapas": [{"titulo": e["titulo"], "exercicio": e["exercicio"], "veredito": est,
                                                 "degrau": e.get("degrau") or d.get("degrau"),
                                                 "rodadas": rs, "duracao_s": pl["dur_etapa"][k],
                                                 "estimado_s": pl["estimativa"]["etapas_s"][k],
                                                 "estimado_modelo_s": pl["estimativa"]["etapas_modelo_s"][k]}
                                                for k, (e, est, rs) in enumerate(zip(d["etapas"], ver["etapas"],
                                                                                     pl["rodadas"]))],
                                     "veredito": ver, "resumo": resumo},
                                    f"plano-sessao-{d['id']}")
        arquivo = caminho.relative_to(P.RAIZ).as_posix()
    fim = {"id": d["id"], "titulo": d["titulo"], "aula": pl["aula"], "veredito": ver, "resumo": resumo,
           "arquivo": arquivo, "status": "concluida" if completa else "interrompida",
           "duracao_s": duracao, "estimado_s": estimado,
           "etapas": [{"titulo": e["titulo"], **est, "duracao_s": pl["dur_etapa"][k],
                       "estimado_s": pl["estimativa"]["etapas_s"][k]}
                      for k, (e, est) in enumerate(zip(d["etapas"], ver["etapas"]))]}
    E.plano = None
    return fim


def _exercicio_do_plano():
    """Partitura da etapa atual do plano ativo (com o ♩ da regra de andamento e os critérios da etapa)."""
    et = E.plano["def"]["etapas"][E.plano["i"]]
    par = dict(et["exercicio"])
    if et.get("andamento"):                              # regra de andamento: ♩ da próxima rodada
        par["bpm"] = PL.andamento_estado(et["andamento"], E.plano["rodadas"][E.plano["i"]])["bpm"]
    if E.plano["def"].get("habilidade"):
        par.setdefault("habilidade", E.plano["def"]["habilidade"])
    modo, ex = novo_exercicio(par)
    ex["criterios"].update(et.get("criterios") or {})
    ex["_plano_etapa"] = [E.plano["def"]["id"], E.plano["i"]]     # a rodada só conta para a etapa desta partitura
    return modo, ex, par


def marcar_aula(rel, aula):
    if aula and not PL._data_ok(aula):
        raise ValueError("aula precisa ser AAAA-MM-DD")
    caminho = (P.RAIZ / rel).resolve()
    if P.GRAV.resolve() not in caminho.parents or caminho.suffix != ".json":
        raise ValueError("arquivo fora de gravacoes/")
    d = json.loads(caminho.read_text(encoding="utf-8"))
    d["aula"] = aula or None
    caminho.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return {"ok": True, "aula": d["aula"]}


def listar_sessoes(limite=60):
    out = []
    for f in sorted(P.GRAV.glob("*/*.json"), reverse=True):
        if "sessao" not in f.name:
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("tipo") not in ("leitura-sessao", "ritmo-sessao", "plano-sessao"):
            continue
        r = d.get("resumo") or {}
        if d["tipo"] == "plano-sessao":
            out.append({"arquivo": f.relative_to(P.RAIZ).as_posix(), "quando": d.get("quando"), "tipo": d["tipo"],
                        "modo": "plano", "titulo": d.get("titulo"), "plano": d.get("plano"), "origem": "web",
                        "aula": d.get("aula"), "habilidade": d.get("habilidade"), "status": d.get("status"),
                        "comentario": d.get("comentario"), "comentario_professor": d.get("comentario_professor"),
                        "duracao_s": d.get("duracao_s"), "estimado_s": d.get("estimado_s"),
                        "veredito": d.get("veredito"), "resumo": r,
                        "etapas": [{"titulo": e["titulo"], "veredito": e["veredito"],
                                    "rodadas": [{k: x.get(k) for k in ("arquivo", "aprovado", "notas_certas",
                                                                       "notas_total", "pct_bom", "desvio_medio_ms",
                                                                       "tempo_medio_s")} for x in e["rodadas"]]}
                                   for e in d.get("etapas", [])]})
            if len(out) >= limite:
                break
            continue
        out.append({"arquivo": f.relative_to(P.RAIZ).as_posix(), "quando": d.get("quando"),
                    "tipo": d.get("tipo"), "modo": d.get("modo") or ("ritmo" if d["tipo"] == "ritmo-sessao" else "leitura"),
                    "origem": d.get("origem", "terminal"), "nivel": d.get("nivel"), "faixa": d.get("faixa"),
                    "aula": d.get("aula"), "comentario_professor": d.get("comentario_professor"),
                    "duracao_s": d.get("duracao_s"), "titulo": d.get("titulo"),
                    "bpm": d.get("bpm"), "habilidade": d.get("habilidade"), "resumo": r,
                    "rodadas": [{k: x.get(k) for k in ("arquivo", "aprovado", "notas_certas", "notas_total",
                                                       "pct_bom", "desvio_medio_ms", "tempo_medio_s", "acerto_pct",
                                                       "partitura")}
                                for x in d.get("rodadas", [])]})
        if len(out) >= limite:
            break
    return out


def _ler_gravacao(rel):
    caminho = (P.RAIZ / rel).resolve()
    if P.GRAV.resolve() not in caminho.parents or caminho.suffix != ".json":
        raise ValueError("arquivo fora de gravacoes/")
    return json.loads(caminho.read_text(encoding="utf-8"))


def comparar_gravacoes(a, b):
    import comparar as CP
    return CP.comparar(_ler_gravacao(a), _ler_gravacao(b), Path(a).stem, Path(b).stem)


def abrir_gravacao(rel):
    caminho = (P.RAIZ / rel).resolve()
    if P.GRAV.resolve() not in caminho.parents or caminho.suffix != ".json":
        raise ValueError("arquivo fora de gravacoes/")
    d = json.loads(caminho.read_text(encoding="utf-8"))
    ex = d.get("exercicio")
    if not ex:
        raise ValueError("essa gravação não tem exercício")
    tipo = d.get("tipo")
    modo = {"leitura-notas": "notas", "ritmo": "ritmo"}.get(tipo, "leitura")
    if tipo == "ritmo" and ex.get("tipo") != "ritmo":
        modo = "leitura"
    if d.get("modo") in MODOS_TOCAR or (d.get("modo") is None and tipo in ("escala", "tecnica", "acordes", "peca")):
        modo = d.get("modo") or ("peca" if tipo == "peca" else "tecnica")   # inclui gravações do terminal
    if tipo == "teoria":
        av = d["avaliacao"]
        return {"ex": ex_publico(ex, "teoria"), "quando": d.get("quando"),
                "resultado": {"aprovado": av["aprovado"], "acerto_pct": av["acerto_pct"],
                              "tempo_medio_s": av["tempo_medio_s"], "observacoes": av.get("observacoes", []),
                              "marcas": d.get("respostas", []), "arquivo": rel, "criterios": av.get("criterios")}}
    pub = ex_publico(ex, modo)
    if modo == "notas":
        av = d["avaliacao"]
        res = {"aprovado": av["aprovado"], "acerto_pct": av["acerto_pct"], "tempo_medio_s": av["tempo_medio_s"],
               "observacoes": av.get("observacoes", []), "marcas": d.get("respostas", []), "arquivo": rel}
    else:
        res = resultado_de(d["avaliacao"], ex, rel)
        res["tocadas"] = _tocadas(d.get("eventos", []), d.get("grade"))
    return {"ex": pub, "resultado": res, "quando": d.get("quando")}


# ----------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "piano-tutor"

    def log_message(self, *a):
        pass

    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _json(self, obj, code=200):
        dados = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass                     # o cliente (ex.: comando de terminal que terminou) já foi embora

    def _arquivo(self, caminho: Path):
        tipos = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
        dados = caminho.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipos.get(caminho.suffix, "application/octet-stream") + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if not self._host_ok():
            return self._json({"erro": "host"}, 403)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self._arquivo(WEB / "index.html")
            if u.path.startswith("/web/"):
                c = (WEB / u.path[5:]).resolve()
                if WEB.resolve() not in c.parents or not c.is_file():
                    return self._json({"erro": "não achei"}, 404)
                return self._arquivo(c)
            if u.path == "/api/info":
                E.conectar()
                return self._json({
                    "piano": E.ent.nome if E.ent else None, "erro_piano": E.erro_piano, "simulado": E.simular,
                    "click_padrao": E.cfg.get("click_padrao", "som"),
                    "contagem_padrao": E.cfg.get("contagem_padrao", 1),
                    "faixas": {k: [v[0], nome_pt(ler_nota(v[1]).midi), nome_pt(ler_nota(v[2]).midi)]
                               for k, v in P.FAIXAS.items()},
                    "niveis": {k: v[0] for k, v in NIVEIS_RITMO.items()},
                    "sessao": {"modo": E.sessao["modo"], "rodadas": E.sessao["rodadas"],
                               "resumo": resumo_sessao(E.sessao)},
                    "ex": ex_publico(E.ex, E.modo) if E.ex else None, "fase": E.fase,
                    "plano": plano_publico(), "aulas": PL.aulas(), "aula": E.aula,
                    "gravacao_aula": _aula_status(), "planos_carimbo": carimbo_planos(),
                    "professor_pedido": E.prof["pedido"],
                    "resultado": E.resultado if E.fase == "resultado" else None})
            if u.path == "/api/status":
                with E.lock:
                    out = {"fase": E.fase}
                    t = E.hub.terminal_ativo()
                    if t:
                        out["terminal"] = t["comando"]
                    if E.fase == "ouvindo" and E.grade:
                        out["beat"] = round((_agora() - E.grade["t0"]) / E.grade["spb"], 3)
                    if E.fase in ("tocando", "avaliando") and E.ent is not None:
                        if E.grade:
                            g = E.grade
                            out["beat"] = round((E.ent.agora() - g["t0"]) / g["spb"], 3)
                            out["contagem_b"] = g.get("contagem_b")
                            out["tocadas"] = _tocadas(E.ent.copiar_eventos(), g)
                        if E.prog:
                            out["prog"] = E.prog
                    if E.fase in ("resultado", "erro"):
                        out["resultado"] = E.resultado
                        out["sessao"] = {"modo": E.sessao["modo"], "rodadas": E.sessao["rodadas"],
                                         "resumo": resumo_sessao(E.sessao)}
                return self._json(out)
            if u.path == "/api/sessoes":
                return self._json({"sessoes": listar_sessoes()})
            if u.path == "/api/pecas":
                return self._json({"pecas": listar_pecas()})
            if u.path == "/api/planos":
                return self._json({"planos": PL.listar(), "ativo": plano_publico(), "carimbo": carimbo_planos()})
            if u.path == "/api/professor/status":
                return self._json(professor_status())
            if u.path == "/api/professor/aguardar":
                return self._json(professor_aguardar(q.get("ate", "fim_sessao"), float(q.get("timeout", 900)),
                                                     q.get("desde")))
            if u.path == "/api/comparar":
                return self._json(comparar_gravacoes(q.get("a", ""), q.get("b", "")))
            if u.path == "/api/gravacao":
                return self._json(abrir_gravacao(q.get("arquivo", "")))
            if u.path == "/api/ping":
                return self._json({"ok": True, "pid": os.getpid(), "simulado": E.simular, "perf": time.perf_counter()})
            if u.path == "/api/aula":                   # a página consulta a cada 2 s: leva os sinais do professor
                return self._json(dict(_aula_status(), planos_carimbo=carimbo_planos(),
                                       professor_pedido=E.prof["pedido"]))
            if u.path == "/api/aula/recente":
                if E.hub.aula is None:
                    return self._json({"erro": "nenhuma aula gravando"}, 409)
                s = float(q["s"]) if q.get("s") else None
                return self._json(E.hub.aula.recente(s=s, desde=q.get("desde"), ate=q.get("ate")))
            if u.path == "/api/terminal/eventos":
                ident = q.get("cliente", "")
                if not E.hub.visto(ident):
                    return self._json({"erro": "este comando não está mais ligado à página"}, 409)
                seq, evs = E.hub.desde(int(q.get("desde") or 0), float(q.get("espera") or 0.5))
                E.hub.visto(ident)
                return self._json({"seq": seq, "eventos": evs})
            return self._json({"erro": "não achei"}, 404)
        except ValueError as e:                        # parâmetro errado: erro claro, sem traceback
            return self._json({"erro": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            return self._json({"erro": f"{type(e).__name__}: {e}"}, 500)

    def do_POST(self):
        if not self._host_ok() or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._json({"erro": "requisição recusada"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            par = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json({"erro": "json inválido"}, 400)
        u = urlparse(self.path)
        try:
            if u.path == "/api/novo":
                if E.fase in ("tocando", "avaliando"):
                    return self._json({"erro": "espere a rodada terminar (ou pare)"}, 409)
                fechou = None
                if E.plano:
                    modo, ex, par = _exercicio_do_plano()
                else:
                    modo, ex = novo_exercicio(par)
                    chave = _chave_sessao(modo, ex)
                    if E.sessao["modo"] not in (None, modo) or (E.sessao["rodadas"] and E.sessao.get("chave") != chave):
                        fechou = fechar_sessao()       # outro modo, ou outro exercício de técnica/peça
                    E.sessao["modo"] = modo
                    E.sessao["chave"] = chave
                    if modo in MODOS_TOCAR or modo == "teoria":
                        E.sessao["titulo"] = ex["titulo"]
                    E.sessao["inicio"] = E.sessao["inicio"] or time.strftime("%Y-%m-%dT%H:%M:%S")
                    E.sessao["t0"] = E.sessao.get("t0") or time.time()
                with E.lock:
                    E.ex, E.modo, E.params = ex, modo, dict(par)
                    E.fase, E.resultado, E.prog, E.grade = "pronto", None, None, None
                return self._json({"ex": ex_publico(ex, modo), "avisos": ex.get("avisos", []),
                                   "sessao_fechada": fechou, "plano": plano_publico(),
                                   "params": par if E.plano else None})
            if u.path == "/api/tocar":
                if not E.conectar():
                    return self._json({"erro": E.erro_piano}, 503)
                t = E.hub.terminal_ativo()
                if t:
                    return self._json({"erro": f"um exercício no terminal está usando o piano ({t['comando']}); "
                                               "termine-o primeiro"}, 409)
                if E.ex is None:
                    return self._json({"erro": "gere uma partitura primeiro"}, 409)
                if E.fase in ("tocando", "avaliando"):
                    return self._json({"erro": "já está tocando"}, 409)
                if E.plano and E.ex.get("_plano_etapa") != [E.plano["def"]["id"], E.plano["i"]]:
                    return self._json({"erro": "a partitura na tela não é a da etapa atual do plano — gere a "
                                               "partitura da etapa (N) antes de tocar"}, 409)
                click = par.get("click") or E.cfg.get("click_padrao", "som")
                if click == "nenhum":
                    click = "visual"
                contagem = int(par.get("contagem") or E.cfg.get("contagem_padrao", 1))
                if E.plano and E.plano.pop("espera_aluno", False):     # aberto pelo professor: conta daqui
                    agora = time.time()
                    E.plano["t0"] = agora
                    E.plano["t_etapa"][E.plano["i"]] = agora
                with E.lock:
                    E.parar, E.resultado, E.prog, E.grade = False, None, None, None
                    E.fase = "tocando" if E.modo in ("notas", "teoria") else "contagem"
                threading.Thread(target=_executar, args=(click, contagem), daemon=True).start()
                return self._json({"ok": True})
            if u.path == "/api/professor/abrir":
                out, ocupado = professor_abrir(par)
                if ocupado:
                    return self._json({"erro": ocupado}, 409)
                return self._json(out)
            if u.path == "/api/plano/iniciar":
                if E.fase in ("tocando", "avaliando"):
                    return self._json({"erro": "espere a rodada terminar"}, 409)
                if E.plano:
                    return self._json({"erro": "já há um plano em andamento (termine ou abandone)"}, 409)
                iniciar_plano(par.get("id", ""))
                E.ex, E.fase, E.resultado = None, "ocioso", None
                return self._json({"plano": plano_publico()})
            if u.path == "/api/plano/abandonar":
                if E.fase in ("tocando", "avaliando"):
                    return self._json({"erro": "espere a rodada terminar"}, 409)
                if not E.plano:
                    return self._json({"erro": "nenhum plano em andamento"}, 409)
                fim = salvar_plano(completa=False)
                E.ex, E.fase, E.resultado = None, "ocioso", None
                _evento_fim_plano(fim)
                return self._json({"plano_fim": fim})
            if u.path == "/api/aula":
                aula = par.get("aula") or None
                if aula and not PL._data_ok(aula):
                    return self._json({"erro": "aula precisa ser AAAA-MM-DD"}, 400)
                E.aula = aula
                if E.plano and not E.plano["def"].get("aula"):
                    E.plano["aula"] = aula
                return self._json({"ok": True, "aula": aula})
            if u.path == "/api/sessao/aula":
                return self._json(marcar_aula(par.get("arquivo", ""), par.get("aula")))
            if u.path == "/api/ouvir":
                if E.ex is None:
                    return self._json({"erro": "gere uma partitura primeiro"}, 409)
                if E.fase in ("contagem", "tocando", "avaliando", "ouvindo"):
                    return self._json({"erro": "espere terminar"}, 409)
                if E.modo == "teoria":
                    return self._json({"erro": "na teoria não tem Ouvir (seria ouvir a resposta)"}, 409)
                with E.lock:
                    E.parar = False
                    E.fase_antes = E.fase
                    E.fase = "ouvindo"
                threading.Thread(target=_ouvir, args=(par.get("click") or E.cfg.get("click_padrao", "som"),),
                                 daemon=True).start()
                return self._json({"ok": True})
            if u.path == "/api/ouvir_gravacao":
                if E.fase in ("contagem", "tocando", "avaliando", "ouvindo"):
                    return self._json({"erro": "espere a rodada (ou o Ouvir) terminar"}, 409)
                t = E.hub.terminal_ativo()
                if t:
                    return self._json({"erro": f"um comando de terminal está usando o piano ({t['comando']})"}, 409)
                evs, info = ouvir_gravacao_inicio(par.get("arquivo", ""), par.get("click") or E.cfg.get("click_padrao", "som"))
                with E.lock:
                    E.parar = False
                    E.fase_antes = E.fase
                    E.fase = "ouvindo"
                threading.Thread(target=_ouvir_gravacao, args=(evs, par.get("click") or E.cfg.get("click_padrao", "som"),
                                                               par.get("arquivo", "")), daemon=True).start()
                return self._json({"ok": True, **info})
            if u.path == "/api/simular/saida":
                if not E.simular:
                    return self._json({"erro": "só com --simular"}, 403)
                return self._json({"mensagens": [[round(t, 5), m] for t, m in E.sim_saida]})
            if u.path == "/api/parar":
                E.parar = True
                return self._json({"ok": True})
            if u.path == "/api/aula/iniciar":
                if not E.conectar():
                    return self._json({"erro": f"sem piano, não há o que gravar: {E.erro_piano}"}, 503)
                ja = E.hub.aula is not None
                E.hub.iniciar_aula(E.ent.nome, origem=par.get("origem") or "professor")
                print(f"● Gravando a aula: {E.hub.aula.arquivo}", flush=True)
                return self._json({"ok": True, "ja_estava": ja, "aula": E.hub.aula.status()})
            if u.path == "/api/aula/encerrar":
                if E.hub.aula is None:
                    return self._json({"erro": "nenhuma aula gravando"}, 409)
                r = E.hub.encerrar_aula("encerrada")
                print(f"■ Aula encerrada: {r['arquivo']}", flush=True)
                return self._json(dict(r, ok=True))
            if u.path == "/api/aula/marca":
                info = {k: v for k, v in par.items() if k in ("rotulo", "origem", "arquivo", "aprovado", "comando")}
                tipo = par.get("tipo")
                if tipo not in ("exercicio_inicio", "exercicio_fim", "registro", "nota_professor"):
                    return self._json({"erro": "tipo de marca desconhecido"}, 400)
                return self._json({"ok": True, "marca": E.hub.marcar(tipo, **info)})
            if u.path == "/api/terminal/abrir":
                if not E.conectar():
                    return self._json({"erro": E.erro_piano}, 503)
                if E.fase in ("contagem", "tocando", "avaliando"):
                    return self._json({"erro": "a página está no meio de uma rodada; espere terminar (ou clique Parar)"},
                                      409)
                t = E.hub.terminal_ativo()
                if t:
                    return self._json({"erro": f"outro comando de terminal já está usando o piano ({t['comando']})"},
                                      409)
                t = E.hub.abrir_terminal(str(par.get("comando") or "?")[:200])
                return self._json({"cliente": t["id"], "seq": E.hub.seq, "perf": time.perf_counter(),
                                   "piano": E.ent.nome, "aula": E.hub.aula.arquivo if E.hub.aula else None})
            if u.path == "/api/terminal/fechar":
                E.hub.fechar_terminal(par.get("cliente", ""))
                return self._json({"ok": True})
            if u.path == "/api/simular/tocar":
                if not E.simular:
                    return self._json({"erro": "só com --simular"}, 403)
                E.conectar()
                base = E.ent.agora() + 0.05
                E.ent.agendar([{"canal": 0, "vel": 64 if e.get("tipo") != "off" else 0,
                                **{k: v for k, v in e.items() if k != "dt"}, "t": base + float(e["dt"])}
                               for e in par.get("eventos", [])])
                return self._json({"ok": True})
            if u.path == "/api/simular/proxima":
                if not E.simular:
                    return self._json({"erro": "só com --simular"}, 403)
                E.sim_proxima = {k: par[k] for k in ("erradas", "jitter_ms", "bpm_real", "semente", "assinc_me_ms",
                                                     "teoria", "pausa_s")
                                 if k in par}
                return self._json({"ok": True})
            if u.path == "/api/sessao/fim":
                if E.fase in ("tocando", "avaliando"):
                    return self._json({"erro": "espere a rodada terminar"}, 409)
                return self._json(fechar_sessao())
            if u.path == "/api/sair":
                out = fechar_sessao() if E.fase not in ("tocando", "avaliando") else {}
                if E.plano and E.fase not in ("tocando", "avaliando"):
                    out["plano_fim"] = salvar_plano(completa=False)
                    _evento_fim_plano(out["plano_fim"])
                if E.hub.aula is not None:
                    out["aula_fim"] = E.hub.encerrar_aula("interrompida", "a página foi encerrada com a aula gravando")
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return self._json(dict(out, ok=True))
            return self._json({"erro": "não achei"}, 404)
        except ValueError as e:
            return self._json({"erro": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            return self._json({"erro": f"{type(e).__name__}: {e}"}, 500)


def _aula_status():
    a = E.hub.aula
    t = E.hub.terminal_ativo()
    u = A.ultima_aula() if a is None else None
    return {"ativa": a is not None, "aula": a.status() if a else None, "terminal": t["comando"] if t else None,
            "ultima": u.relative_to(P.RAIZ).as_posix() if u else None}


def _salvou(rel, dados):
    if E is not None:
        E.hub.ao_salvar(rel, dados)


def criar_servidor(cfg, porta=8765, simular=False):
    """Cria o estado e o servidor (sem servir). Devolve (srv, url)."""
    global E
    outro = A.servidor_url()
    E = Estado(cfg, simular)
    if not outro:
        for r in A.recuperar_interrompidas():
            print(f"Aula que tinha ficado aberta foi fechada como INTERROMPIDA: {r}")
    E.conectar()
    if _salvou not in P.AO_SALVAR:
        P.AO_SALVAR.append(_salvou)
    srv = None
    for p in range(porta, porta + 10):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit("Não achei porta livre (8765–8774).")
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    if outro:
        print(f"⚠ Já existe uma página aberta em {outro}/ — ela é quem segura o piano e grava a aula. "
              "Esta segunda não será usada pelos comandos de terminal.")
    else:
        A.estado_servidor().write_text(json.dumps({"porta": srv.server_address[1], "pid": os.getpid(),
                                                   "simulado": simular}) + "\n", encoding="utf-8")
    return srv, url


def encerrar_servidor(srv):
    if E.hub.aula is not None:
        r = E.hub.encerrar_aula("interrompida", "a página foi encerrada com a aula gravando")
        print(f"Aula fechada como INTERROMPIDA: {r['arquivo']} (a próxima é uma aula nova)")
    if E.sessao["rodadas"]:
        r = fechar_sessao()
        print(f"Sessão salva: {r['arquivo']}")
    if E.plano:
        r = salvar_plano(completa=False)
        print(f"Plano interrompido salvo: {r['arquivo']}")
    if E.ent:
        E.ent.fechar()
    srv.server_close()
    try:
        info = json.loads(A.estado_servidor().read_text(encoding="utf-8"))
        if info.get("pid") == os.getpid():
            A.estado_servidor().unlink()
    except (OSError, ValueError):
        pass
    try:
        P.AO_SALVAR.remove(_salvou)
    except ValueError:
        pass


def servir(cfg, porta=8765, abrir=True, simular=False, aula=False):
    srv, url = criar_servidor(cfg, porta, simular)
    print(f"Página de exercícios em {url}  (só nesta máquina)")
    print(f"Piano: {E.ent.nome if E.ent else '— ' + str(E.erro_piano)}")
    if aula:
        if E.ent:
            E.hub.iniciar_aula(E.ent.nome, origem="./piano web --aula")
            print(f"● Gravando a aula: {E.hub.aula.arquivo}")
        else:
            print("✗ Sem piano: a gravação da aula não começou.")
    print("Para encerrar: botão 'Encerrar' na página, ou Ctrl+C aqui. As sessões ficam em gravacoes/.")
    if abrir:
        import webbrowser
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        encerrar_servidor(srv)
        print("Encerrado.")
