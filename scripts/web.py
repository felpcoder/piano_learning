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
import re
import socket
import statistics as st
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import aula as A
import conversa as C
import piano as P
import planos as PL
from arquivos import IndiceJson, gravar_json
from avaliador import avaliar, mesclar_criterios
from midi_io import BaseEntrada
from exercicios import (NIVEIS_RITMO, NOME_ARMADURA, construir_leitura, construir_ritmo, gerar_leitura, gerar_ritmo,
                        JUNTAS, juntar_notas, sortear_nomes)
from notacao import clave_para
from teoria import eh_tecla_preta, ler_nota, nome_pt, soletrar

WEB = P.RAIZ / "web"
CRIT = {
    "leitura": {"erros_max": 0, "faltas_max": 0, "extras_max": 0, "pct_bom_min": 85, "duracao_min_pct": 85},
    "ritmo": {"pct_bom_min": 85, "faltas_max": 0, "extras_max": 0, "duracao_min_pct": 85},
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
        self.aviso_inicial = None        # `web --aula --plano`: aviso no 1º desenho da página (aviso_inicial())
        self.ex = None
        self.modo = None
        self.params = {}
        self.fase = "ocioso"         # ocioso · pronto · preparo · contagem · tocando · avaliando · resultado · erro
        self.preparo_ate = 0.0       # time.monotonic() em que acaba o cronômetro do Lá0 (fase "preparo")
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
        import midi_io
        self.tecla_comando = midi_io.configurar_tecla_comando(cfg)   # tecla do piano que vale Espaço (None = desligada)
        midi_io.COMANDO_E_ENTER = False                                # aqui ela é o Espaço da página, não Enter
        self.teclas_resposta = midi_io.configurar_teclas_resposta(cfg)  # Si♭0/Si0/Dó1 = respostas ao professor
        midi_io.respostas_ativas = lambda: not _ex_usa_teclas_resposta()
        # conversa professor ↔ aluno (conversa.py): log em gravacoes/, marca na aula, evento para o `aguardar`
        self.conversa = C.Conversa(lambda: P.GRAV, marcar=self.hub.marcar,
                                   avisar=lambda m: _prof_evento("mensagem_aluno", {"mensagem": m}))
        self.hub.ao_responder = lambda nome: self.conversa.aluno(resposta=nome, via="tecla")
        self.porta_desde = None      # time.time() de quando a porta do piano abriu (para "sem sinal desde")
        self.ex_perf0 = None         # perf_counter de quando a partitura atual apareceu na tela (conduta)
        self.ex_seq0 = 0             # hub.seq nesse instante: notas depois disso e antes do Espaço = "tocou antes"
        self.conduta_rodada = None   # conduta verificada no Espaço da rodada em andamento
        self.rodada_perf0 = None     # perf_counter do Espaço da rodada em andamento
        self.rodada_seq0 = 0         # hub.seq nesse instante (a rodada já recebeu nota?)
        self.descartar = False       # rodada avulsa vazia que o professor substituiu: para sem gravar nada
        self.ouvidos = set()         # trechos de música (fonte) ouvidos com Ouvir nesta página

    def conectar(self):
        if self.ent is not None:
            return True
        if self.simular:
            self.ent = EntradaSimulada()
            self.ent.ouvintes.append(self.hub.receber)
            self.porta_desde = time.time()
            return True
        from midi_io import Entrada, SemPiano
        try:
            self.ent = Entrada(self.cfg.get("porta_entrada"))
            self.ent.ouvintes.append(self.hub.receber)
            self.erro_piano = None
            self.porta_desde = time.time()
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


# ----------------------------------------------------------------- explicação do exercício (antes da partitura)
# O professor pode trocar o texto numa etapa de plano ou no exercício: "explicacao" (o que é), "instrucoes"
# (lista ou texto, os passos) e "primeira_vista": true (prova: sem ensaio e sem Ouvir antes).
_ENSAIO = ("Experimente antes de valer: toque devagar, sem metrônomo, até achar as notas e os dedos. "
           "O que você toca antes de apertar Espaço não conta como rodada.")
_PROVA = ("É prova de primeira vista: não ensaie no piano e não use Ouvir. Só leia e conte por dentro, "
          "depois Espaço.")
# conduta do exercício (conduta-exercicios.md): selo + passos do guia; Ouvir bloqueado nas que medem
CONDUTA_SELO = {"primeira_vista": "👁 Primeira vista: só olhe; sem Ouvir",
                "a_frio": "🧊 A frio: 1 tentativa, não toque antes",
                "aquecimento": "🔥 Aquecimento: livre, não conta para avanço"}
CONDUTA_SEM_OUVIR = ("primeira_vista", "a_frio")
FASES_RODADA = ("preparo", "contagem", "tocando", "avaliando")         # tem uma rodada em andamento
PREPARO_S = 3.0      # Lá0: tempo de voltar da tecla mais grave e repousar a mão no lugar (pedido do aluno, 2026-12-22)
CONDUTA_PASSOS = {
    "primeira_vista": ["Só olhe a partitura alguns segundos: clave, compasso, armadura, nota mais grave e mais "
                       "aguda, ritmos diferentes. Não toque nada.",
                       "Sem Ouvir: é material que você nunca viu.",
                       "Espaço: uma tentativa por partitura. Errou, não pare: entre de novo no próximo tempo."],
    "a_frio": ["Olhe a partitura à vontade e encoste as mãos na posição inicial, sem apertar. Não toque nada, "
               "nem \"só para achar a posição\".",
               "Sem Ouvir e sem aquecer antes: mede o que ficou de um dia para o outro.",
               "Espaço: UMA tentativa, sem repetir. Errou, não pare: entre de novo no próximo tempo."],
    "aquecimento": ["Devagar e livre: toque, ensaie, ouça quantas vezes quiser.",
                    "Não conta para avanço: é para soltar as mãos."],
}
texto_conduta = P.texto_conduta                 # "a frio ✓" / "a frio ✗: tocou 12 nota(s) antes"


def explicacao(ex, modo):
    bpm = ex.get("bpm")
    conduta = ex.get("conduta") or ("primeira_vista" if ex.get("primeira_vista") else "ensino")
    prova = conduta == "primeira_vista"
    if modo == "notas":
        o_que = ("Só notas: leitura de notas, sem tempo. A nota azul é a da vez: toque a tecla certa e ela avança. "
                 "Errou, ela fica até você acertar (conta como erro). Vale acertar de primeira e o tempo para "
                 "responder. Acertou: o nome aparece embaixo da nota.")
        passos = ["Antes de valer, olhe a pauta e diga o nome de cada nota em voz alta, sem tocar.",
                  "Ache no teclado a nota mais grave e a mais aguda, para saber a região.",
                  "Aperte Espaço quando estiver pronto: a partir daí cada nota conta.",
                  "Acertar vale mais que correr: no começo, pense antes de tocar."]
    elif modo == "teoria":
        o_que = ("Teoria no piano: leia a pergunta e responda tocando. Errou, a página diz o que era e por quê, "
                 "e a pergunta fica até acertar.")
        passos = ["Pense na resposta antes de tocar: conte os semitons nas teclas (pretas também contam).",
                  "Tríade = as 3 notas juntas, em qualquer oitava.",
                  "Não tem Ouvir aqui: seria ouvir a resposta."]
    elif modo == "ritmo":
        o_que = (f"Só ritmo: toque qualquer tecla no tempo de cada figura (♩ = {bpm:g}). "
                 "Vale o tempo de cada nota e quanto você segura.") if bpm else "Só ritmo: vale só o tempo."
        passos = ["Antes de valer, leia o ritmo e conte em voz alta (\"1 e 2 e\").",
                  "Bata o ritmo na perna uma vez, contando.",
                  "🔊 Ouvir (O) se quiser conferir como soa (não conta rodada).",
                  "Espaço: ouça a contagem e toque com o clique, contando, sem parar para corrigir."]
    elif modo in MODOS_TOCAR:
        o_que = (f"{'Técnica' if modo == 'tecnica' else 'Peça'}: {ex.get('titulo')}. Vale nota certa, tempo "
                 f"(♩ = {bpm:g}), mãos, articulação e volume — o mesmo exercício do terminal.") if bpm else \
            f"{ex.get('titulo')}: o mesmo exercício do terminal."
        passos = ["Leia a partitura com os dedos marcados (MD em cima, ME embaixo).",
                  _ENSAIO,
                  "🔊 Ouvir (O) para ouvir no andamento (não conta rodada).",
                  "Espaço: ouça a contagem e toque inteiro, sem parar para corrigir."]
    else:                                                   # leitura (notas + ritmo)
        o_que = (f"Leitura: notas + ritmo (♩ = {bpm:g}). O metrônomo conta e você toca com o clique. "
                 "Vale nota certa e tempo certo; a correção aparece no fim.") if bpm else "Leitura: notas + ritmo."
        passos = ["Antes de valer, leia a partitura inteira: clave, armadura, compasso, nota mais aguda e mais grave.",
                  "Conte o ritmo em voz alta (\"1 e 2 e\") e bata na perna uma vez."]
        passos += [_PROVA] if prova else [_ENSAIO, "🔊 Ouvir (O) se quiser ouvir como soa (não conta rodada)."]
        passos.append("Espaço: ouça a contagem e toque com o clique, contando, sem parar para corrigir.")
    if prova and modo != "leitura":
        passos = [p for p in passos if p != _ENSAIO and not p.startswith("🔊")] + [_PROVA]
    if conduta in CONDUTA_PASSOS:                         # o guia de conduta manda nos passos
        passos = list(CONDUTA_PASSOS[conduta])
    if ex.get("explicacao"):
        o_que = str(ex["explicacao"])
    if ex.get("instrucoes"):
        ins = ex["instrucoes"]
        passos = [str(x) for x in ins] if isinstance(ins, list) else [str(ins)]
    lemb = ex.get("lembretes") or []
    lemb = [str(x) for x in lemb] if isinstance(lemb, list) else [str(lemb)]
    return {"o_que": o_que, "passos": passos, "conduta": conduta, "selo": CONDUTA_SELO.get(conduta),
            "ouvir_bloqueado": conduta in CONDUTA_SEM_OUVIR, "lembretes": lemb,
            "teoria": str(ex["teoria"]) if ex.get("teoria") else None}


def ex_publico(ex, modo):
    if modo == "teoria":
        return {"titulo": ex["titulo"], "modo": modo, "perguntas": ex["perguntas"], "compasso": "4/4", "bpm": 60,
                "notas": [], "clave": "sol", "duracao_b": 0, "criterios": ex["criterios"],
                "explicacao": explicacao(ex, modo)}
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
            "peca": ex.get("peca"), "explicacao": explicacao(ex, modo)}


def _faixa(par):
    clave, de, ate = P.FAIXAS.get(par.get("faixa") or "sol-basica", ("sol", "C4", "G4"))
    de = ler_nota(par.get("de") or de).midi
    ate = ler_nota(par.get("ate") or ate).midi
    if ate - de < 4:
        raise ValueError("A faixa precisa ter pelo menos 3 teclas brancas.")
    return de, ate


def gerar_notas_soltas(de, ate, n, saltos, rng, acidentes="nenhum", juntas="1"):
    nomes, armadura = sortear_nomes(n, de, ate, max(1, saltos), acidentes, rng, prob_acidente=0.2)
    nomes = juntar_notas(nomes, juntas, de, ate, armadura, rng)
    toks = []
    for k, nome in enumerate(nomes):
        toks.append(nome + "/q")
        if k % 4 == 3 and k < n - 1:
            toks.append("|")
    return " ".join(toks), armadura


def _sufixo_acid(acidentes, juntas="1"):
    suf = ""
    if acidentes == "alguns":
        suf = " — com ♯/♭"
    elif acidentes in NOME_ARMADURA and acidentes != "C":
        suf = f" — {NOME_ARMADURA[acidentes]}"
    if juntas in JUNTAS and juntas != "1":
        suf += f" — {JUNTAS[juntas]}"
    return suf


def exercicio_de_tocar(par):
    """Modos `tecnica` e `peca`: o MESMO exercício que o terminal monta (`./piano escala|acordes|tocar`).

    tecnica: {"comando": "escala --tom C --maos MD --figura e --bpm 60"} (o texto dos treinos em habilidades.json)
    peca:    {"nome": "ode-alegria-mj", "compassos": "1-4", "so_mao": "MD"}
    `bpm` (opcional) troca o andamento; critérios = os do exercício + os da habilidade + `criterios` extras
    (`null` num critério extra tira o herdado; a checagem de articulação já vê o resultado).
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
    hab = par.get("habilidade")
    item = (carregar_habilidades().get(hab) or {}) if hab else {}
    tirados = []                                       # `null` em `criterios` tira o herdado (antes da checagem)
    crit = mesclar_criterios(ex.get("criterios"), item.get("criterios"), par.get("criterios"), tirados=tirados)
    ex["criterios"] = crit
    if tirados:
        ex["criterios_tirados"] = tirados
    arts = {n.get("art") or ex.get("art_padrao") for n in ex["notas"]}
    for chave, art, nome in (("legato_min_pct", "leg", "legato"), ("staccato_min_pct", "st", "staccato")):
        if crit.get(chave) is not None and art not in arts:
            raise ValueError(f"o critério {chave} não tem como ser medido: o exercício não tem notas em {nome} "
                             f"(use --articulacao {nome} no comando, ou tire o critério: \"{chave}\": null)")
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


TEXTOS_PROFESSOR = ("explicacao", "instrucoes", "primeira_vista", "conduta", "lembretes", "teoria")


def novo_exercicio(par, rng=None):
    modo, ex = _novo_exercicio(par, rng)
    for k in TEXTOS_PROFESSOR:
        if par.get(k) not in (None, "", []):
            ex[k] = par[k]
    return modo, ex


def _novo_exercicio(par, rng=None):
    modo = par.get("modo", "leitura")
    if modo == "teoria":
        ex = exercicio_de_teoria(par, rng or (E.rng if E else random.Random()))
        if par.get("habilidade"):
            ex["habilidade"] = par["habilidade"]
            ex["criterios"].update(criterios_da_habilidade(par["habilidade"], modo))
        return modo, _criterios_extras(ex, par)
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
    juntas = str(par.get("juntas") or "1")
    if juntas not in JUNTAS:
        raise ValueError(f"juntas inválido: {juntas} (use {', '.join(JUNTAS)})")
    rng = rng or (E.rng if E else random.Random())
    if par.get("fonte"):
        from exercicios import exercicio_da_musica
        ex = exercicio_da_musica(par["fonte"], modo, bpm)
    elif modo == "ritmo":
        padrao, comp = gerar_ritmo(nivel, compasso, compassos, rng)
        ex = construir_ritmo(padrao, comp, bpm, nivel=nivel)
    elif modo == "notas":
        de, ate = _faixa(par)
        linha, arm = gerar_notas_soltas(de, ate, int(par.get("n") or 8), saltos, rng, acidentes, juntas)
        ex = construir_leitura(linha, "4/4", bpm, armadura=arm)
        ex["titulo"] = f"Só notas — {nome_pt(de)} a {nome_pt(ate)}" + _sufixo_acid(acidentes, juntas)
    else:
        de, ate = _faixa(par)
        arm = "C"
        if par.get("partitura"):
            linha, comp = par["partitura"], compasso or "4/4"
            arm = par.get("armadura") or "C"
        else:
            linha, comp = gerar_leitura(nivel, de, ate, compasso, compassos, saltos, rng, acidentes, juntas)
            arm = gerar_leitura.ultima_armadura
        ex = construir_leitura(linha, comp, bpm, mao="MD" if de >= 57 else "ME", nivel=nivel, armadura=arm)
        ex["titulo"] += _sufixo_acid(acidentes, "1" if par.get("partitura") else juntas)
    ex["criterios"] = dict(CRIT[modo])
    if par.get("habilidade"):                          # a régua é a da habilidade (aula 2: LEI-03 pede 95%, não 90)
        ex["habilidade"] = par["habilidade"]
        ex["criterios"].update(criterios_da_habilidade(par["habilidade"], modo))
    return modo, _criterios_extras(ex, par)


def _criterios_extras(ex, par):
    """`criterios` do exercício (já com os da etapa do plano): vencem os herdados; `null` tira o critério."""
    tirados = list(ex.get("criterios_tirados") or [])
    ex["criterios"] = mesclar_criterios(ex["criterios"], par.get("criterios"), tirados=tirados)
    if tirados:
        ex["criterios_tirados"] = tirados
    return ex


# critérios do catálogo que cada modo sabe medir (o resto é de outro exercício da mesma habilidade)
CRIT_MEDIVEIS = {"notas": ("acerto_min_pct", "tempo_medio_max_s"),
                 "teoria": ("acerto_min_pct", "tempo_medio_max_s"),
                 "leitura": ("precisao_min_pct", "erros_max", "faltas_max", "extras_max", "desvio_medio_max_ms",
                             "desvio_max_ms", "hesitacoes_max", "pct_bom_min", "duracao_min_pct")}
CRIT_MEDIVEIS["ritmo"] = CRIT_MEDIVEIS["leitura"]


def criterios_da_habilidade(hid, modo):
    from exercicios import carregar_habilidades
    item = carregar_habilidades().get(hid) or {}
    return {k: v for k, v in (item.get("criterios") or {}).items() if k in CRIT_MEDIVEIS[modo]}


# ----------------------------------------------------------------- marcas do resultado
CLASSE = {"perfeito": "ok", "bom": "bom", "aceitavel": "aceitavel", "fora": "fora"}


def marcas_de(av, ex):
    marcas = []
    for d, n in zip(av["detalhe"], ex["notas"]):
        dev = d.get("vs_metronomo_ms", d.get("desvio_ms"))
        m = {"status": d["status"], "classe": d.get("classe"), "desvio_ms": dev}
        if d.get("dur_tocada_b") is not None and d.get("valor_b"):      # barra de duração: só o que o avaliador mediu
            m["dur_tocada_b"], m["valor_b"] = d["dur_tocada_b"], d["valor_b"]
            m["duracao"] = d.get("duracao")             # ok | curta | longa | None (não julgada: staccato etc.)
        if d.get("fora_do_lugar"):                   # nota certa tocada fora do lugar (deslocamento em tempos)
            m["fora_do_lugar"] = d["fora_do_lugar"]["desloc_b"]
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
            "duracao": av.get("duracao"),
            "desvio_medio_ms": av["tempo"].get("desvio_medio_ms"),
            "bpm_real": av["tempo"].get("bpm_real"),
            "observacoes": av["observacoes"], "marcas": marcas, "extras": extras, "arquivo": arquivo,
            "criterios": {k: c.get("alvo") for k, c in (av.get("criterios") or {}).items()},     # a meta que a tela mostra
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


class RodadaDescartada(Exception):
    """Rodada avulsa sem nenhuma nota, substituída pelo professor: não vira resultado nem gravação."""


def _ver_descarte(eventos):
    if E.descartar and not any(e["tipo"] == "on" for e in eventos):
        raise RodadaDescartada


CONTAGEM_COMPASSOS = 1        # na página a contagem de entrada é sempre de 1 compasso (pedido do aluno, 2026-12-19)


def _reler_latencia():
    """`./piano calibrar` roda noutro processo e grava no config.json: a página já aberta passa a usar o valor novo na
    rodada seguinte (na aula 1 as 35 rodadas depois da calibração foram medidas com latência 0, não 18 ms)."""
    try:
        lat = json.loads(P.CONFIG.read_text(encoding="utf-8")).get("latencia_ms")
    except (OSError, ValueError):
        return                                       # sem config ou ilegível: fica a que já valia
    if isinstance(lat, dict):
        E.cfg["latencia_ms"] = lat


def _rodada_tempo(ex, modo, click):
    from midi_io import Clique
    bpm = ex["bpm"]
    _reler_latencia()
    if E.simular:
        eventos, grade = _simular_tempo(ex)
    else:
        clique = Clique(click, E.cfg.get("porta_saida"))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                eventos, grade = P.capturar_exercicio(E.ent, ex, clique, bpm, CONTAGEM_COMPASSOS, False, E.cfg,
                                                      parar=lambda: E.parar, ao_iniciar=_set_grade)
        finally:
            clique.fechar()
    _ver_descarte(eventos)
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
              "duracao_pct": (av.get("duracao") or {}).get("pct_ok"),
              "desvio_medio_ms": av["tempo"].get("desvio_medio_ms")}
    return res, rodada


def _tocadas(eventos, grade):
    if not grade:
        return []
    t0, spb = grade["t0"] + (grade.get("latencia_s") or 0), grade["spb"]
    return [{"b": round((e["t"] - t0) / spb, 4), "p": e["nota"]}
            for e in eventos if e["tipo"] == "on" and e.get("canal") != 9]


def _simular_tempo(ex):
    from simular import simular
    bpc = P.tempos_por_compasso(ex["compasso"])
    spb = 60.0 / ex["bpm"]
    roteiro, E.sim_proxima = E.sim_proxima, None      # teste: o que a próxima rodada simulada deve "tocar"
    if roteiro is not None:
        erradas = {int(k): ex["notas"][int(k)]["p"] + int(v) for k, v in (roteiro.get("erradas") or {}).items()}
        ev, gr = simular(ex, bpm_real=roteiro.get("bpm_real") or ex["bpm"], jitter_ms=roteiro.get("jitter_ms", 8),
                         com_grade=True, semente=roteiro.get("semente", 1), erradas=erradas,
                         assinc_me_ms=roteiro.get("assinc_me_ms", 0.0), faltando=roteiro.get("faltando"),
                         duracoes={int(k): v for k, v in (roteiro.get("duracoes") or {}).items()})
    else:
        erradas = {}
        if ex["notas"] and ex["notas"][0].get("p") is not None and E.rng.random() < 0.5:
            k = E.rng.randrange(len(ex["notas"]))
            erradas[k] = ex["notas"][k]["p"] + 2
        ev, gr = simular(ex, bpm_real=ex["bpm"], jitter_ms=E.rng.choice([12, 30, 70]), com_grade=True,
                         semente=E.rng.randrange(10 ** 6), erradas=erradas)
    agora = E.ent.agora()
    anac = ex.get("anacruse") or 0.0                  # como em piano.capturar_exercicio: completa o compasso da anacruse
    n_cont = CONTAGEM_COMPASSOS * bpc + ((bpc - anac) % bpc if anac else 0.0)
    t0 = agora + 0.4 + n_cont * spb
    desloc = t0 - gr["t0"]
    for e in ev:
        e["t"] += desloc
    gr = dict(gr, t0=t0, contagem_b=n_cont, clique="simulado")
    E.ent.zerar()
    E.ent.agendar(ev)
    _set_grade(gr)
    fim = t0 + (ex["duracao_b"] + 0.5) * spb
    while E.ent.agora() < fim and not E.parar:
        time.sleep(0.03)
    return E.ent.copiar_eventos(), gr


JANELA_JUNTAS = 0.35          # s entre a 1ª e a última tecla de uma dupla/tripla no modo "Só notas"


def _rodada_notas(ex):
    """Sem tempo: cada nota (ou grupo de notas juntas: dupla/tripla) acende; tocou certo, avança; errou, fica
    (e conta como erro). Grupo: as teclas têm de ser tocadas juntas (até JANELA_JUNTAS s entre a 1ª e a última)
    e têm de ser exatamente as do grupo — nota a mais, a menos ou trocada = errado, com o que tocou."""
    alvo = [n for n in ex["notas"] if n.get("p") is not None]
    grupos = []                                  # índices de `alvo` tocados juntos (mesmo tempo b)
    for i, n in enumerate(alvo):
        if grupos and abs(alvo[grupos[-1][0]]["b"] - n["b"]) < 1e-6:
            grupos[-1].append(i)
        else:
            grupos.append([i])
    marcas = [{"status": "pendente", "tentativas": [], "tempo_s": None} for _ in alvo]
    for g in grupos:
        if len(g) > 1:
            marcas[g[0]]["alvo"] = "+".join(alvo[i]["nome"] for i in g)
            for i in g[1:]:
                marcas[i]["parte_de"] = g[0]
    prog = {"idx": 0, "grupo": grupos[0] if grupos else [], "marcas": marcas}
    with E.lock:
        E.prog = prog
        E.fase = "tocando"
        E.grade = None
    eventos = []
    roteiro, E.sim_proxima = (E.sim_proxima or {}), None   # teste: {"notas": [[tentativa, ...] por grupo]}
    tent_sim = [list(t) for t in roteiro.get("notas") or []]
    E.ent.limpar_fila()                      # o que foi tocado antes de começar (inclusive no cronômetro) não conta

    def simular_grupo(g):
        ps = [alvo[i]["p"] for i in g]
        fila = tent_sim[gi] if gi < len(tent_sim) else None
        if fila:                                 # roteiro: lista de notas ou "certa"
            t = fila.pop(0)
            ps = ps if t == "certa" else list(t)
        elif fila is None and E.rng.random() < 0.2:
            ps[E.rng.randrange(len(ps))] += 1
        t = E.ent.agora()
        for k, p in enumerate(ps):
            ev = {"t": t + 0.01 * k, "tipo": "on", "nota": p, "vel": 64, "canal": 0}
            E.ent.injetar(ev)
            E.ent.injetar(dict(ev, tipo="off", vel=0))

    gi = 0
    t_nota = time.perf_counter()
    while gi < len(grupos) and not E.parar:
        g = grupos[gi]
        if E.simular:
            time.sleep(float(roteiro.get("pausa_s") or E.rng.uniform(0.6, 1.8)))
            simular_grupo(g)
        ev = E.ent.proxima_nota(timeout=0.2)
        if not ev or ev.get("tipo") != "on":
            continue
        eventos.append(ev)
        tocadas = [ev["nota"]]
        esperadas = sorted(alvo[i]["p"] for i in g)
        if len(g) > 1:                           # junta as teclas da mesma "batida"
            limite = time.perf_counter() + JANELA_JUNTAS
            while sorted(set(tocadas)) != esperadas and len(set(tocadas)) < len(g) + 2:
                resto = limite - time.perf_counter()
                if resto <= 0:
                    break
                ev2 = E.ent.proxima_nota(timeout=resto)
                if ev2 and ev2.get("tipo") == "on":
                    eventos.append(ev2)
                    tocadas.append(ev2["nota"])
        m = marcas[g[0]]
        with E.lock:
            if sorted(set(tocadas)) == esperadas:
                st_ = "ok" if not m["tentativas"] else "corrigida"
                for i in g:
                    marcas[i]["status"] = st_
                m["tempo_s"] = round(time.perf_counter() - t_nota, 2)
                gi += 1
                prog["idx"] = grupos[gi][0] if gi < len(grupos) else len(alvo)
                prog["grupo"] = grupos[gi] if gi < len(grupos) else []
                t_nota = time.perf_counter()
            else:
                m["tentativas"].append("+".join(soletrar(p).en() for p in sorted(set(tocadas))))
    _ver_descarte(eventos)
    with E.lock:
        E.fase = "avaliando"
    principais = [marcas[g[0]] for g in grupos]
    feitas = [m for m in principais if m["status"] != "pendente"]
    certas = sum(1 for m in feitas if m["status"] == "ok")
    tempos = [m["tempo_s"] for m in feitas if m["tempo_s"] is not None]
    acerto = round(100 * certas / len(grupos), 1) if grupos else 0
    tmed = round(st.mean(tempos), 2) if tempos else None
    crit = ex["criterios"]
    acerto_min, tempo_max = crit.get("acerto_min_pct"), crit.get("tempo_medio_max_s")     # sem = tirado com `null`
    aprovado = (len(feitas) == len(grupos) and tmed is not None
                and (acerto_min is None or acerto >= acerto_min) and (tempo_max is None or tmed <= tempo_max))
    nome_g = lambda g: "+".join(nome_pt(alvo[i]["p"]) for i in g)  # noqa: E731
    nome_t = lambda t: "+".join(nome_pt(ler_nota(x).midi) for x in t.split("+"))  # noqa: E731
    obs = []
    errou = [(g, marcas[g[0]]) for g in grupos if marcas[g[0]]["tentativas"]]
    if errou:
        obs.append("Errou: " + "; ".join(f"{nome_g(g)} (tocou {', '.join(nome_t(t) for t in m['tentativas'])})"
                                        for g, m in errou))
    lentas = [nome_g(g) for g in grupos
              if tempo_max is not None and marcas[g[0]]["tempo_s"] and marcas[g[0]]["tempo_s"] > tempo_max * 1.5]
    if lentas:
        obs.append("Demorou em: " + ", ".join(lentas))
    if len(feitas) < len(grupos):
        obs.append(f"Parou antes do fim ({len(feitas)}/{len(grupos)}).")
    caminho = P.salvar_gravacao({"tipo": "leitura-notas", "origem": "web", "habilidade": ex.get("habilidade"),
                                 "porta": E.ent.nome, "exercicio": ex, "eventos": eventos,
                                 "respostas": prog["marcas"],
                                 "avaliacao": {"aprovado": aprovado, "acerto_pct": acerto, "tempo_medio_s": tmed,
                                               "criterios": crit, "observacoes": obs}},
                                "notas-web")
    rel = caminho.relative_to(P.RAIZ).as_posix()
    res = {"aprovado": aprovado, "acerto_pct": acerto, "tempo_medio_s": tmed, "observacoes": obs,
           "marcas": prog["marcas"], "arquivo": rel, "criterios": crit,
           "notas": {"certas": certas, "total": len(grupos), "erradas": len(errou),
                     "faltando": len(grupos) - len(feitas), "extras": 0}}
    rodada = {"partitura": ex.get("partitura"), "compasso": ex["compasso"], "bpm": None, "arquivo": rel,
              "aprovado": aprovado, "notas_certas": certas, "notas_total": len(grupos), "erros": len(errou),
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
    s = Q.Sessao(ex["perguntas"], ex["criterios"], inicio=E.ent.agora(), tirados=ex.get("criterios_tirados") or ())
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
    _ver_descarte(eventos)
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
    """Valida e devolve o que tocar: eventos (ataque, soltura, pedal) da gravação — sem os cliques gravados —
    e, se ela tem a grade do clique, o metrônomo no lugar onde ele soou, começando 1 compasso de contagem antes
    do compasso da 1ª nota. Devolve (eventos, cliques [(t, forte)], t_ini, info para a página)."""
    import math
    from teoria import tempos_por_compasso, unidade_clique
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
    cliques, t_ini, n_cont = [], t1, 0
    b0 = None
    if gr.get("t0") is not None and gr.get("spb"):
        t0, spb, lat = gr["t0"], gr["spb"], gr.get("latencia_s") or 0.0
        b0 = (t1 - lat - t0) / spb
        ex = d.get("exercicio") or {}
        comp = ex.get("compasso") or d.get("compasso") or "4/4"
        bpc, uc = tempos_por_compasso(comp), unidade_clique(comp)
        anac = ex.get("anacruse", 0.0) or 0.0
        barra = anac + math.floor((b0 - anac + 0.25 * uc) / bpc) * bpc     # compasso da 1ª nota (um pouco antes conta)
        b_ini = barra - bpc                                                # + 1 compasso de contagem
        ult_b = (evs[-1]["t"] - lat - t0) / spb
        b_fim = max(ex.get("duracao_b") or 0.0, math.ceil(ult_b))           # como na rodada: clique até o fim
        b = b_ini
        while b < b_fim - 1e-9:
            pos = (b - anac) % bpc
            cliques.append((t0 + lat + b * spb, abs(pos) < 1e-6 or abs(pos - bpc) < 1e-6))
            b += uc
        n_cont = sum(1 for t, _ in cliques if t < t0 + lat + barra * spb - 1e-6)
        t_ini = min(t1, cliques[0][0]) if cliques else t1
    return evs, cliques, t_ini, {"dur_s": round(evs[-1]["t"] - t1, 3), "b0": b0, "spb": gr.get("spb"),
                                 "pre_s": round(t1 - t_ini, 3), "contagem": n_cont, "clique": bool(cliques)}


def _bater_gravacao(click, saida):
    """Como o Clique da rodada, mas com a saída que já está tocando a gravação (não abre a porta 2×)."""
    if click == "som" and not E.simular:
        try:
            from midi_io import SomPC
            som = SomPC()
            return lambda forte: som.tocar("forte" if forte else "fraco")
        except Exception:
            pass
    if click in ("som", "piano") and saida:
        def bater(forte):
            p = 76 if forte else 77                       # GM: wood block agudo/grave (canal 10)
            saida.nota(p, 110 if forte else 80, 9)
            saida.soltar(p, 9)
        return bater
    return None                                           # visual / nenhum: sem som


def _ouvir_gravacao(evs, cliques, t_ini, click, rel):
    """Toca a gravação (não grava, não conta rodada), com o metrônomo e 1 compasso de contagem quando há grade.
    Parar solta todas as notas e o pedal."""
    from midi_io import Agenda
    saida = _abrir_saida(click)
    E.hub.marcar("ouvir_gravacao", arquivo=rel, origem="página")
    atraso = 0.4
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
            acoes.append((perf0 + e["t"] - t_ini, f))
    bater = _bater_gravacao(click, saida) if cliques else None
    if bater:
        for t, forte in cliques:
            acoes.append((perf0 + t - t_ini, lambda f=forte: bater(f)))
    ag = Agenda(acoes)
    ag.start()
    fim = perf0 + max([evs[-1]["t"]] + [t for t, _ in cliques]) - t_ini + 0.2
    while time.perf_counter() < fim and not E.parar:
        time.sleep(0.02)
    ag.parar()
    if saida:
        for p in sorted(soando):
            saida.soltar(p, 0)
        saida.mo.send_message([0xB0, 64, 0])                  # pedal solto
        saida.mo.send_message([0xB9, 123, 0])                 # clique (canal 10) desligado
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


def _fase_inicial():
    return "tocando" if E.modo in ("notas", "teoria") else "contagem"


def _comecar_rodada():
    """Daqui em diante a rodada vale: confere a conduta e começa o relógio do plano."""
    E.conduta_rodada = verificar_conduta()
    E.ex["_tocada"] = True
    if E.plano and E.plano.pop("espera_aluno", False):     # aberto pelo professor: conta daqui
        agora = time.time()
        E.plano["t0"] = agora
        E.plano["t_etapa"][E.plano["i"]] = agora


def _preparar_e_executar(click):
    """Lá0: espera o cronômetro (PREPARO_S) e começa a rodada. Parar, ou o professor abrir outra coisa, durante ele =
    a rodada não aconteceu: a partitura continua na tela e nada é gravado."""
    while not E.parar and (falta := E.preparo_ate - time.monotonic()) > 0:
        time.sleep(min(0.02, falta))
    try:
        with E.lock:
            if E.parar:
                E.fase = "pronto"
                return
            E.rodada_perf0, E.rodada_seq0 = time.perf_counter(), E.hub.seq
            E.fase = _fase_inicial()
        _comecar_rodada()
    except Exception as e:
        traceback.print_exc()
        with E.lock:
            E.resultado, E.fase = {"erro": f"{type(e).__name__}: {e}"}, "erro"
        return
    _executar(click)


def _executar(click):
    ex, modo = E.ex, E.modo
    E.hub.marcar("exercicio_inicio", rotulo=ex.get("titulo"), origem="página", modo=modo,
                 plano=E.plano["def"].get("id") if E.plano else None)
    try:
        if modo == "notas":
            res, rodada = _rodada_notas(ex)
        elif modo == "teoria":
            res, rodada = _rodada_teoria(ex)
        else:
            res, rodada = _rodada_tempo(ex, modo, click)
        if E.plano and ex.get("conduta") == "a_frio":          # um teste a frio não é aquecimento do próximo
            E.plano["janelas_frio"].append((E.rodada_perf0, time.perf_counter()))
        rodada["params"] = dict(E.params)
        if E.conduta_rodada:
            rodada["conduta"] = E.conduta_rodada
            res["conduta"] = E.conduta_rodada
            res["conduta_texto"] = texto_conduta(E.conduta_rodada)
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
    except RodadaDescartada:
        E.hub.marcar("exercicio_descartado", rotulo=ex.get("titulo"), origem="página",
                     motivo="rodada avulsa sem notas, substituída pelo professor")
        with E.lock:
            E.resultado, E.prog, E.grade = None, None, None
            E.fase = "pronto"
        return
    except Exception as e:
        traceback.print_exc()
        with E.lock:
            E.resultado = {"erro": f"{type(e).__name__}: {e}"}
            E.fase = "erro"
    _eventos_da_rodada(E.resultado or {}, modo, ex)


# ----------------------------------------------------------------- conduta do exercício (conduta-exercicios.md)
def _ex_usa_teclas_resposta():
    """A partitura na tela tem nota numa tecla de resposta? Então essas teclas valem como notas (não respostas)."""
    import midi_io
    ex = E.ex if E else None
    if not ex or not midi_io.TECLAS_RESPOSTA:
        return False
    cache = getattr(E, "_usa_resp", None)
    if cache is None or cache[0] is not ex:
        teclas = set(midi_io.TECLAS_RESPOSTA)
        E._usa_resp = cache = (ex, any(n.get("p") in teclas for n in ex.get("notas") or []))
    return cache[1]


def _partitura_na_tela():
    """Marca o instante em que a partitura atual apareceu: o que for tocado daqui até o Espaço é "tocou antes"."""
    E.ex_perf0 = time.perf_counter()
    E.ex_seq0 = E.hub.seq


def _chave_fonte(f):
    f = f or {}
    return json.dumps({k: f.get(k) for k in ("musica", "voz", "compassos")}, sort_keys=True)


def _fontes_da_gravacao(d):
    """Os trechos de música de uma gravação (exercício, etapas do plano ou parâmetros das rodadas)."""
    cands = [(d.get("exercicio") or {}).get("fonte") if isinstance(d.get("exercicio"), dict) else None]
    for et in d.get("etapas") or []:
        cands.append((et.get("exercicio") or {}).get("fonte"))
    for r in d.get("rodadas") or []:
        cands.append((r.get("params") or {}).get("fonte"))
    return {_chave_fonte(c) for c in cands if c}


FONTES = IndiceJson(_fontes_da_gravacao, lambda pasta, nome: not (nome.startswith("aula-") or pasta.startswith("_")))


def _fonte_ja_tocada(fonte):
    """Arquivo de uma gravação anterior com o mesmo trecho de música (exercício ou parâmetros da rodada), ou None.
    Roda no Espaço: por isso o índice, já lido quando a página abre (`_ler_indices`)."""
    alvo = _chave_fonte(fonte)
    for f, fontes in reversed(FONTES.ler(P.GRAV)):
        if alvo in fontes:
            return f.relative_to(P.RAIZ).as_posix()
    return None


def _ler_indices():
    """Primeira leitura das gravações, ao abrir a página: sem isso, quem espera é o aluno, no Espaço."""
    FONTES.ler(P.GRAV)
    PL.EXECUCOES.ler(PL.GRAV)


def _minutos_tocando(ts, pausa_max=5.0):
    """Tempo ativo (min): soma dos intervalos entre ataques de até `pausa_max` s."""
    ts = sorted(ts)
    return round(sum(b - a for a, b in zip(ts, ts[1:]) if b - a <= pausa_max) / 60, 1)


def verificar_conduta():
    """No Espaço: confere a conduta da partitura na tela. Só registra (nunca bloqueia o piano)."""
    ex = E.ex or {}
    tipo = ex.get("conduta") or "ensino"
    viol, nao = [], []
    if tipo in CONDUTA_SEM_OUVIR:
        with E.hub.cond:
            ons = [x for x in E.hub.buf if x["seq"] > E.ex_seq0 and x.get("tipo") == "on" and x.get("canal") != 9
                   and not x.get("comando")]
        if ons:
            parede = time.time() - (time.perf_counter() - ons[0]["perf"])
            viol.append({"tipo": "tocou_antes", "notas": len(ons), "primeiras": [nome_pt(x["nota"]) for x in ons[:6]],
                         "hora": time.strftime("%H:%M:%S", time.localtime(parede))})
    if tipo == "a_frio":
        a = E.hub.aula
        if a is not None and a.estado == "gravando" and E.ex_perf0 is not None:
            limite = a.t(E.ex_perf0)
            with a.lock:
                ts = [e["t"] for e in a.eventos if e["tipo"] == "on" and e.get("canal") != 9 and e["t"] < limite]
            # o que foi tocado dentro dos testes a frio anteriores deste plano é teste, não aquecimento
            testes = [(a.t(p0), a.t(p1)) for p0, p1 in (E.plano or {}).get("janelas_frio", [])]
            ts = [t for t in ts if not any(t0 <= t <= t1 for t0, t1 in testes)]
            if ts:
                viol.append({"tipo": "aquecido_antes", "notas": len(ts), "minutos": _minutos_tocando(ts)})
        else:
            nao.append("aquecido_antes: sem gravação da aula, não deu para conferir")
    if tipo == "primeira_vista" and ex.get("fonte"):
        if _chave_fonte(ex["fonte"]) in E.ouvidos:
            viol.append({"tipo": "material_ja_visto", "onde": "ouvido com Ouvir nesta página"})
        else:
            arq = _fonte_ja_tocada(ex["fonte"])
            if arq:
                viol.append({"tipo": "material_ja_visto", "onde": f"tocado em {arq}"})
    out = {"tipo": tipo, "respeitada": not viol, "violacoes": viol}
    if nao:
        out["nao_verificado"] = nao
    return out


def conduta_de_rodadas(tipo, rodadas):
    """Conduta de uma etapa a partir das rodadas (cada uma com a sua verificação)."""
    vs = [dict(v, rodada=k + 1) for k, r in enumerate(rodadas) for v in (r.get("conduta") or {}).get("violacoes", [])]
    nao = sorted({x for r in rodadas for x in (r.get("conduta") or {}).get("nao_verificado", [])})
    out = {"tipo": tipo or "ensino", "respeitada": not vs, "violacoes": vs}
    if nao:
        out["nao_verificado"] = nao
    return out


def conduta_da_sessao(etapas):
    """etapas: [{"conduta": {...}}] → uma conduta para a sessão (a das etapas que medem, se houver)."""
    cs = [e["conduta"] for e in etapas if e.get("conduta")]
    medem = [c for c in cs if c["tipo"] != "ensino"] or cs
    if not medem:
        return {"tipo": "ensino", "respeitada": True, "violacoes": []}
    tipos = sorted({c["tipo"] for c in medem})
    vs = [dict(v, etapa=k + 1) for k, c in enumerate(cs) for v in c["violacoes"]]
    return {"tipo": tipos[0] if len(tipos) == 1 else "+".join(tipos), "respeitada": not vs, "violacoes": vs}


# ----------------------------------------------------------------- aula de cada sessão
def aula_gravando():
    """Id ("aula N - AAAAMMDD") da aula que está gravando agora nesta página, ou None."""
    a = E.hub.aula if E is not None else None
    return a.id if a is not None and a.estado == "gravando" else None


def aula_atual(explicita=None, marcada=None):
    """A aula a que uma sessão que termina agora pertence — a regra é esta, em todos os caminhos:
    a aula escrita no plano (explícita) > a aula gravando > a marcada no seletor da página/plano > E.aula > None."""
    return explicita or aula_gravando() or marcada or (E.aula if E is not None else None)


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
                                     "aula": aula_atual(),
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
    if E.fase in FASES_RODADA:
        return "o aluno está no meio de uma rodada; espere ela terminar (./piano professor aguardar --ate fim_rodada)"
    if E.fase == "ouvindo":
        return "a página está tocando o exemplo (Ouvir); tente de novo em alguns segundos"
    t = E.hub.terminal_ativo()
    if t:
        return f"um comando de terminal está usando o piano ({t['comando']}); espere ele terminar"
    return None


def _avulsa_sem_notas():
    """Rodada fora de plano em andamento que ainda não recebeu nenhuma nota (Lá0 e teclas de resposta não são notas)."""
    if E.plano or E.fase not in ("preparo", "contagem", "tocando"):
        return False
    with E.hub.cond:
        return not any(x["seq"] > E.rodada_seq0 and x.get("tipo") == "on" and x.get("canal") != 9
                       and not x.get("comando") and not x.get("resposta") for x in E.hub.buf)


def _descartar_avulsa(espera=5.0):
    """Para a rodada avulsa vazia e espera ela sair do caminho. True se a página ficou livre."""
    with E.lock:
        E.descartar = E.parar = True
    fim = time.monotonic() + espera
    while E.fase in FASES_RODADA and time.monotonic() < fim:
        time.sleep(0.02)
    return E.fase not in FASES_RODADA


def professor_abrir(par):
    """Valida e abre um plano (ou um exercício avulso no formato de uma etapa) já pronto para o aluno tocar."""
    if par.get("plano"):
        d = PL.carregar(str(par["plano"]))
        if par.get("comentario"):                        # o comentário de agora vence o escrito no plano
            d["comentario"] = str(par["comentario"])
    elif par.get("etapa") or par.get("exercicio"):
        etapa = dict(par.get("etapa") or {"exercicio": par["exercicio"]})
        if "exercicio" not in etapa and "modo" in etapa:      # mandou só o exercício: vira uma etapa
            etapa = {"exercicio": etapa}
        etapa.setdefault("titulo", par.get("titulo") or "Exercício do professor")
        for k in ("rodadas", "ate_aprovar", "min_aprovadas", "max_rodadas", "andamento", "criterios"):
            if k in par and k not in etapa:
                etapa[k] = par[k]
        # habilidade / degrau / aula: tanto faz vir na flag ou no próprio JSON (na etapa ou no exercício)
        topo = {}
        exj = etapa.get("exercicio") if isinstance(etapa.get("exercicio"), dict) else {}
        for k in ("habilidade", "degrau", "aula", "conduta"):
            no_json = etapa.get(k) or exj.get(k)
            if k not in ("degrau", "conduta"):          # degrau e conduta também são campos de etapa: ficam nela
                etapa.pop(k, None)
            na_flag = par.get(k)
            if no_json and na_flag and str(no_json) != str(na_flag):
                raise ValueError(f"{k} diferente na flag ({na_flag}) e no JSON do --exercicio ({no_json}): "
                                 "mande um só, ou os dois iguais")
            topo[k] = na_flag or no_json or None
        if topo["conduta"]:
            etapa["conduta"] = topo["conduta"]
        d = PL.normalizar({"titulo": par.get("titulo") or etapa["titulo"], "comentario": par.get("comentario") or "",
                           "habilidade": topo["habilidade"], "degrau": topo["degrau"], "aula": topo["aula"],
                           "etapas": [etapa]},
                          "avulso-" + time.strftime("%Y%m%d-%H%M%S"))
    else:
        raise ValueError('diga o plano ({"plano": "<id>"}) ou o exercício ({"etapa": {...}})')
    erros = PL.validar(d, lambda q: novo_exercicio(q, random.Random(0)))
    if erros:
        raise ValueError("plano inválido: " + "; ".join(erros))
    ocupado = _ocupado_para_professor()
    if ocupado and not (_avulsa_sem_notas() and _descartar_avulsa()):
        return None, ocupado
    if E.plano:
        if not par.get("substituir"):
            pl = E.plano
            return None, (f"a página já tem o plano '{pl['def']['id']}' em andamento (etapa {pl['i'] + 1} de "
                          f"{len(pl['def']['etapas'])}); espere terminar (./piano professor aguardar) ou use "
                          "--substituir (o atual fica salvo como interrompido)")
        _evento_fim_plano(salvar_plano(completa=False))
    avisos = []
    g = aula_gravando()
    if d.get("aula") and g and d["aula"] != g:
        avisos.append(f"o plano traz aula {d['aula']}, diferente da aula gravando ({g}): vale a do plano")
    iniciar_plano(d)
    modo, ex, q = _exercicio_do_plano()
    with E.lock:
        E.ex, E.modo, E.params = ex, modo, dict(q)
        E.fase, E.resultado, E.prog, E.grade = "pronto", None, None, None
        _partitura_na_tela()
    E.plano["espera_aluno"] = True                     # o relógio do plano começa no 1º Espaço, não agora
    E.conversa.limpar_lembretes()                      # lembretes fixos eram do exercício anterior
    with E.prof_cond:
        E.prof["pedido"] += 1
        E.prof["base"] = E.prof["seq"]
        E.prof["ultimo_aberto"] = {"plano": d["id"], "titulo": d["titulo"], "quando": time.strftime("%Y-%m-%dT%H:%M:%S")}
    return {"ok": True, "plano": plano_publico(), "exercicio": ex["titulo"], "seq": E.prof["seq"],
            "aula": aula_atual(d.get("aula"), E.plano["aula"]), "habilidade": d.get("habilidade"),
            "degrau": d.get("degrau"), "avisos": avisos}, None


def professor_aguardar(ate="fim_sessao", timeout=900.0, desde=None, respostas=True):
    """Long-poll: devolve o 1º evento do tipo pedido depois de `desde` (padrão: o que o professor ainda não viu).
    Mensagem do aluno (tecla, botão ou texto) também acorda a espera, salvo `respostas=False`;
    `ate="resposta"` espera só por ela."""
    if ate not in ("fim_sessao", "fim_rodada", "resposta"):
        raise ValueError("ate: fim_sessao, fim_rodada ou resposta")
    tipos = {"resposta": ("mensagem_aluno",)}.get(ate, (ate, "mensagem_aluno") if respostas else (ate,))
    timeout = max(0.0, min(float(timeout), 3600.0))
    fim = time.monotonic() + timeout
    with E.prof_cond:
        base = E.prof["seq"] if desde == "agora" else (int(desde) if desde not in (None, "") else E.prof["base"])
        E.prof["aguardando"] += 1
        try:
            while True:
                ev = next((e for e in E.prof["eventos"] if e["seq"] > base and e["tipo"] in tipos), None)
                if ev:
                    E.prof["base"] = max(E.prof["base"], ev["seq"])
                    return {"evento": ev["tipo"] if ev["tipo"] == "mensagem_aluno" else ate, **ev}
                resta = fim - time.monotonic()
                if resta <= 0:
                    break
                E.prof_cond.wait(min(resta, 1.0))
        finally:
            E.prof["aguardando"] -= 1
    return {"evento": "timeout", "status": professor_status()}


def _nome_tecla(n):
    """Tecla preta com bemol (Si♭0, como se lê no teclado de baixo para cima), branca pelo nome."""
    if not eh_tecla_preta(n):
        return nome_pt(n)
    m = re.match(r"(\D+)(-?\d+)$", nome_pt(n + 1))
    return f"{m.group(1)}♭{m.group(2)}" if m else nome_pt(n)


def _log_conversa():
    a = E.conversa.arquivo
    if not a:
        return None
    try:
        return str(a.relative_to(P.RAIZ))
    except ValueError:
        return str(a)


def professor_status():
    pl = plano_publico()
    out = {"fase": E.fase, "modo": E.modo, "exercicio": E.ex.get("titulo") if E.ex else None,
           "bpm": E.ex.get("bpm") if E.ex and E.modo not in ("notas", "teoria") else None,
           "piano": E.ent.nome if E.ent else None, "erro_piano": E.erro_piano,
           "terminal": (E.hub.terminal_ativo() or {}).get("comando"), "gravacao_aula": _aula_status(),
           "aula": E.aula, "seq": E.prof["seq"], "ultimo_aberto": E.prof["ultimo_aberto"],
           "sessao_livre": None, "plano": None,
           "conversa": {"mensagens": E.conversa.seq, "pergunta_pendente": E.conversa.pendente,
                        "log": _log_conversa()}}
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
    return {"id": d["id"], "titulo": d["titulo"], "comentario": d["comentario"],
            "aula": aula_atual(d.get("aula"), pl["aula"]),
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
               "inicio": time.strftime("%Y-%m-%dT%H:%M:%S"), "aula": d.get("aula") or E.aula,   # marcada; ver aula_atual
               "t0": time.time(), "t_etapa": [None] * len(d["etapas"]), "dur_etapa": [None] * len(d["etapas"]),
               "estimativa": PL.estimar(d),
               "janelas_frio": [],        # (início, fim) em perf_counter de cada rodada a_frio já feita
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
    pl["aula"] = aula_atual(d.get("aula"), pl["aula"])
    condutas = [{"conduta": conduta_de_rodadas(e.get("conduta"), rs)} for e, rs in zip(d["etapas"], pl["rodadas"])]
    arquivo = None
    if todas:
        caminho = P.salvar_gravacao({"tipo": "plano-sessao", "origem": "web", "plano": d["id"], "titulo": d["titulo"],
                                     "aula": pl["aula"], "habilidade": d.get("habilidade"),
                                     "comentario": d["comentario"], "aceite": PL.descrever_aceite(d),
                                     "status": "concluida" if completa else "interrompida", "inicio": pl["inicio"],
                                     "duracao_s": duracao, "estimado_s": estimado,
                                     "degrau": d.get("degrau"),
                                     "conduta": conduta_da_sessao(condutas),
                                     "etapas": [{"titulo": e["titulo"], "exercicio": e["exercicio"], "veredito": est,
                                                 "habilidade": PL.habilidade_da_etapa(d, e),
                                                 "degrau": e.get("degrau") or d.get("degrau"),
                                                 "conduta": condutas[k]["conduta"],
                                                 "rodadas": rs, "duracao_s": pl["dur_etapa"][k],
                                                 "estimado_s": pl["estimativa"]["etapas_s"][k],
                                                 "estimado_modelo_s": pl["estimativa"]["etapas_modelo_s"][k]}
                                                for k, (e, est, rs) in enumerate(zip(d["etapas"], ver["etapas"],
                                                                                     pl["rodadas"]))],
                                     "veredito": ver, "resumo": resumo},
                                    f"plano-sessao-{d['id']}")
        arquivo = caminho.relative_to(P.RAIZ).as_posix()
    fim = {"id": d["id"], "titulo": d["titulo"], "aula": pl["aula"], "veredito": ver, "resumo": resumo,
           "conduta": conduta_da_sessao(condutas), "conduta_texto": texto_conduta(conduta_da_sessao(condutas)),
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
    for k in TEXTOS_PROFESSOR:                          # explicação/instruções escritas na etapa
        if et.get(k) not in (None, "", []):
            par.setdefault(k, et[k])
    if et.get("andamento"):                              # regra de andamento: ♩ da próxima rodada
        par["bpm"] = PL.andamento_estado(et["andamento"], E.plano["rodadas"][E.plano["i"]])["bpm"]
    hab = PL.habilidade_da_etapa(E.plano["def"], et)    # a da etapa, senão a do plano: a régua é a dela
    if hab:
        par["habilidade"] = hab
    PL.criterios_na_etapa(par, et)                      # os da etapa entram ANTES de montar (como no validar)
    modo, ex = novo_exercicio(par)
    ex["conduta"] = et.get("conduta") or PL.conduta_de(et)
    ex["_plano_etapa"] = [E.plano["def"]["id"], E.plano["i"]]     # a rodada só conta para a etapa desta partitura
    return modo, ex, par


def marcar_aula(rel, aula):
    if aula and not PL.aula_ok(aula):
        raise ValueError(f"aula precisa ser {PL.FORMATO_AULA}")
    caminho = (P.RAIZ / rel).resolve()
    if P.GRAV.resolve() not in caminho.parents or caminho.suffix != ".json":
        raise ValueError("arquivo fora de gravacoes/")
    d = json.loads(caminho.read_text(encoding="utf-8"))
    d["aula"] = aula or None
    gravar_json(caminho, d)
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
                                                                       "tempo_medio_s", "duracao_pct")} for x in e["rodadas"]]}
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
                                                       "partitura", "duracao_pct")}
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
               "observacoes": av.get("observacoes", []), "marcas": d.get("respostas", []), "arquivo": rel,
               "criterios": av.get("criterios")}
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

    def _arquivo(self, caminho: Path, aviso=None):
        tipos = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
        dados = caminho.read_bytes()
        if aviso:                                     # aviso visível já no 1º desenho, antes do JS montar o plano
            import html as H
            cls = "aviso-inicial frio" if aviso["conduta"] == "a_frio" else "aviso-inicial"
            dados = dados.replace(b'<div id="aviso-inicial" hidden></div>',
                                  f'<div id="aviso-inicial" class="{cls}">{H.escape(aviso["texto"])}</div>'.encode())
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
                return self._arquivo(WEB / "index.html", aviso=aviso_inicial())
            if u.path == "/api/tecla":                  # long-poll: a tecla de comando do piano = Espaço na página
                seq = E.hub.tecla_desde(int(q.get("desde") or 0), float(q.get("espera") or 20))
                return self._json({"seq": seq, "tecla": E.tecla_comando})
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
                    "faixas": {k: [v[0], nome_pt(ler_nota(v[1]).midi), nome_pt(ler_nota(v[2]).midi)]
                               for k, v in P.FAIXAS.items()},
                    "niveis": {k: v[0] for k, v in NIVEIS_RITMO.items()},
                    "sessao": {"modo": E.sessao["modo"], "rodadas": E.sessao["rodadas"],
                               "resumo": resumo_sessao(E.sessao)},
                    "ex": ex_publico(E.ex, E.modo) if E.ex else None, "fase": E.fase,
                    "tecla_comando": nome_pt(E.tecla_comando) if E.tecla_comando is not None else None,
                    "plano": plano_publico(), "aulas": PL.aulas(P.GRAV, P.RAIZ), "aula": E.aula,
                    "gravacao_aula": _aula_status(), "planos_carimbo": carimbo_planos(),
                    "professor_pedido": E.prof["pedido"],
                    "resultado": E.resultado if E.fase == "resultado" else None})
            if u.path == "/api/status":
                with E.lock:
                    out = {"fase": E.fase}
                    t = E.hub.terminal_ativo()
                    if t:
                        out["terminal"] = t["comando"]
                    if E.fase == "preparo":
                        out["preparo_s"] = round(max(0.0, E.preparo_ate - time.monotonic()), 2)
                    if E.fase == "ouvindo" and E.grade:
                        out["beat"] = round((_agora() - E.grade["t0"]) / E.grade["spb"], 3)
                    if E.fase in ("tocando", "avaliando") and E.ent is not None:
                        if E.grade:
                            g = E.grade
                            out["beat"] = round((E.ent.agora() - g["t0"]) / g["spb"], 3)
                            out["contagem_b"] = g.get("contagem_b")
                        if E.prog:
                            out["prog"] = E.prog
                    if E.fase in ("resultado", "erro"):
                        out["resultado"] = E.resultado
                        out["sessao"] = {"modo": E.sessao["modo"], "rodadas": E.sessao["rodadas"],
                                         "resumo": resumo_sessao(E.sessao)}
                return self._json(out)
            if u.path == "/api/sessoes":
                return self._json({"sessoes": listar_sessoes()})
            if u.path == "/api/aulas":                  # aba Aulas: as aulas feitas (só leitura)
                import aulas_vista as AV
                return self._json({"aulas": AV.listar(listar_sessoes(limite=10**6), P.GRAV, P.RAIZ)})
            if u.path == "/api/aulas/detalhe":
                import aulas_vista as AV
                return self._json(AV.detalhe(q.get("arquivo", ""), listar_sessoes(limite=10**6), P.GRAV, P.RAIZ))
            if u.path == "/api/pecas":
                return self._json({"pecas": listar_pecas()})
            if u.path == "/api/planos":
                return self._json({"planos": PL.listar(), "ativo": plano_publico(), "carimbo": carimbo_planos()})
            if u.path == "/api/professor/status":
                return self._json(professor_status())
            if u.path == "/api/professor/aguardar":
                return self._json(professor_aguardar(q.get("ate", "fim_sessao"), float(q.get("timeout", 900)),
                                                     q.get("desde"), q.get("respostas", "1") != "0"))
            if u.path == "/api/conversa":               # long-poll da página: mensagens novas depois de `desde`
                r = E.conversa.esperar(int(q.get("desde") or 0), float(q.get("espera") or 0))
                import midi_io
                r["teclas"] = {_nome_tecla(k): v for k, v in sorted(midi_io.TECLAS_RESPOSTA.items())}
                r["teclas_ativas"] = not _ex_usa_teclas_resposta()
                return self._json(r)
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
                if E.fase in FASES_RODADA:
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
                    _partitura_na_tela()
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
                if E.fase in FASES_RODADA:
                    return self._json({"erro": "já está tocando"}, 409)
                if E.fase == "ouvindo":
                    return self._json({"erro": "O exemplo ainda está tocando: espere acabar (ou clique em Parar).",
                                       "aguarde": True}, 409)
                if par.get("via") in ("tecla", "piano") and aula_gravando() and not E.plano and E.ex.get("_plano_etapa"):
                    # na tela, o último exercício de um plano que já terminou: um Lá0 a mais não recomeça sozinho
                    return self._json({"erro": "Aguarde o próximo exercício do professor. (Para repetir este por "
                                               "conta própria, clique em Tocar.)", "aguarde": True}, 409)
                if E.plano and E.ex.get("_plano_etapa") != [E.plano["def"]["id"], E.plano["i"]]:
                    return self._json({"erro": "a partitura na tela não é a da etapa atual do plano — gere a "
                                               "partitura da etapa (N) antes de tocar"}, 409)
                if E.ex.get("_tocada") and E.ex.get("conduta") in CONDUTA_SEM_OUVIR:
                    return self._json({"erro": f"{E.ex['conduta'].replace('_', ' ')}: uma tentativa só nesta "
                                               "partitura — o resultado que saiu é o que vale"}, 409)
                click = par.get("click") or E.cfg.get("click_padrao", "som")
                if click == "nenhum":
                    click = "visual"
                with E.lock:                      # daqui em diante a rodada é deste pedido: um 2º pedido é recusado
                    if E.fase in FASES_RODADA:
                        return self._json({"erro": "já está tocando"}, 409)
                    antes = E.fase, E.resultado
                    E.parar, E.resultado, E.prog, E.grade = False, None, None, None
                    E.descartar, E.rodada_perf0, E.rodada_seq0 = False, time.perf_counter(), E.hub.seq
                    preparo = PREPARO_S if par.get("via") == "piano" else 0      # Lá0: a mão está na ponta do teclado
                    E.preparo_ate = time.monotonic() + preparo
                    E.fase = "preparo" if preparo else _fase_inicial()
                if preparo:
                    threading.Thread(target=_preparar_e_executar, args=(click,), daemon=True).start()
                    return self._json({"ok": True, "preparo_s": preparo})
                try:
                    _comecar_rodada()
                except BaseException:                   # não começou: a página volta a aceitar o Espaço
                    with E.lock:
                        E.fase, E.resultado = antes
                    raise
                threading.Thread(target=_executar, args=(click,), daemon=True).start()
                return self._json({"ok": True})
            if u.path == "/api/professor/abrir":
                out, ocupado = professor_abrir(par)
                if ocupado:
                    return self._json({"erro": ocupado}, 409)
                return self._json(out)
            if u.path == "/api/plano/iniciar":
                if E.fase in FASES_RODADA:
                    return self._json({"erro": "espere a rodada terminar"}, 409)
                if E.plano:
                    return self._json({"erro": "já há um plano em andamento (termine ou abandone)"}, 409)
                iniciar_plano(par.get("id", ""))
                E.ex, E.fase, E.resultado = None, "ocioso", None
                return self._json({"plano": plano_publico()})
            if u.path == "/api/plano/abandonar":
                if E.fase in FASES_RODADA:
                    return self._json({"erro": "espere a rodada terminar"}, 409)
                if not E.plano:
                    return self._json({"erro": "nenhum plano em andamento"}, 409)
                fim = salvar_plano(completa=False)
                E.ex, E.fase, E.resultado = None, "ocioso", None
                _evento_fim_plano(fim)
                return self._json({"plano_fim": fim})
            if u.path == "/api/aula":
                aula = par.get("aula") or None
                if aula and not PL.aula_ok(aula):
                    return self._json({"erro": f"aula precisa ser {PL.FORMATO_AULA}"}, 400)
                E.aula = aula
                if E.plano and not E.plano["def"].get("aula"):
                    E.plano["aula"] = aula
                return self._json({"ok": True, "aula": aula})
            if u.path == "/api/sessao/aula":
                return self._json(marcar_aula(par.get("arquivo", ""), par.get("aula")))
            if u.path == "/api/ouvir":
                if E.ex is None:
                    return self._json({"erro": "gere uma partitura primeiro"}, 409)
                if E.fase in FASES_RODADA or E.fase == "ouvindo":
                    return self._json({"erro": "espere terminar"}, 409)
                if E.modo == "teoria":
                    return self._json({"erro": "na teoria não tem Ouvir (seria ouvir a resposta)"}, 409)
                if E.ex.get("conduta") in CONDUTA_SEM_OUVIR:
                    return self._json({"erro": E.ex["conduta"].replace("_", " ") + ": sem Ouvir "
                                               "(conduta-exercicios.md: quando o professor mede, não se ensaia)"}, 409)
                if E.ex.get("fonte"):
                    E.ouvidos.add(_chave_fonte(E.ex["fonte"]))
                with E.lock:
                    E.parar = False
                    E.fase_antes = E.fase
                    E.fase = "ouvindo"
                threading.Thread(target=_ouvir, args=(par.get("click") or E.cfg.get("click_padrao", "som"),),
                                 daemon=True).start()
                return self._json({"ok": True})
            if u.path == "/api/ouvir_gravacao":
                if E.fase in FASES_RODADA or E.fase == "ouvindo":
                    return self._json({"erro": "espere a rodada (ou o Ouvir) terminar"}, 409)
                t = E.hub.terminal_ativo()
                if t:
                    return self._json({"erro": f"um comando de terminal está usando o piano ({t['comando']})"}, 409)
                click = par.get("click") or E.cfg.get("click_padrao", "som")
                evs, cliques, t_ini, info = ouvir_gravacao_inicio(par.get("arquivo", ""), click)
                with E.lock:
                    E.parar = False
                    E.fase_antes = E.fase
                    E.fase = "ouvindo"
                threading.Thread(target=_ouvir_gravacao, args=(evs, cliques, t_ini, click, par.get("arquivo", "")),
                                 daemon=True).start()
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
                minimo = A.minimo_aula_s(E.cfg)
                decorrido = E.hub.aula.t()
                motivo = None
                if decorrido < minimo:
                    if not par.get("forcar"):
                        return self._json({"erro": A.texto_trava(decorrido, minimo), "trava": True,
                                           "decorrido_s": round(decorrido, 1), "minimo_s": minimo,
                                           "faltam_s": round(minimo - decorrido, 1)}, 409)
                    if not str(par.get("motivo") or "").strip():
                        return self._json({"erro": "encerrar antes do mínimo exige --motivo (o que o aluno pediu)",
                                           "trava": True}, 400)
                    motivo = (f"encerrada antes do mínimo ({decorrido / 60:.1f} de {minimo / 60:.0f} min): "
                              f"{par['motivo'].strip()}")
                r = E.hub.encerrar_aula("encerrada", motivo)
                print(f"■ Aula encerrada: {r['arquivo']}", flush=True)
                return self._json(dict(r, ok=True))
            if u.path == "/api/professor/dizer":
                if par.get("limpar_lembretes"):
                    E.conversa.limpar_lembretes()
                    if not par.get("texto"):
                        return self._json({"ok": True})
                m = E.conversa.professor(par.get("texto"), par.get("tipo") or "fala", par.get("detalhe"),
                                         bool(par.get("pergunta")))
                return self._json({"ok": True, "mensagem": m, "fase": E.fase,
                                   "log": _log_conversa()})
            if u.path == "/api/conversa/responder":
                m = E.conversa.aluno(par.get("resposta"), par.get("texto"), par.get("via") or "botao")
                return self._json({"ok": True, "mensagem": m})
            if u.path == "/api/aula/marca":
                info = {k: v for k, v in par.items() if k in ("rotulo", "origem", "arquivo", "aprovado", "comando")}
                tipo = par.get("tipo")
                if tipo not in ("exercicio_inicio", "exercicio_fim", "registro", "nota_professor"):
                    return self._json({"erro": "tipo de marca desconhecido"}, 400)
                return self._json({"ok": True, "marca": E.hub.marcar(tipo, **info)})
            if u.path == "/api/terminal/abrir":
                if not E.conectar():
                    return self._json({"erro": E.erro_piano}, 503)
                if E.fase in FASES_RODADA:
                    return self._json({"erro": "a página está no meio de uma rodada; espere terminar (ou clique Parar)"},
                                      409)
                t = E.hub.terminal_ativo()
                if t:
                    return self._json({"erro": f"outro comando de terminal já está usando o piano ({t['comando']})"},
                                      409)
                t = E.hub.abrir_terminal(str(par.get("comando") or "?")[:200])
                return self._json({"cliente": t["id"], "seq": E.hub.seq, "perf": time.perf_counter(),
                                   "piano": E.ent.nome, "aula": E.hub.aula.arquivo if E.hub.aula else None,
                                   "aula_data": aula_gravando()})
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
                E.sim_proxima = {k: par[k] for k in ("erradas", "jitter_ms", "bpm_real", "semente", "assinc_me_ms", "faltando", "duracoes",
                                                     "teoria", "notas", "pausa_s")
                                 if k in par}
                return self._json({"ok": True})
            if u.path == "/api/sessao/fim":
                if E.fase in FASES_RODADA:
                    return self._json({"erro": "espere a rodada terminar"}, 409)
                return self._json(fechar_sessao())
            if u.path == "/api/sair":
                out = fechar_sessao() if E.fase not in FASES_RODADA else {}
                if E.plano and E.fase not in FASES_RODADA:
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


def _porta_sumiu():
    """True se a porta que a página abriu não aparece mais na lista do Windows (cabo/piano desligado)."""
    if E.simular or E.ent is None:
        return False
    try:
        from midi_io import listar_portas
        entradas, _saidas = listar_portas()
        return E.ent.nome not in entradas
    except Exception:
        return False


def sinal_piano():
    """Uma linha para o professor perceber página sem piano antes de culpar o aluno."""
    hhmm = lambda t: time.strftime("%H:%M", time.localtime(t))       # noqa: E731
    ult = E.hub.ultimo_evento
    if E.ent is None:
        return {"ok": False, "texto": "piano: sem porta aberta" + (f" ({E.erro_piano})" if E.erro_piano else "")}
    if _porta_sumiu():
        desde = ult or E.porta_desde
        return {"ok": False, "texto": f"piano: sem sinal desde {hhmm(desde)} — a porta '{E.ent.nome}' sumiu "
                                      "(cabo/piano desligado?): Encerrar a página e abrir de novo"}
    if ult is None:
        return {"ok": False, "texto": f"piano: sem sinal desde {hhmm(E.porta_desde)} (porta aberta, nenhuma nota "
                                      "recebida — confira se o piano está ligado e se não há outra página aberta)"}
    return {"ok": True, "texto": f"piano: ok · última nota {hhmm(ult)}"}


def _aula_status():
    a = E.hub.aula
    t = E.hub.terminal_ativo()
    u = A.ultima_aula() if a is None else None
    st_a = None
    if a is not None:
        st_a = a.status()
        minimo = A.minimo_aula_s(E.cfg)
        st_a.update(minimo_s=minimo, faltam_s=round(max(0.0, minimo - st_a["decorrido_s"]), 1))
    return {"ativa": a is not None, "aula": st_a, "terminal": t["comando"] if t else None,
            "ultima": u.relative_to(P.RAIZ).as_posix() if u else None, "piano_sinal": sinal_piano(),
            "data_aula": aula_gravando()}


def _salvou(rel, dados):
    if E is not None:
        E.hub.ao_salvar(rel, dados)


class PaginaJaAberta(RuntimeError):
    def __init__(self, url):
        super().__init__(f"já existe uma página aberta em {url}/")
        self.url = url


class ServidorPagina(ThreadingHTTPServer):
    """No Windows, o SO_REUSEADDR que o HTTPServer liga deixa abrir uma porta que JÁ é de outro programa (aulas 3 a
    5: um do WSL na 8765): a página abria, mas quem respondia no endereço era o outro, e os comandos diziam "não está
    aberta". Lá a porta é pedida com exclusividade: ocupada = erro, e `_abrir_porta` tenta a seguinte."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _abrir_porta(porta, tentativas=10):
    """Servidor na 1ª porta livre a partir de `porta` (o .servidor.json diz qual foi)."""
    for p in range(porta, porta + tentativas):
        try:
            return ServidorPagina(("127.0.0.1", p), Handler)
        except OSError:
            continue
    raise SystemExit(f"Não achei porta livre ({porta}–{porta + tentativas - 1}).")


def criar_servidor(cfg, porta=8765, simular=False):
    """Cria o estado e o servidor (sem servir). Devolve (srv, url).
    Com outra página viva (a do .servidor.json responde), não cria nada e não toca no piano: PaginaJaAberta.
    Estado apontando para processo morto: segue normal (o .servidor.json é reescrito)."""
    global E
    outro = A.servidor_url()
    if outro:
        raise PaginaJaAberta(outro)
    E = Estado(cfg, simular)
    for r in A.recuperar_interrompidas():
        print(f"Aula que tinha ficado aberta foi fechada como INTERROMPIDA: {r}")
    E.conectar()
    if _salvou not in P.AO_SALVAR:
        P.AO_SALVAR.append(_salvou)
    if aula_gravando not in P.AULA_DE:          # rodadas/terminal: só com aula gravando (sem ela, como antes)
        P.AULA_DE.append(aula_gravando)
    srv = _abrir_porta(porta)
    threading.Thread(target=_ler_indices, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    gravar_json(A.estado_servidor(), {"porta": srv.server_address[1], "pid": os.getpid(), "simulado": simular},
                indent=None, final="\n")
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
    for lista, fn in ((P.AO_SALVAR, _salvou), (P.AULA_DE, aula_gravando)):
        try:
            lista.remove(fn)
        except ValueError:
            pass


def validar_plano_para_abrir(ident):
    """`web --aula --plano`: a mesma validação do `professor abrir`, ANTES de abrir a página (inválido = nem abre)."""
    try:
        d = PL.carregar(str(ident))
    except ValueError as e:
        raise SystemExit(f"✗ {e} — a página não foi aberta")
    erros = PL.validar(d, lambda q: novo_exercicio(q, random.Random(0)))
    if erros:
        raise SystemExit("✗ plano inválido: " + "; ".join(erros) + " — a página não foi aberta")
    return d


AVISO_A_FRIO = "🧊 Teste a frio em seguida: não toque no piano"
AVISO_NEUTRO = "Aguarde o professor"


def aviso_inicial():
    """Aviso que a página mostra enquanto carrega (antes de desenhar o plano), se foi aberta com `--plano` e o
    aluno ainda não começou: a frio = "não toque"; outra conduta = neutro."""
    a = getattr(E, "aviso_inicial", None) if E else None
    if not a or not E.plano or E.plano["def"]["id"] != a["plano"] or not E.plano.get("espera_aluno"):
        return None
    return a


def _imprimir_aberto(r):
    pl = r["plano"]
    for a in r.get("avisos") or []:
        print(f"⚠ {a}")
    print(f"✓ Plano aberto na página: {pl['titulo']} ({len(pl['etapas'])} etapa(s)) — 1ª partitura: {r['exercicio']}")
    print(f"  aula {r.get('aula') or '-'} · habilidade {r.get('habilidade') or '-'}"
          + (f" · degrau {r['degrau']}" if r.get("degrau") else ""))
    print("  O aluno aperta Espaço para começar. Depois: ./piano professor aguardar")


def usar_pagina_aberta(url, aula=False, abrir=True, plano=None, comentario=None):
    """`./piano web` com outra página viva: não abre a 2ª nem toca no piano. Com --aula, liga a gravação na
    existente (o mesmo que ./piano aula iniciar); com --plano, abre o plano nela (o mesmo que ./piano professor
    abrir, com as mesmas recusas: rodada em andamento, terminal usando o piano, outro plano). Devolve 0 (sucesso)
    ou 1 (o plano foi recusado)."""
    print(f"Já existe uma página aberta em {url}/ — ela segura o piano. Não abri outra.")
    codigo = 0
    if plano:                                     # antes da gravação: recusado = nada muda na página
        corpo = {"plano": plano, **({"comentario": comentario} if comentario else {})}
        r = A._req(url + "/api/professor/abrir", corpo, timeout=60)
        if r.get("erro"):
            print(f"✗ O plano não foi aberto: {r['erro']}")
            print(f"Endereço: {url}/")
            return 1
        _imprimir_aberto(r)
    if aula:
        r = A._req(url + "/api/aula/iniciar", {"origem": "./piano web --aula (página já aberta)"})
        if r.get("erro"):
            print(f"✗ A gravação da aula não começou: {r['erro']}")
        elif r.get("ja_estava"):
            print(f"A aula já estava gravando nela: {r['aula']['arquivo']}")
        else:
            print(f"● Gravando a aula na página existente: {r['aula']['arquivo']}")
    if abrir:
        import webbrowser
        webbrowser.open(url + "/")
    print(f"Endereço: {url}/")
    return codigo


def preparar(cfg, porta=8765, simular=False, aula=False, plano=None, comentario=None):
    """Cria o servidor e deixa tudo pronto ANTES de servir a 1ª requisição: gravação da aula e, com `plano`, o
    plano já aberto na 1ª partitura — a página nunca aparece "vazia" gravando (aula 4: notas nesse intervalo
    invalidaram os testes a frio). Devolve (srv, url) ou levanta PaginaJaAberta."""
    if plano:
        validar_plano_para_abrir(plano)              # inválido: a página nem abre
    srv, url = criar_servidor(cfg, porta, simular)
    print(f"Página de exercícios em {url}  (só nesta máquina)")
    print(f"Piano: {E.ent.nome if E.ent else '— ' + str(E.erro_piano)}")
    if aula:
        if E.ent:
            E.hub.iniciar_aula(E.ent.nome, origem="./piano web --aula" + (f" --plano {plano}" if plano else ""))
            print(f"● Gravando a aula: {E.hub.aula.arquivo}")
        else:
            print("✗ Sem piano: a gravação da aula não começou.")
    if plano:
        try:
            r, ocupado = professor_abrir({"plano": plano, **({"comentario": comentario} if comentario else {})})
        except Exception:
            encerrar_servidor(srv)
            raise
        if ocupado:                                   # página nova: não acontece; por garantia, não serve pela metade
            encerrar_servidor(srv)
            raise SystemExit(f"✗ O plano não foi aberto: {ocupado}")
        primeira = E.plano["def"]["etapas"][0]
        E.aviso_inicial = {"plano": E.plano["def"]["id"], "conduta": primeira.get("conduta"),
                           "texto": AVISO_A_FRIO if primeira.get("conduta") == "a_frio" else AVISO_NEUTRO}
        _imprimir_aberto(r)
    return srv, url


def servir(cfg, porta=8765, abrir=True, simular=False, aula=False, plano=None, comentario=None):
    try:
        srv, url = preparar(cfg, porta, simular, aula, plano, comentario)
    except PaginaJaAberta as e:
        if plano:
            validar_plano_para_abrir(plano)
        return usar_pagina_aberta(e.url, aula=aula, abrir=abrir, plano=plano, comentario=comentario)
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
