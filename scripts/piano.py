# -*- coding: utf-8 -*-
"""Tutor de piano — linha de comando. Use pelo atalho ../piano (ele escolhe o Python certo).

Comandos com MIDI (Python do Windows/Anaconda): portas, calibrar, capturar, notas, ritmo,
escala, acordes, tocar, treino.
Comandos sem MIDI (qualquer Python): ver, avaliar, ultimo, resumo, ajuda.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import shlex
import statistics as st
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if __name__ == "__main__":          # aula.py/web.py fazem `import piano`: que seja este mesmo módulo (AO_SALVAR único)
    sys.modules["piano"] = sys.modules[__name__]

from avaliador import analise_livre, avaliar, relatorio_texto, texto_analise_livre  # noqa: E402
from arquivos import gravar_json, gravar_texto  # noqa: E402
from exercicios import (NIVEIS_RITMO, carregar_habilidades, carregar_peca, construir_acordes,  # noqa: E402
                        construir_escala, construir_leitura, construir_ritmo, gerar_leitura, gerar_ritmo)
from notacao import clave_para, cor, figuras_por_compasso, grade_ritmo, partitura, pauta, teclado  # noqa: E402
from teoria import (eh_tecla_preta, ler_nota, nome_pt, sem_acento, soletrar,  # noqa: E402
                    tempos_por_compasso, unidade_clique)

RAIZ = Path(os.path.abspath(__file__)).parent.parent
GRAV = RAIZ / "gravacoes"
CONFIG = RAIZ / "config.json"
CONFIG_PADRAO = {
    "python_windows": r"C:\Users\felp\AppData\Local\anaconda3\python.exe",
    "porta_entrada": "Digital Piano",
    "porta_saida": "Digital Piano",
    "click_padrao": "som",
    "contagem_padrao": 1,
    "latencia_ms": {"som": 0, "piano": 0, "visual": 0},
    "silencio_s": 3.0,
    "memoria": True,          # métricas no banco memoria.db (historico, perfil-erros, aulas)
    "resumo_aula": True,      # resumo automático no ./piano aula encerrar
    "busca": True,            # índice local para ./piano buscar
}
LIMPA = "\033[2J\033[H"
AO_SALVAR: list = []      # ganchos fn(rel, dados) chamados a cada gravação salva (gravação da aula: scripts/aula.py)
AULA_DE: list = []        # ganchos fn() -> "aula N - AAAAMMDD" | None: a aula a que a gravação pertence (página / terminal
                          # pela página; regra em web.aula_atual). Só preenche se a gravação não trouxer "aula".


def carregar_config() -> dict:
    cfg = dict(CONFIG_PADRAO)
    if CONFIG.exists():
        cfg.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    return cfg


def salvar_config(cfg: dict):
    gravar_json(CONFIG, cfg, indent=2, final="\n")


def slug(txt: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", sem_acento(txt or "").lower()).strip("-")[:48] or "captura"


# ----------------------------------------------------------------- gravação
def salvar_mid(eventos, caminho: Path, bpm: float | None, t_base: float | None = None):
    try:
        import mido  # type: ignore
    except ImportError:
        return False
    mid = mido.MidiFile(type=0, ticks_per_beat=480)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tempo = mido.bpm2tempo(bpm or 120)
    tr.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    evs = sorted((e for e in eventos if e.get("canal") != 9), key=lambda e: e["t"])
    if not evs:
        return False
    t_base = evs[0]["t"] if t_base is None else t_base
    ultimo = 0
    for e in evs:
        abs_t = int(round(mido.second2tick(e["t"] - t_base, 480, tempo)))
        dt = max(0, abs_t - ultimo)
        ultimo = abs_t
        if e["tipo"] == "on":
            tr.append(mido.Message("note_on", note=e["nota"], velocity=e["vel"], time=dt))
        elif e["tipo"] == "off":
            tr.append(mido.Message("note_off", note=e["nota"], velocity=0, time=dt))
        elif e["tipo"] == "cc":
            tr.append(mido.Message("control_change", control=e["cc"], value=e["valor"], time=dt))
    mid.save(str(caminho))
    return True


def salvar_gravacao(dados: dict, rotulo: str, eventos=None, bpm=None) -> Path:
    agora = datetime.now()
    pasta = GRAV / agora.strftime("%Y-%m-%d")
    pasta.mkdir(parents=True, exist_ok=True)
    base = pasta / f"{agora:%H%M%S}_{slug(rotulo)}"
    k = 2
    while base.with_suffix(".json").exists():          # duas gravações no mesmo segundo
        base = pasta / f"{agora:%H%M%S}_{slug(rotulo)}-{k}"
        k += 1
    dados = dict(versao=1, quando=agora.isoformat(timespec="seconds"), comando=" ".join(sys.argv[1:]), **dados)
    if "aula" not in dados:
        for fn in list(AULA_DE):
            try:
                a = fn()
            except Exception as e:                      # a gravação não pode se perder por isso; só avisa
                print(f"(não consegui saber a aula gravando — {type(e).__name__}: {e}; a gravação fica sem aula)",
                      file=sys.stderr, flush=True)
                a = None
            if a:
                dados["aula"] = a
                break
    gravar_json(base.with_suffix(".json"), dados)
    if eventos:
        salvar_mid(eventos, base.with_suffix(".mid"), bpm)
    rel = base.with_suffix(".json").relative_to(RAIZ).as_posix()
    gravar_texto(GRAV / "ultimo.txt", rel + "\n")
    for fn in list(AO_SALVAR):
        try:
            fn(rel, dados)
        except Exception as e:                          # gravação já salva; o gancho (marca na aula) falhou: avisa
            print(f"(gravação salva em {rel}, mas a marca na gravação da aula falhou — {type(e).__name__}: {e})",
                  file=sys.stderr, flush=True)
    return base.with_suffix(".json")


# ----------------------------------------------------------------- captura com metrônomo
def abrir_entrada(cfg):
    """Piano para os comandos de terminal. Se a página (./piano web) está aberta, ela é quem segura o piano:
    os eventos vêm dela (EntradaRemota) e o que for tocado entra também na gravação da aula."""
    from midi_io import Entrada, SemPiano, configurar_tecla_comando
    import aula as A
    configurar_tecla_comando(cfg)
    url = A.servidor_url()
    if url:
        try:
            ent = A.EntradaRemota(url, " ".join(sys.argv[1:]))
            nota = "gravando a aula" if ent.aula else "sem gravação de aula ativa"
            print(cor(f"  (piano pela página aberta — {nota})", "cinza"))
            return ent
        except A.Ocupado as e:
            sys.exit(f"✗ {e}")
        except SemPiano as e:
            print(cor(f"  (a página está aberta mas sem piano: {e} — tentando abrir o piano direto; "
                      "isto NÃO entra na gravação da aula)", "amarelo"))
    try:
        return Entrada(cfg.get("porta_entrada"))
    except SemPiano as e:
        sys.exit(f"✗ {e}")


def latencia_s(cfg, modo):
    return (cfg.get("latencia_ms", {}).get(modo, 0) or 0) / 1000.0


def capturar_exercicio(ent, ex, clique, bpm, contagem, so_contagem, cfg, silencio=3.0, rotulo_b=None,
                       extra=None, parar=None, ao_iniciar=None):
    """Toca a contagem/metrônomo e grava. Devolve (eventos, grade|None)."""
    from midi_io import Agenda, desenhar_batida, enter_pressionado
    spb = 60.0 / bpm
    comp = ex["compasso"]
    bpc = tempos_por_compasso(comp)
    uc = unidade_clique(comp)
    anac = ex.get("anacruse", 0.0) or 0.0
    dur_b = ex["duracao_b"]
    total = len(ex["notas"])
    ent.zerar()
    if clique.modo == "nenhum":
        print(f"  Sem clique do script: ligue o seu metrônomo em ♩={bpm:g} e comece quando quiser.")
        print(f"  (a gravação termina após {silencio:g} s de silêncio ou com [Enter])")
        t_ini = ent.agora()
        while True:
            time.sleep(0.05)
            ult, agora = ent.ultimo_ataque(), ent.agora()
            print(f"\r   notas: {ent.n_ataques()}/{total}   ", end="", flush=True)
            if enter_pressionado():
                break
            if ult is not None and agora - ult > silencio:
                break
            if ult is None and agora - t_ini > 180:
                break
        print()
        return ent.copiar_eventos(), None

    n_cont = contagem * bpc + ((bpc - anac) % bpc if anac else 0.0)
    t_zero = time.perf_counter() + 0.4 + n_cont * spb
    por_comp = max(1, int(round(bpc / uc)))
    acoes = []
    fim_click = 0.0 if so_contagem else dur_b
    b = -n_cont
    while b < fim_click - 1e-9:
        pos = (b - anac) % bpc
        forte = abs(pos) < 1e-6 or abs(pos - bpc) < 1e-6
        k = int(round(pos / uc)) % por_comp

        def acao(b=b, forte=forte, k=k):
            clique.bater(forte)
            if b < 0:
                rot = "contagem…"
            else:
                rot = rotulo_b(b) if rotulo_b else ""
                rot = f"{rot}  c.{int((b - anac) // bpc) + 1}  notas {ent.n_ataques()}/{total}"
            print(desenhar_batida(k, por_comp, rot), end="", flush=True)

        acoes.append((t_zero + b * spb, acao))
        b += uc
    for bx, fn in extra or []:
        acoes.append((t_zero + bx * spb, fn))
    ag = Agenda(acoes)
    ag.start()
    grade = {"t0": t_zero - ent.t0, "spb": spb, "latencia_s": latencia_s(cfg, clique.modo),
             "contagem_b": n_cont, "clique": clique.modo, "so_contagem": bool(so_contagem)}
    if ao_iniciar:
        ao_iniciar(grade)
    while True:
        time.sleep(0.03)
        agora = ent.agora()
        b_atual = (agora - grade["t0"]) / spb
        if enter_pressionado() or (parar and parar()):
            break
        ult = ent.ultimo_ataque()
        if b_atual > dur_b + 0.5 * bpc and (ult is None or agora - ult > max(1.0, 1.5 * spb)):
            break
        if b_atual > dur_b + 4 * bpc:
            break
    ag.parar()
    print()
    return ent.copiar_eventos(), grade


def mostrar_exercicio(ex, curto=False):
    print(cor(f"\n══ {ex['titulo']} ══", "negrito"))
    for a in ex.get("avisos", []):
        print(cor(f"  aviso: {a}", "amarelo"))
    for linha in ex.get("texto", []):
        print(linha)
    if curto:
        return
    tipo = ex.get("tipo")
    if tipo == "ritmo":
        print(grade_ritmo(ex["notas"], ex["compasso"]))
        print("\n".join(figuras_por_compasso(ex["notas"], ex["compasso"])))
        return
    for mao in ("MD", "ME", None):
        ns = [n for n in ex["notas"] if n.get("mao") == mao and n["p"] is not None]
        if not ns:
            continue
        clave = clave_para([n["p"] for n in ns])
        nome_clave = {"sol": "clave de Sol", "fa": "clave de Fá", "dupla": "pauta dupla"}[clave]
        print(f"\n  {mao or ''} — {nome_clave} · {ex['compasso']}")
        print(partitura([n for n in ex["notas"] if n.get("mao") == mao], ex["compasso"], clave,
                        ex.get("anacruse", 0.0)))
    if tipo in ("escala", "tecnica") and ex.get("params"):
        for mao in ("MD", "ME"):
            ns = [n for n in ex["notas"] if n.get("mao") == mao]
            if not ns or not any(n.get("dedo") for n in ns):
                continue
            subida = []
            for n in ns:
                if subida and n["p"] < subida[-1]["p"]:
                    break
                subida.append(n)
            marcas = {n["p"]: str(n["dedo"]) for n in subida if n.get("dedo")}
            lo, hi = min(marcas), max(marcas)
            print(f"\n  {mao} — dedilhado no teclado (subida):")
            print(teclado(lo - 2, hi + 2, marcas))


def criterios_do_terminal(base, texto, ex=None, tirados=None):
    """`--criterios '{"…": …}'`: vence os do exercício; `null` tira um critério (também o padrão do avaliador)."""
    from avaliador import mesclar_criterios
    try:
        extra = json.loads(texto)
    except ValueError as e:
        raise SystemExit(f"--criterios não é JSON válido: {e}")
    if tirados is None:
        tirados = list((ex or {}).get("criterios_tirados") or [])
    try:
        crit = mesclar_criterios(base, extra, tirados=tirados)
    except ValueError as e:
        raise SystemExit(f"--criterios: {e}")
    if ex is not None and tirados:
        ex["criterios_tirados"] = tirados
    return crit


def resolver_click(args, cfg):
    return args.click or cfg.get("click_padrao", "som")


def rodar_exercicio(ex, args, cfg, rotulo=None):
    """Loop de tentativas de um exercício com notas definidas."""
    from midi_io import Clique, ler_linha
    if getattr(args, "criterios", None):
        ex["criterios"] = criterios_do_terminal(ex.get("criterios"), args.criterios, ex)
    if getattr(args, "habilidade", None):
        ex["habilidade"] = args.habilidade
    mostrar_exercicio(ex, curto=getattr(args, "curto", False))
    ent = abrir_entrada(cfg)
    modo = resolver_click(args, cfg)
    clique = Clique(modo, cfg.get("porta_saida"))
    contagem = args.contagem if args.contagem is not None else cfg.get("contagem_padrao", 1)
    print(f"\n  Piano: {ent.nome} · clique: {clique.modo} · contagem: {contagem} compasso(s) · ♩={ex['bpm']:g}")
    resultados = []
    tentativa = 0
    try:
        while True:
            tentativa += 1
            if not args.ja:
                r = ler_linha(f"\n  Tentativa {tentativa}. Mãos no teclado. [Enter] começa · [s] sai: ")
                if r is not None and r.strip().lower() in ("s", "sair", "q", "n"):
                    break
            eventos, grade = capturar_exercicio(ent, ex, clique, float(ex["bpm"]), contagem, args.so_contagem, cfg,
                                                silencio=args.silencio or cfg.get("silencio_s", 3.0))
            if not any(e["tipo"] == "on" for e in eventos):
                print("  (nenhuma nota recebida)")
                if args.ja or args.uma_vez:
                    break
                continue
            av = avaliar(ex, eventos, grade)
            print()
            print(relatorio_texto(av, f"{ex['titulo']} — tentativa {tentativa}"))
            caminho = salvar_gravacao({"tipo": ex.get("tipo"), "habilidade": ex.get("habilidade"),
                                       "parte": getattr(args, "parte", None), "tentativa": tentativa,
                                       "porta": ent.nome, "exercicio": ex, "grade": grade, "eventos": eventos,
                                       "avaliacao": av}, rotulo or ex["titulo"], eventos, ex["bpm"])
            print(cor(f"  salvo: {caminho.relative_to(RAIZ).as_posix()}", "cinza"))
            resultados.append(av)
            if args.uma_vez:
                break
            r = ler_linha("\n  [Enter] de novo · [s] sair: ")
            if r is None or r.strip().lower() in ("s", "sair", "q", "n"):
                break
    except KeyboardInterrupt:
        print("\n  interrompido.")
    finally:
        ent.fechar()
        clique.fechar()
    return resultados


# ----------------------------------------------------------------- comandos MIDI
def cmd_portas(args, cfg):
    from midi_io import escolher_porta, listar_portas
    ins, outs = listar_portas()
    i_sel = escolher_porta(ins, cfg.get("porta_entrada"))
    o_sel = escolher_porta(outs, cfg.get("porta_saida"))
    print("Portas MIDI de ENTRADA (piano → computador):")
    for i, n in enumerate(ins):
        print(f"  [{i}] {n}" + ("   ← usada pelo tutor" if i == i_sel else ""))
    if not ins:
        print("  (nenhuma — o piano está ligado e com o cabo USB conectado?)")
    print("Portas MIDI de SAÍDA (computador → piano/sintetizador):")
    for i, n in enumerate(outs):
        print(f"  [{i}] {n}" + ("   ← usada p/ clique no piano / modo eco" if i == o_sel else ""))
    if args.teste and ins:
        ent = abrir_entrada(cfg)
        print(f"\nTeste: toque algumas notas nos próximos {args.teste:g} s…")
        fim = time.time() + args.teste
        while time.time() < fim:
            ev = ent.proxima_nota(timeout=max(0.05, fim - time.time()))
            if ev and ev.get("tipo") == "on":
                print(f"  {nome_pt(ev['nota']):<6} (MIDI {ev['nota']}, velocity {ev['vel']})")
            elif ev and ev.get("tipo") == "enter":
                break
        ent.fechar()


def cmd_calibrar(args, cfg):
    from midi_io import Clique, ler_linha
    modo = resolver_click(args, cfg)
    if modo == "nenhum":
        sys.exit("Calibração precisa do clique do script (--click som|piano|visual).")
    ex = construir_ritmo(" | ".join(["x/q x/q x/q x/q"] * 4), "4/4", args.bpm, titulo="Calibração")
    ent = abrir_entrada(cfg)
    clique = Clique(modo, cfg.get("porta_saida"))
    print(f"Calibração do clique '{clique.modo}' a ♩={args.bpm:g}.")
    print("Depois de 1 compasso de contagem, toque UMA tecla junto com cada clique por 4 compassos.")
    print("Tente coincidir exatamente com o som (não antecipe, não espere).")
    if not args.ja:
        ler_linha("[Enter] começa: ")
    cfg_tmp = dict(cfg, latencia_ms={})
    eventos, grade = capturar_exercicio(ent, ex, clique, args.bpm, 1, False, cfg_tmp)
    ent.fechar()
    clique.fechar()
    ons = sorted(e["t"] for e in eventos if e["tipo"] == "on")
    spb = grade["spb"]
    offs = []
    for k in range(4, 16):           # ignora o 1º compasso (adaptação)
        tb = grade["t0"] + k * spb
        perto = [t for t in ons if abs(t - tb) < 0.35 * spb]
        if perto:
            offs.append((min(perto, key=lambda t: abs(t - tb)) - tb) * 1000)
    if len(offs) < 8:
        sys.exit(f"Poucos toques reconhecidos ({len(offs)}). Repita: ./piano calibrar --click {clique.modo}")
    lat = st.median(offs)
    disp = st.pstdev(offs)
    print(f"Atraso mediano: {lat:+.0f} ms (variação {disp:.0f} ms, {len(offs)} toques).")
    if lat < -60 or lat > 250:
        print("Valor estranho. Repita a calibração com atenção ao clique.")
        return
    cfg.setdefault("latencia_ms", {})[clique.modo] = int(round(lat))
    salvar_config(cfg)
    print(f"Salvo em config.json: latencia_ms.{clique.modo} = {int(round(lat))}")


def cmd_capturar(args, cfg):
    """Captura livre (tocar uma peça inteira, improvisar, gravar o 'antes/depois')."""
    from midi_io import Clique, ler_linha
    ent = abrir_entrada(cfg)
    modo = resolver_click(args, cfg) if args.bpm else "nenhum"
    clique = Clique(modo, cfg.get("porta_saida"))
    print(f"Captura livre · piano: {ent.nome} · clique: {clique.modo}" + (f" · ♩={args.bpm:g}" if args.bpm else ""))
    if not args.ja:
        ler_linha("[Enter] começa (a gravação termina com [Enter] ou após silêncio): ")
    segs = args.segundos or 3600
    if args.bpm and clique.modo != "nenhum":
        bpc = tempos_por_compasso(args.compasso)
        n_b = int(segs * args.bpm / 60)
        ex = {"compasso": args.compasso, "anacruse": 0, "duracao_b": n_b, "notas": [], "titulo": "captura"}
        contagem = args.contagem if args.contagem is not None else cfg.get("contagem_padrao", 1)
        eventos, grade = _capturar_livre_com_clique(ent, ex, clique, args, cfg, contagem, bpc)
    else:
        eventos, grade = _capturar_livre(ent, args, cfg, segs), None
    ent.fechar()
    clique.fechar()
    if grade is not None:
        grade["bpc"] = tempos_por_compasso(args.compasso)
    res = analise_livre(eventos, grade, args.subdivisao)
    print(texto_analise_livre(res))
    caminho = salvar_gravacao({"tipo": "livre", "habilidade": args.habilidade, "nome": args.nome, "porta": ent.nome,
                               "grade": grade, "bpm": args.bpm, "eventos": eventos, "analise": res},
                              args.nome or "livre", eventos, args.bpm)
    print(f"salvo: {caminho.relative_to(RAIZ).as_posix()} (+ .mid)")


def _capturar_livre(ent, args, cfg, segs):
    from midi_io import enter_pressionado
    ent.zerar()
    sil = args.silencio or max(4.0, cfg.get("silencio_s", 3.0))
    t_ini = ent.agora()
    print(f"Gravando… (máx {segs:g} s; para com [Enter] ou {sil:g} s de silêncio)")
    while True:
        time.sleep(0.05)
        agora, ult = ent.agora(), ent.ultimo_ataque()
        print(f"\r   notas: {ent.n_ataques()}   {agora - t_ini:5.1f} s ", end="", flush=True)
        if enter_pressionado() or agora - t_ini > segs:
            break
        if ult is not None and agora - ult > sil:
            break
    print()
    return ent.copiar_eventos()


def _capturar_livre_com_clique(ent, ex, clique, args, cfg, contagem, bpc):
    from midi_io import Agenda, desenhar_batida, enter_pressionado
    spb = 60.0 / args.bpm
    uc = unidade_clique(args.compasso)
    por = max(1, int(round(bpc / uc)))
    ent.zerar()
    t_zero = time.perf_counter() + 0.4 + contagem * bpc * spb
    acoes, b = [], -contagem * bpc
    while b < ex["duracao_b"]:
        k = int(round((b % bpc) / uc)) % por

        def acao(b=b, k=k):
            clique.bater(k == 0)
            print(desenhar_batida(k, por, "contagem…" if b < 0 else f"c.{int(b // bpc) + 1}  notas {ent.n_ataques()}"),
                  end="", flush=True)

        acoes.append((t_zero + b * spb, acao))
        b += uc
    ag = Agenda(acoes)
    ag.start()
    sil = args.silencio or max(4.0, cfg.get("silencio_s", 3.0))
    while ag.is_alive():
        time.sleep(0.05)
        ult = ent.ultimo_ataque()
        if enter_pressionado() or (ult is not None and ent.agora() - ult > sil):
            break
    ag.parar()
    print()
    return ent.copiar_eventos(), {"t0": t_zero - ent.t0, "spb": spb, "latencia_s": latencia_s(cfg, clique.modo),
                                  "clique": clique.modo}


# ----------------------------------------------------------------- leitura de notas
FAIXAS = {
    "sol-basica": ("sol", "C4", "G5"),
    "sol-ampla": ("sol", "A3", "C6"),
    "fa-basica": ("fa", "F2", "C4"),
    "fa-ampla": ("fa", "C2", "E4"),
    "central": ("dupla", "F3", "G4"),
    "dupla-basica": ("dupla", "F2", "G5"),
    "dupla-ampla": ("dupla", "C2", "C6"),
}


def _candidatos(de, ate, acidentes):
    out = []
    for m in range(de, ate + 1):
        if eh_tecla_preta(m):
            if acidentes:
                out += [soletrar(m), soletrar(m, bemol=True)]
        else:
            out.append(soletrar(m))
    return out


def cmd_notas(args, cfg):
    from midi_io import ler_linha
    clave, de, ate = FAIXAS.get(args.faixa, (None, None, None)) if args.faixa else (None, None, None)
    clave = args.clave or clave or "sol"
    de = ler_nota(args.de).midi if args.de else (ler_nota(de).midi if de else {"sol": 60, "fa": 41, "dupla": 41}[clave])
    ate = ler_nota(args.ate).midi if args.ate else (ler_nota(ate).midi if ate else {"sol": 79, "fa": 60, "dupla": 79}[clave])
    cands = _candidatos(de, ate, args.acidentes)
    foco = [ler_nota(x).midi for x in args.foco.split(",")] if args.foco else []
    rng = random.Random(args.semente)
    crit = {"acerto_min_pct": 90, "tempo_medio_max_s": 3.0}
    if args.criterios:
        crit = criterios_do_terminal(crit, args.criterios)
    ent = abrir_entrada(cfg)
    modo = args.modo
    titulo = {"pauta": "Leitura de notas na pauta", "nome": "Achar a tecla pelo nome", "tecla": "Achar a tecla marcada",
              "sequencia": "Leitura de sequências"}[modo]
    print(cor(f"\n══ {titulo} — {nome_pt(de)} a {nome_pt(ate)} — {args.n} questões ══", "negrito"))
    print("  Toque a resposta no piano. [Enter] encerra antes.")
    if not args.ja:
        r = ler_linha("  [Enter] começa · [s] sai: ")
        if r is not None and r.strip().lower() in ("s", "sair"):
            ent.fechar()
            return
    respostas, revisar = [], []
    anterior = None
    q = 0
    parar = False
    t_sessao = time.perf_counter()
    while q < args.n and not parar:
        q += 1
        # sorteio: notas erradas voltam depois de 2-3 questões; foco tem peso maior
        alvo_seq = None
        if revisar and revisar[0][0] <= q:
            alvo_seq = [revisar.pop(0)[1]]
        k = args.seq if modo == "sequencia" else 1
        if not alvo_seq:
            alvo_seq = []
            for _ in range(k):
                pesos = [4.0 if c.midi in foco else 1.0 for c in cands]
                for _t in range(20):
                    c = rng.choices(cands, pesos)[0]
                    if anterior is None or c.midi != anterior.midi:
                        break
                alvo_seq.append(c)
                anterior = c
        acertos = sum(r["certo"] for r in respostas)
        if not args.sem_limpar:
            print(LIMPA, end="")
        print(cor(f"{titulo} — questão {q}/{args.n} — acertos {acertos}/{len(respostas)}", "negrito"))
        clave_q = clave
        if modo in ("pauta", "sequencia"):
            if clave == "dupla":
                print(pauta(alvo_seq, "dupla", largura=6 if k == 1 else 5))
            else:
                print(pauta(alvo_seq, clave, largura=6 if k == 1 else 5))
            print("\n  Toque " + ("a nota." if k == 1 else f"as {k} notas, na ordem."))
        elif modo == "nome":
            nome = alvo_seq[0].pt(args.com_oitava)
            print(f"\n  Toque: {cor(nome, 'azul')}" + ("" if args.com_oitava else "  (qualquer oitava)"))
        elif modo == "tecla":
            print(teclado(de, ate, {alvo_seq[0].midi: "▲"}))
            print("\n  Toque a tecla marcada com ▲.")
        for idx, alvo in enumerate(alvo_seq):
            ent.limpar_fila()
            t_show = time.perf_counter()
            ev = ent.proxima_nota(timeout=args.limite)
            if ev and ev.get("tipo") == "enter":
                parar = True
                break
            tempo = None if ev is None else (ev["t"] + ent.t0 - t_show)
            tocada = None if ev is None else ev["nota"]
            if modo == "nome" and not args.com_oitava:
                certo = tocada is not None and tocada % 12 == alvo.midi % 12
            else:
                certo = tocada == alvo.midi
            oit_errada = (not certo and tocada is not None and tocada % 12 == alvo.midi % 12)
            respostas.append({"alvo": alvo.pt(), "alvo_midi": alvo.midi, "clave": clave_q, "tocada": nome_pt(tocada),
                              "certo": certo, "tempo_s": round(tempo, 2) if tempo is not None else None,
                              "oitava_errada": oit_errada})
            if certo:
                print(cor(f"  ✓ {alvo.pt()}  ({tempo:.1f} s)", "verde"))
            else:
                if tocada is None:
                    print(cor(f"  ✗ sem resposta — era {alvo.pt()}", "vermelho"))
                elif oit_errada:
                    print(cor(f"  ✗ nota certa ({alvo.pt(False)}), oitava errada: você tocou {nome_pt(tocada)}, era {alvo.pt()}", "amarelo"))
                else:
                    print(cor(f"  ✗ você tocou {nome_pt(tocada)} — era {alvo.pt()}", "vermelho"))
                revisar.append((q + rng.randint(2, 3), alvo))
                revisar.sort(key=lambda x: x[0])
                if not args.sem_correcao:
                    print(teclado(min(de, alvo.midi) - 2, max(ate, alvo.midi) + 2, {alvo.midi: "▲"}))
                    print(f"  Toque {alvo.pt()} para seguir…")
                    for _ in range(6):
                        ev2 = ent.proxima_nota(timeout=20)
                        if ev2 is None or ev2.get("tipo") == "enter" or ev2["nota"] == alvo.midi:
                            if ev2 and ev2.get("tipo") == "enter":
                                parar = True
                            break
                    if parar:
                        break
            if not args.sem_limpar and (not certo or idx == len(alvo_seq) - 1):
                time.sleep(0.6 if certo else 0.3)
    ent.fechar()
    _resumo_notas(respostas, args, crit, titulo, de, ate, clave, time.perf_counter() - t_sessao)


def _resumo_notas(respostas, args, crit, titulo, de, ate, clave, duracao):
    if not respostas:
        print("Nenhuma resposta registrada.")
        return
    n = len(respostas)
    ac = sum(r["certo"] for r in respostas)
    tempos = [r["tempo_s"] for r in respostas if r["certo"] and r["tempo_s"] is not None]
    erros = {}
    for r in respostas:
        if not r["certo"]:
            erros[r["alvo"]] = erros.get(r["alvo"], 0) + 1
    lentas = sorted((r for r in respostas if r["certo"] and r["tempo_s"]), key=lambda r: -r["tempo_s"])[:4]
    res = {"acertos": ac, "total": n, "acerto_pct": round(100 * ac / n, 1),
           "tempo_medio_s": round(st.mean(tempos), 2) if tempos else None,
           "tempo_mediano_s": round(st.median(tempos), 2) if tempos else None,
           "erros_por_nota": erros, "mais_lentas": [f"{r['alvo']} ({r['tempo_s']} s)" for r in lentas],
           "oitava_errada": sum(r["oitava_errada"] for r in respostas), "duracao_s": round(duracao)}
    checks = {}
    if "acerto_min_pct" in crit:
        checks["acerto_min_pct"] = {"valor": res["acerto_pct"], "alvo": crit["acerto_min_pct"],
                                    "ok": res["acerto_pct"] >= crit["acerto_min_pct"], "desc": f"acertos ≥ {crit['acerto_min_pct']}%"}
    if "tempo_medio_max_s" in crit:
        v = res["tempo_medio_s"]
        checks["tempo_medio_max_s"] = {"valor": v, "alvo": crit["tempo_medio_max_s"],
                                       "ok": v is not None and v <= crit["tempo_medio_max_s"],
                                       "desc": f"tempo médio ≤ {crit['tempo_medio_max_s']} s"}
    res["criterios"] = checks
    res["aprovado"] = all(c["ok"] for c in checks.values()) and n >= min(args.n, 10)
    print(cor(f"\n══ Resultado — {titulo} ══", "negrito"))
    print(f"  Acertos: {ac}/{n} ({res['acerto_pct']}%) · tempo médio {res['tempo_medio_s']} s · mediano {res['tempo_mediano_s']} s")
    if erros:
        print("  Errou: " + ", ".join(f"{k} ×{v}" for k, v in sorted(erros.items(), key=lambda x: -x[1])))
    if lentas:
        print("  Mais lentas: " + ", ".join(res["mais_lentas"]))
    print("  Critérios: " + " · ".join(f"{'✓' if c['ok'] else '✗'} {c['desc']} [{c['valor']}]" for c in checks.values()))
    print(f"  RESULTADO: {'APROVADO ✓' if res['aprovado'] else 'ainda não ✗'}")
    caminho = salvar_gravacao({"tipo": "notas", "habilidade": args.habilidade, "modo": args.modo, "clave": clave,
                               "faixa": [nome_pt(de), nome_pt(ate)], "acidentes": args.acidentes,
                               "resumo": res, "respostas": respostas}, f"notas-{args.modo}-{clave}")
    print(cor(f"  salvo: {caminho.relative_to(RAIZ).as_posix()}", "cinza"))


# ----------------------------------------------------------------- teoria no piano
def cmd_teoria(args, cfg):
    """Perguntas de teoria respondidas tocando (a mesma correção da página: teoria_quiz.Sessao)."""
    import teoria_quiz as Q
    from midi_io import ler_linha
    rng = random.Random(args.semente)
    lista = lambda v: [x.strip() for x in (v or "").split(",") if x.strip()]  # noqa: E731
    tipos = lista(args.tipos) or ["passo"]
    ruins = [t for t in tipos if t not in Q.TIPOS]
    if ruins:
        sys.exit(f"✗ tipo desconhecido: {', '.join(ruins)} (use {', '.join(Q.TIPOS)})")
    perguntas = Q.gerar(tipos, args.n, rng, raizes=lista(args.raizes) or None,
                        qualidades=lista(args.qualidades) or ("M", "m"), fundamental=not args.invertida)
    crit = dict(Q.CRITERIOS_PADRAO)
    if args.habilidade:
        item = carregar_habilidades().get(args.habilidade) or {}
        crit.update({k: v for k, v in (item.get("criterios") or {}).items() if k in crit})
    tirados = []
    if args.criterios:
        crit = criterios_do_terminal(crit, args.criterios, tirados=tirados)
    ent = abrir_entrada(cfg)
    print(cor(f"\n══ Teoria no piano — {args.n} perguntas ══", "negrito"))
    print("  Leia a pergunta e responda TOCANDO. Errou: a pergunta fica até acertar. [Enter] encerra.")
    if not args.ja:
        r = ler_linha("  [Enter] começa · [s] sai: ")
        if r is not None and r.strip().lower() in ("s", "sair"):
            ent.fechar()
            return
    ent.limpar_fila()
    s = Q.Sessao(perguntas, crit, inicio=ent.agora(), tirados=tirados)
    eventos, mostrada, t_ini = [], -1, time.perf_counter()
    while not s.fim:
        if mostrada != s.idx:
            mostrada = s.idx
            per = s.atual
            if not args.sem_limpar:
                print(LIMPA, end="")
            print(cor(f"Teoria — pergunta {s.idx + 1}/{len(perguntas)}", "negrito"))
            print("\n  " + cor(per["texto"], "azul"))
            if per["mostrar"] and not args.curto:
                print(teclado(min(per["mostrar"]) - 7, max(per["mostrar"]) + 9, {m: "●" for m in per["mostrar"]}))
        ev = ent.proxima_nota(timeout=0.05)
        if ev and ev.get("tipo") == "enter":
            break
        if ev and ev.get("tipo") == "on":
            eventos.append(ev)
            r = s.receber(ev["t"], ev["nota"])
        else:
            r = s.tick(ent.agora())
        if r and r["evento"] == "certo":
            print(cor(f"  ✓ {r.get('tocado')}", "verde"))
            if not args.sem_limpar:
                time.sleep(0.7)
        elif r:
            print(cor(f"  ✗ {r['motivo']}", "vermelho"))
            print("  Tente de novo…")
    ent.fechar()
    res = s.resultado()
    print(cor("\n══ Resultado — teoria no piano ══", "negrito"))
    print(f"  Certas de primeira: {res['certas']}/{res['total']} ({res['acerto_pct']}%) · "
          f"tempo médio para responder {res['tempo_medio_s']} s")
    for o in res["observacoes"]:
        print(f"  · {o}")
    print("  Critérios: " + " · ".join(f"{'✓' if c['ok'] else '✗'} {c['desc']} [{c['valor']}]"
                                       for c in res["criterios"].values()))
    print(f"  RESULTADO: {'APROVADO ✓' if res['aprovado'] else 'ainda não ✗'}")
    ex = {"titulo": "Teoria no piano", "tipo": "teoria", "perguntas": perguntas, "criterios": crit,
          "params": {"tipos": tipos, "n": args.n}}
    caminho = salvar_gravacao({"tipo": "teoria", "habilidade": args.habilidade, "porta": ent.nome, "exercicio": ex,
                               "eventos": eventos, "respostas": s.marcas, "avaliacao": res,
                               "duracao_s": round(time.perf_counter() - t_ini)}, "teoria")
    print(cor(f"  salvo: {caminho.relative_to(RAIZ).as_posix()}", "cinza"))


# ----------------------------------------------------------------- ritmo
SIMB = {"perfeito": "✓", "bom": "+", "ok": "~", "fora": "x"}


def cmd_ritmo(args, cfg):
    from midi_io import Clique, ler_linha
    modo_click = resolver_click(args, cfg)
    if modo_click == "nenhum":
        print("(ritmo precisa de referência: usando clique visual)")
        modo_click = "visual"
    rng = random.Random(args.semente)
    ent = abrir_entrada(cfg)
    clique = Clique(modo_click, cfg.get("porta_saida"))
    crit = {"faltas_max": 0, "extras_max": 0, "pct_bom_min": 85, "duracao_min_pct": 85}
    tirados = []
    if args.criterios:
        crit = criterios_do_terminal(crit, args.criterios, tirados=tirados)
    contagem = args.contagem if args.contagem is not None else cfg.get("contagem_padrao", 1)
    nome_nivel = NIVEIS_RITMO.get(args.nivel, ("", []))[0]
    print(cor(f"\n══ Leitura rítmica — nível {args.nivel}: {nome_nivel} — ♩={args.bpm:g} — modo {args.modo} ══", "negrito"))
    print("  Toque QUALQUER tecla no ritmo (uma nota por ataque). Legenda: ✓ ±40 ms · + ±80 · ~ ±120 · x fora · F faltou · ! extra")
    if args.modo == "eco":
        print("  Modo eco: o padrão toca primeiro (ouça); depois você repete no(s) compasso(s) seguinte(s).")
    rodadas = []
    r = 0
    padrao = comp = None
    try:
        while r < args.rodadas:
            r += 1
            if padrao is None or not getattr(args, "_repetir", False):
                if args.padrao:
                    padrao, comp = args.padrao, args.compasso or "4/4"
                else:
                    padrao, comp = gerar_ritmo(args.nivel, args.compasso, args.compassos, rng)
            args._repetir = False
            ex = construir_ritmo(padrao, comp, args.bpm, nivel=args.nivel)
            if args.habilidade:
                ex["habilidade"] = args.habilidade
            ex["criterios"] = crit
            if tirados:
                ex["criterios_tirados"] = tirados
            print(cor(f"\n── Rodada {r}/{args.rodadas} · {comp} ──", "negrito"))
            if args.modo == "ler" or args.mostrar:
                print(grade_ritmo(ex["notas"], comp))
                print("\n".join(figuras_por_compasso(ex["notas"], comp)))
            else:
                print("  (padrão escondido — escute)")
            if not args.ja:
                x = ler_linha("  [Enter] começa · [s] sai: ")
                if x is not None and x.strip().lower() in ("s", "sair"):
                    break
            extra, rotulo = None, None
            ex_av = ex
            L = ex["duracao_b"]
            if args.modo == "eco":
                ex_av = dict(ex, notas=[dict(n, b=n["b"] + L) for n in ex["notas"]], duracao_b=2 * L)
                extra = [(n["b"], (lambda: clique.toc())) for n in ex["notas"]]

                def rotulo(b, L=L):
                    return "OUÇA" if b < L else "SUA VEZ"
            eventos, grade = capturar_exercicio(ent, ex_av, clique, args.bpm, contagem, args.so_contagem, cfg,
                                                rotulo_b=rotulo, extra=extra)
            if args.modo == "eco":
                eventos = [e for e in eventos if e["t"] >= grade["t0"] + (L - 0.5) * grade["spb"]]
            av = avaliar(ex_av, eventos, grade)
            marcas = {}
            for d, n in zip(av["detalhe"], ex_av["notas"]):
                marcas[round(n["b"], 4)] = "F" if d["status"] == "faltou" else SIMB.get(d.get("classe"), "?")
            extras_b = [e["b"] for e in av["extras"] if "b" in e]
            print(grade_ritmo(ex_av["notas"], comp, marcas=marcas, extras_b=extras_b,
                              deslocamento=L if args.modo == "eco" else 0.0))
            devs = [d.get("vs_metronomo_ms", d.get("desvio_ms")) for d in av["detalhe"]]
            print("  desvios (ms, + = atrasado): " + " ".join("F" if v is None else f"{v:+.0f}" for v in devs))
            rt = av.get("ritmo", {})
            print(f"  {rt.get('perfeito', 0)} perfeito · {rt.get('bom', 0)} bom · {rt.get('ok', 0)} ok · {rt.get('fora', 0)} fora · "
                  f"{av['notas']['faltando']} faltou · {av['notas']['extras']} extra · desvio médio {av['tempo']['desvio_medio_ms']} ms"
                  f" → {'✓ passou' if av['aprovado'] else '✗ de novo'}")
            caminho = salvar_gravacao({"tipo": "ritmo", "habilidade": ex.get("habilidade"), "nivel": args.nivel,
                                       "modo_ritmo": args.modo, "porta": ent.nome, "exercicio": ex_av, "grade": grade,
                                       "eventos": eventos, "avaliacao": av}, f"ritmo-n{args.nivel}", eventos, args.bpm)
            rodadas.append({"padrao": padrao, "compasso": comp, "arquivo": caminho.relative_to(RAIZ).as_posix(),
                            "aprovado": av["aprovado"], "pct_bom": rt.get("pct_bom"),
                            "desvio_medio_ms": av["tempo"]["desvio_medio_ms"],
                            "tendencia_ms": av["tempo"].get("tendencia_vs_metronomo_ms"),
                            "faltas": av["notas"]["faltando"], "extras": av["notas"]["extras"]})
            if not args.ja and r < args.rodadas:
                x = ler_linha("  [Enter] próximo · [r] repetir este · [s] sair: ")
                if x is None:
                    continue
                if x.strip().lower() in ("s", "sair"):
                    break
                if x.strip().lower() == "r":
                    args._repetir = True
                    args.rodadas += 1
    finally:
        ent.fechar()
        clique.fechar()
    if rodadas:
        ok = sum(x["aprovado"] for x in rodadas)
        dm = [x["desvio_medio_ms"] for x in rodadas if x["desvio_medio_ms"] is not None]
        tend = [x["tendencia_ms"] for x in rodadas if x["tendencia_ms"] is not None]
        res = {"rodadas": len(rodadas), "aprovadas": ok, "pct_aprovadas": round(100 * ok / len(rodadas)),
               "desvio_medio_ms": round(st.mean(dm), 1) if dm else None,
               "tendencia_ms": round(st.mean(tend), 1) if tend else None,
               "faltas": sum(x["faltas"] for x in rodadas), "extras": sum(x["extras"] for x in rodadas)}
        res["aprovado"] = res["pct_aprovadas"] >= 80 and len(rodadas) >= min(args.rodadas, 4)
        print(cor(f"\n══ Sessão de ritmo: {ok}/{len(rodadas)} rodadas aprovadas · desvio médio {res['desvio_medio_ms']} ms"
                  f" · tendência {res['tendencia_ms']} ms → {'APROVADO ✓' if res['aprovado'] else 'ainda não ✗'} ══", "negrito"))
        caminho = salvar_gravacao({"tipo": "ritmo-sessao", "habilidade": args.habilidade, "nivel": args.nivel,
                                   "modo_ritmo": args.modo, "bpm": args.bpm, "resumo": res, "rodadas": rodadas},
                                  f"ritmo-sessao-n{args.nivel}")
        print(cor(f"  salvo: {caminho.relative_to(RAIZ).as_posix()}", "cinza"))


# ----------------------------------------------------------------- leitura à primeira vista
def cmd_leitura(args, cfg):
    """Partitura curta (notas + ritmo) na tela; toca com metrônomo; avalia notas E tempo."""
    from midi_io import Clique, ler_linha
    clave, de, ate = FAIXAS.get(args.faixa, ("sol", "C4", "G4"))
    de, ate = ler_nota(args.de or de).midi, ler_nota(args.ate or ate).midi
    modo_click = resolver_click(args, cfg)
    if modo_click == "nenhum":
        print("(leitura com ritmo precisa do clique do script: usando clique visual)")
        modo_click = "visual"
    rng = random.Random(args.semente)
    crit = {"erros_max": 0, "faltas_max": 0, "extras_max": 0, "pct_bom_min": 85, "duracao_min_pct": 85}
    tirados = []
    if args.criterios:
        crit = criterios_do_terminal(crit, args.criterios, tirados=tirados)
    ent = abrir_entrada(cfg)
    clique = Clique(modo_click, cfg.get("porta_saida"))
    contagem = args.contagem if args.contagem is not None else cfg.get("contagem_padrao", 1)
    print(cor(f"\n══ Leitura à primeira vista — {nome_pt(de)} a {nome_pt(ate)} — ritmo nível {args.nivel}"
              f" ({NIVEIS_RITMO[args.nivel][0]}) — ♩={args.bpm:g} ══", "negrito"))
    print("  Leia a partitura, ouça a contagem e toque as notas no tempo. Vale a nota certa E o momento certo.")
    print("  Legenda do resultado: ✓ ±40 ms · + ±80 · ~ ±120 · x fora do tempo · ✗ nota errada · F faltou")
    rodadas, r, linha, comp = [], 0, None, None
    repetir = False
    try:
        while r < args.rodadas:
            r += 1
            if not repetir:
                if args.partitura:
                    linha, comp = args.partitura, args.compasso or "4/4"
                else:
                    linha, comp = gerar_leitura(args.nivel, de, ate, args.compasso, args.compassos, args.saltos, rng,
                                                args.acidentes)
            repetir = False
            ex = construir_leitura(linha, comp, args.bpm, mao="MD" if de >= 57 else "ME", nivel=args.nivel,
                                   armadura=gerar_leitura.ultima_armadura if not args.partitura else "C")
            ex["criterios"] = dict(crit)
            if tirados:
                ex["criterios_tirados"] = tirados
            if args.habilidade:
                ex["habilidade"] = args.habilidade
            if not args.sem_limpar:
                print(LIMPA, end="")
            print(cor(f"── Rodada {r}/{args.rodadas} · {comp} · ♩={args.bpm:g} ──", "negrito"))
            print(partitura(ex["notas"], comp, clave if clave != "dupla" else None))
            if not args.ja:
                x = ler_linha("\n  [Enter] começa a contagem · [s] sai: ")
                if x is not None and x.strip().lower() in ("s", "sair"):
                    break
            eventos, grade = capturar_exercicio(ent, ex, clique, args.bpm, contagem, args.so_contagem, cfg)
            av = avaliar(ex, eventos, grade)
            marcas = {}
            for d, n in zip(av["detalhe"], ex["notas"]):
                marcas[round(n["b"], 4)] = ("F" if d["status"] == "faltou" else "✗" if d["status"] == "errada"
                                            else SIMB.get(d.get("classe"), "?"))
            print(partitura(ex["notas"], comp, clave if clave != "dupla" else None, marcas=marcas))
            n = av["notas"]
            rt = av.get("ritmo", {})
            print(f"  Notas: {n['corretas']}/{n['esperadas']} certas · {n['erradas']} erradas · {n['faltando']} faltaram"
                  f" · {n['extras']} a mais  |  Tempo: {rt.get('pct_bom', 0)}% a ±80 ms do clique, desvio médio"
                  f" {av['tempo']['desvio_medio_ms']} ms → {'✓ PASSOU' if av['aprovado'] else '✗ de novo'}")
            for o in av["observacoes"][:3]:
                print(f"   - {o}")
            caminho = salvar_gravacao({"tipo": "leitura", "habilidade": ex.get("habilidade"), "nivel": args.nivel,
                                       "porta": ent.nome, "exercicio": ex, "grade": grade, "eventos": eventos,
                                       "avaliacao": av}, f"leitura-n{args.nivel}", eventos, args.bpm)
            rodadas.append({"partitura": linha, "compasso": comp, "arquivo": caminho.relative_to(RAIZ).as_posix(),
                            "aprovado": av["aprovado"], "notas_certas": n["corretas"], "notas_total": n["esperadas"],
                            "erros": n["erradas"] + n["faltando"] + n["extras"], "pct_bom": rt.get("pct_bom"),
                            "desvio_medio_ms": av["tempo"]["desvio_medio_ms"]})
            if not args.ja and r < args.rodadas:
                x = ler_linha("  [Enter] próxima · [r] repetir esta · [s] sair: ")
                if x is not None and x.strip().lower() in ("s", "sair"):
                    break
                if x is not None and x.strip().lower() == "r":
                    repetir = True
                    args.rodadas += 1
    finally:
        ent.fechar()
        clique.fechar()
    if rodadas:
        ok = sum(x["aprovado"] for x in rodadas)
        tot = sum(x["notas_total"] for x in rodadas)
        certas = sum(x["notas_certas"] for x in rodadas)
        dm = [x["desvio_medio_ms"] for x in rodadas if x["desvio_medio_ms"] is not None]
        res = {"rodadas": len(rodadas), "aprovadas": ok, "pct_aprovadas": round(100 * ok / len(rodadas)),
               "pct_notas_certas": round(100 * certas / tot, 1) if tot else None,
               "desvio_medio_ms": round(st.mean(dm), 1) if dm else None}
        res["aprovado"] = res["pct_aprovadas"] >= 80 and len(rodadas) >= min(args.rodadas, 4)
        print(cor(f"\n══ Sessão de leitura: {ok}/{len(rodadas)} rodadas aprovadas · {res['pct_notas_certas']}% notas certas"
                  f" · desvio médio {res['desvio_medio_ms']} ms → {'APROVADO ✓' if res['aprovado'] else 'ainda não ✗'} ══",
                  "negrito"))
        caminho = salvar_gravacao({"tipo": "leitura-sessao", "habilidade": args.habilidade, "nivel": args.nivel,
                                   "faixa": [nome_pt(de), nome_pt(ate)], "bpm": args.bpm, "resumo": res,
                                   "rodadas": rodadas}, f"leitura-sessao-n{args.nivel}")
        print(cor(f"  salvo: {caminho.relative_to(RAIZ).as_posix()}", "cinza"))


# ----------------------------------------------------------------- planos e sessões
def cmd_planos(args, cfg):
    import planos as PL
    import web
    itens = PL.listar()
    if not itens:
        print("Nenhum plano em planos/. Crie planos/<id>.json (formato em scripts/planos.py).")
        return
    falhas = 0
    for p in itens:
        if p.get("erro"):
            print(cor(f"⚠ {p['id']}: {p['erro']}", "vermelho"))
            falhas += 1
            continue
        est = ("✓ já aprovado" if p["aprovado_alguma_vez"] else f"✗ {p['execucoes']}× sem aprovar" if p["execucoes"]
               else "novo")
        print(cor(f"\n{p['id']}  —  {p['titulo']}  [{est}]", "negrito"))
        print(f"  aula {p['aula'] or '-'} · habilidade {p.get('habilidade') or '-'} · etapas: {' → '.join(p['etapas'])}")
        for a in p["aceite"]:
            print(f"  · {a}")
        if p["ultima"]:
            print(f"  última: {p['ultima']['quando']} {'aprovada' if p['ultima']['aprovado'] else 'não aprovada'}"
                  f" ({p['ultima']['status']}) {p['ultima']['arquivo']}")
        if args.validar:
            d = PL.carregar(p["id"])
            erros = PL.validar(d, lambda par: web.novo_exercicio(par, random.Random(0)))
            for e in erros:
                print(cor(f"  ✗ {e}", "vermelho"))
            for a in PL.avisos(d):
                print(cor(f"  ⚠ {a}", "amarelo"))
            falhas += bool(erros)
            if not erros:
                print(cor("  ✓ válido", "verde"))
    if args.validar and falhas:
        sys.exit(1)


def cmd_sessao(args, cfg):
    """Marca a aula e/ou o comentário do professor numa gravação (sessão ou rodada)."""
    import planos as PL
    caminho = (RAIZ / args.arquivo.strip()).resolve()
    if GRAV.resolve() not in caminho.parents or not caminho.is_file():
        sys.exit("Arquivo precisa estar em gravacoes/.")
    d = json.loads(caminho.read_text(encoding="utf-8"))
    if args.aula is not None:
        if args.aula and not PL.aula_ok(args.aula):
            sys.exit(f"--aula precisa ser {PL.FORMATO_AULA}, ex.: \"aula 2 - 20261214\" (ou \"\" para tirar)")
        d["aula"] = args.aula or None
    if args.comentario is not None:
        d["comentario_professor"] = args.comentario or None
    gravar_json(caminho, d)
    print(f"ok: aula={d.get('aula')} · comentário={'sim' if d.get('comentario_professor') else 'não'}")


# ----------------------------------------------------------------- catálogo de músicas
def cmd_catalogo(args, cfg):
    import musicas as MU
    if getattr(args, "notas", False) or getattr(args, "compassos", None):
        if not args.mostrar:
            raise SystemExit("--notas/--compassos vão com --mostrar <id>")
        try:
            r = MU.notas_por_compasso(args.mostrar, args.voz.split(",") if args.voz else ("MD", "ME"), args.compassos)
        except ValueError as e:
            raise SystemExit(f"catalogo: {e}")
        print(MU.texto_notas_por_compasso(r))
        return
    if args.mostrar:
        m = MU.carregar_musica(args.mostrar)
        t = m["tonalidade"]
        print(cor(f"\n{m['titulo']}  [{m['id']}] — {m['nivel']}", "negrito"))
        print(f"  {t['nome']} (armadura {t['armadura']}, {t['acidentes_armadura']} acidente(s); {t['pct_na_escala']}% das notas na escala)"
              f" · ♩={m['bpm']:g} · {m['compasso']} · {m['analise']['n_compassos']} compassos · ~{m['duracao_s'] // 60}:{m['duracao_s'] % 60:02d}")
        if m.get("partitura_pdf"):
            print(f"  partitura: {m['partitura_pdf']}")
        print(f"  limpeza: {m['ajustes']}")
        print(f"  {'trecho':8} {'voz':8} {'notas':>5} {'extensão':13} {'pretas':>6} {'polif':>5} {'n/tempo':>7} {'dif':>4}  figuras")
        for tr in m["analise"]["trechos"]:
            for voz in (args.voz.split(",") if args.voz else ("melodia", "baixo", "MD", "ME")):
                s_ = tr.get(voz)
                if not s_:
                    continue
                ext = f"{nome_pt(s_['de'])}–{nome_pt(s_['ate'])}"
                print(f"  {tr['compassos']:8} {voz:8} {s_['notas']:5} {ext:13} {s_['teclas_pretas']:6} {s_['polifonia_max']:5}"
                      f" {s_['notas_por_tempo']:7} {s_['dificuldade']:4}  {', '.join(s_['figuras'])}")
        return
    base = Path(args.pasta).expanduser().resolve() if args.pasta else MU.MIDI_DIR
    if not base.is_dir():
        print(f"Pasta de músicas não encontrada: {base}")
        return
    itens = MU.atualizar_catalogo(base)
    if not itens:
        print(f"Nenhum MIDI em {base}.")
        return
    print(cor(f"\nCatálogo: {len(itens)} peça(s) de {base} → catalogo/catalogo.json", "negrito"))
    nivel = None
    for m in itens:
        if args.nivel and MU.nivel_da_pasta(args.nivel) != m["nivel"]:
            continue
        if m["nivel"] != nivel:
            nivel = m["nivel"]
            print(cor(f"\n  ── {nivel} ──", "negrito"))
        mel = m["melodia"] or {}
        faceis = m["trechos_faceis_melodia"]
        print(f"  {m['titulo'][:52]:52} {m['tonalidade']:14} ♩={m['bpm']:<5g} {m['compasso']:5} {m['compassos']:3} c."
              f"  mel {nome_pt(mel.get('de', 60))}–{nome_pt(mel.get('ate', 60))}"
              f"  fáceis: {', '.join(faceis[:4]) + ('…' if len(faceis) > 4 else '') if faceis else '-'}")
        print(f"      id {m['id']}")
    erros = json.loads(MU.CATALOGO.read_text(encoding="utf-8")).get("erros")
    for e in erros or []:
        print(f"  ✗ {e['arquivo']}: {e['erro']}")


# ----------------------------------------------------------------- página no navegador
def cmd_web(args, cfg):
    import web
    if (args.plano or args.comentario) and not args.aula:
        raise SystemExit("✗ --plano vai com --aula (./piano web --aula --plano <id>): a página abre gravando e já "
                         "com o plano; sem aula, use ./piano professor abrir <id>")
    if args.comentario and not args.plano:
        raise SystemExit("✗ --comentario vai com --plano")
    codigo = web.servir(cfg, porta=args.porta, abrir=not args.sem_abrir, simular=args.simular, aula=args.aula,
                        plano=args.plano, comentario=args.comentario)
    if codigo:
        sys.exit(codigo)


def cmd_aula(args, cfg):
    import aula as A
    A.cmd_aula(args, cfg)


# ----------------------------------------------------------------- memória (memoria.db)
def _memoria(cfg, args=None):
    import memoria as M
    if not cfg.get("memoria", True):
        sys.exit("✗ memória desligada em config.json (\"memoria\": false)")
    con = M.conectar(RAIZ / "memoria.db")
    st = M.sincronizar(con, RAIZ)
    return M, con, st


def cmd_memoria(args, cfg):
    M, con, st = _memoria(cfg)
    print(M.relatorio_sincronizacao(con, st))


def cmd_reconstruir(args, cfg):
    import memoria as M
    if not cfg.get("memoria", True):
        sys.exit("✗ memória desligada em config.json")
    st = M.reconstruir(RAIZ)
    con = M.conectar(RAIZ / "memoria.db")
    print(f"Banco refeito a partir de gravacoes/ (backup do anterior: {st['backup'] or 'não havia'})")
    print(M.relatorio_sincronizacao(con, st))
    if not getattr(args, "sem_indice", False):
        _reconstruir_indice(cfg)


def _reconstruir_indice(cfg):
    """O índice da busca vive no mesmo memoria.db: refaz com o Python da .venv-busca (se instalada)."""
    import subprocess
    py = RAIZ / ".venv-busca" / "bin" / "python"
    if not cfg.get("busca", True):
        print("índice da busca: desligado em config.json")
        return
    if not py.exists():
        print("índice da busca: .venv-busca não instalada (ver requirements-busca.txt)")
        return
    r = subprocess.run([str(py), str(RAIZ / "scripts" / "busca.py"), "indexar", "--raiz", str(RAIZ), "--do-zero"],
                       capture_output=True, text=True)
    print((r.stdout.strip().splitlines() or ["índice: ?"])[-1] if r.returncode == 0 else f"✗ índice: {r.stderr[-500:]}")


def cmd_historico(args, cfg):
    import consultas as C
    _, con, _ = _memoria(cfg)
    if not args.exercicio and not args.habilidade:
        sys.exit("✗ use --exercicio <parte do título> ou --habilidade <ID>")
    h = C.historico(con, exercicio=args.exercicio, habilidade=args.habilidade, n=args.n)
    print(json.dumps(h, ensure_ascii=False, indent=1) if args.json else C.texto_historico(h))


def cmd_perfil_erros(args, cfg):
    import consultas as C
    _, con, _ = _memoria(cfg)
    p = C.perfil_erros(con, args.aulas)
    print(json.dumps(p, ensure_ascii=False, indent=1) if args.json else C.texto_perfil(p))


def cmd_aulas(args, cfg):
    import consultas as C
    _, con, _ = _memoria(cfg)
    a = C.aulas(con, args.n)
    print(json.dumps(a, ensure_ascii=False, indent=1) if args.json else C.texto_aulas(a))


def cmd_resumo_aula(args, cfg):
    import resumo_aula as R
    _, con, _ = _memoria(cfg)
    try:
        r = R.gerar(con, RAIZ, aula_arquivo=args.aula, data=args.data)
    except ValueError as e:
        sys.exit(f"✗ {e}")
    print(r["texto"])
    if args.salvar:
        print(f"✓ salvo: {R.salvar(con, RAIZ, r).relative_to(RAIZ).as_posix()}")


# ----------------------------------------------------------------- comparar duas gravações
def cmd_comparar(args, cfg):
    import comparar as CP
    pa, a = _carregar(args.a)
    pb, b = _carregar(args.b)
    c = CP.comparar(a, b, pa.stem, pb.stem)
    print(json.dumps(c, ensure_ascii=False, indent=1) if args.json else CP.texto(c))


# ----------------------------------------------------------------- transcrever (criar a peça tocando)
def cmd_transcrever(args, cfg):
    import transcrever as TR
    p, dados = _carregar(args.captura)
    divisao = ler_nota(args.divisao).midi if args.divisao else 60
    try:
        peca = TR.transcrever(dados, compasso=args.compasso, grade=args.grade, divisao=divisao,
                              anacruse=args.anacruse, tom=args.tom, nome=args.nome, titulo=args.titulo)
    except ValueError as e:
        sys.exit(f"✗ {e}")
    print(TR.texto_resumo(peca))
    if args.so_mostrar:
        return
    destino = RAIZ / "exercicios" / "pecas" / f"{args.nome}.json"
    if destino.exists() and not args.forcar:
        sys.exit(f"✗ {destino.relative_to(RAIZ).as_posix()} já existe (use --forcar para substituir, ou outro --nome)")
    destino.parent.mkdir(parents=True, exist_ok=True)
    gravar_json(destino, peca, indent=2, final="\n")
    ex = carregar_peca(str(destino))
    if ex.get("avisos"):
        print(cor("  avisos do parser: " + "; ".join(ex["avisos"]), "amarelo"))
    print(f"✓ salvo: {destino.relative_to(RAIZ).as_posix()} — confira: ./piano ver {args.nome}")


# ----------------------------------------------------------------- professor → página
def _url_pagina():
    import aula as A
    url = A.servidor_url()
    if not url:
        sys.exit("✗ A página não está aberta. Abra com: ./piano web --aula   (em segundo plano; piano ligado antes)")
    return url


def _texto_status(s: dict) -> str:
    linhas = []
    pl = s.get("plano")
    if pl:
        anda = pl.get("andamento") or {}
        linhas.append(f"Plano '{pl['id']}' — {pl['titulo']}: etapa {pl['etapa']}/{pl['etapas']}"
                      + (f" ({pl['etapa_titulo']})" if pl.get("etapa_titulo") else "")
                      + (f", {pl['rodadas']} rodada(s), {pl['aprovadas']}/{pl['min_aprovadas']} aprovadas"
                         if pl.get("rodadas") is not None else "")
                      + (f", ♩ {anda['bpm']} → alvo {anda['alvo']}" if anda else "")
                      + (" · esperando o aluno começar (Espaço)" if pl.get("esperando_aluno_comecar") else "")
                      + f" · {round((pl.get('decorrido_s') or 0) / 60, 1)} min")
    elif s.get("sessao_livre"):
        z = s["sessao_livre"]
        linhas.append(f"Sessão livre ({z.get('modo')}): {z.get('aprovadas')}/{z.get('rodadas')} rodadas aprovadas")
    else:
        linhas.append("Nenhum plano em andamento.")
    fase = {"ocioso": "parada", "pronto": "partitura na tela, esperando o aluno", "contagem": "contagem",
            "preparo": "cronômetro do Lá0 (a rodada começa em até 3 s)",
            "tocando": "o aluno está tocando", "avaliando": "avaliando", "resultado": "mostrando o resultado",
            "ouvindo": "tocando o exemplo (Ouvir)", "erro": "erro na última rodada"}.get(s.get("fase"), s.get("fase"))
    linhas.append(f"Página: {fase}" + (f" — {s['exercicio']}" if s.get("exercicio") else "")
                  + (f" (♩ {s['bpm']})" if s.get("bpm") else ""))
    g = s.get("gravacao_aula") or {}
    linhas.append("Aula: " + (f"gravando ({round((g['aula'].get('decorrido_s') or 0) / 60)} min)"
                              if g.get("ativa") else "não está gravando") + (f" · marcada {s['aula']}" if s.get("aula") else "")
                  + (f" · sessões ligadas à aula {g['data_aula']}" if g.get("data_aula") else ""))
    if g.get("piano_sinal"):
        linhas.append(("" if g["piano_sinal"]["ok"] else "⚠ ") + g["piano_sinal"]["texto"])
    if s.get("terminal"):
        linhas.append(f"Terminal usando o piano: {s['terminal']}")
    cv = s.get("conversa") or {}
    if cv.get("mensagens"):
        linhas.append(f"Conversa: {cv['mensagens']} mensagem(ns)" + (" · pergunta esperando resposta"
                                                                     if cv.get("pergunta_pendente") else "")
                      + (f" · log {cv['log']}" if cv.get("log") else ""))
    if not s.get("piano"):
        linhas.append(f"Sem piano: {s.get('erro_piano') or '?'}")
    return "\n".join(linhas)


# ----------------------------------------------------------------- conduta do exercício (conduta-exercicios.md)
NOME_VIOLACAO = {"tocou_antes": "tocou {notas} nota(s) antes", "aquecido_antes": "aqueceu antes ({notas} notas, "
                 "{minutos} min)", "material_ja_visto": "material já visto ({onde})"}


def texto_conduta(c):
    """'a frio ✓' / 'a frio ✗: tocou 12 nota(s) antes' (None para ensino ou sem conduta)."""
    if not c or c.get("tipo") in (None, "ensino"):
        return None
    nome = c["tipo"].replace("_", " ")
    if c.get("respeitada"):
        return f"{nome} ✓"
    return f"{nome} ✗: " + "; ".join(NOME_VIOLACAO.get(v["tipo"], v["tipo"]).format(**v) for v in c["violacoes"])


def _texto_evento(ev: dict) -> str:
    """O mesmo relatório de ./piano ultimo, a partir do arquivo gravado (a fonte da verdade)."""
    arq = ev.get("arquivo")
    if arq and (RAIZ / arq).is_file():
        d = json.loads((RAIZ / arq).read_text(encoding="utf-8"))
        return cor(f"[{arq}] {d.get('quando')} · habilidade {d.get('habilidade') or '-'}", "cinza") + "\n" + _texto_registro(d)
    if ev.get("erro"):
        return f"Erro na rodada: {ev['erro']}"
    return (f"{ev.get('titulo')}: {'aprovado' if ev.get('aprovado') else 'não aprovado'} "
            f"({ev.get('status') or ''}, nada gravado)")


def cmd_professor(args, cfg):
    import aula as A
    if args.acao == "dizer" and args.id == "-" and args.detalhe == "-":     # a entrada só se lê uma vez
        sys.exit("✗ use `-` em só um dos dois (texto ou --detalhe); o outro vai como argumento — a entrada só pode "
                 "ser lida uma vez. Nada foi enviado.")
    url = _url_pagina()
    if args.acao == "status":
        s = A._req(url + "/api/professor/status", timeout=10)
        print(json.dumps(s, ensure_ascii=False, indent=1) if args.json else _texto_status(s))
        return
    if args.acao == "abrir":
        if args.id:
            corpo = {"plano": args.id}
        elif args.exercicio:
            try:
                corpo = {"etapa": json.loads(args.exercicio)}
            except json.JSONDecodeError as e:
                sys.exit(f"✗ --exercicio não é JSON válido: {e}")
        else:
            sys.exit("✗ diga o plano (./piano professor abrir <id>) ou --exercicio '<etapa em JSON>'")
        corpo.update({k: v for k, v in (("titulo", args.titulo), ("comentario", args.comentario),
                                        ("habilidade", args.habilidade), ("degrau", args.degrau),
                                        ("conduta", args.conduta)) if v})
        if args.substituir:
            corpo["substituir"] = True
        r = A._req(url + "/api/professor/abrir", corpo, timeout=60)
        if r.get("erro"):
            sys.exit(f"✗ {r['erro']}")
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=1))
            return
        pl = r["plano"]
        for a in r.get("avisos") or []:
            print(f"⚠ {a}")
        print(f"✓ Aberto na página: {pl['titulo']} ({len(pl['etapas'])} etapa(s)) — 1ª partitura: {r['exercicio']}")
        print(f"  aula {r.get('aula') or '-'} · habilidade {r.get('habilidade') or '-'}"
              + (f" · degrau {r['degrau']}" if r.get("degrau") else ""))
        print("  O aluno aperta Espaço para começar. Depois: ./piano professor aguardar")
        return
    if args.acao == "dizer":
        texto = sys.stdin.read() if args.id == "-" else (args.id or "")
        if args.id == "-" and not texto.strip():
            sys.exit("✗ o texto veio vazio da entrada (`-`): nada foi enviado")
        detalhe = sys.stdin.read() if args.detalhe == "-" else args.detalhe
        if args.detalhe == "-" and not detalhe.strip():
            sys.exit("✗ o detalhe veio vazio da entrada (`--detalhe -`): nada foi enviado")
        if not texto.strip() and not args.limpar_lembretes:
            sys.exit('✗ diga o texto: ./piano professor dizer "..." [--tipo teoria|dica|lembrete|feedback]')
        r = A._req(url + "/api/professor/dizer", {"texto": texto, "tipo": args.tipo, "detalhe": detalhe,
                                                   "pergunta": args.pergunta,
                                                   "limpar_lembretes": args.limpar_lembretes}, timeout=10)
        if r.get("erro"):
            sys.exit(f"✗ {r['erro']}")
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=1))
        elif r.get("mensagem"):
            m = r["mensagem"]
            print(f"✓ Na página ({m['tipo']}{', pergunta' if m.get('pergunta') else ''}) · mensagem {m['id']}"
                  + (" · o aluno está tocando: aparece sem som e ele lê ao terminar a rodada"
                     if r.get("fase") in ("preparo", "contagem", "tocando") else ""))
            if m.get("pergunta"):
                print("  Resposta: ./piano professor aguardar --ate resposta (em segundo plano)")
        else:
            print("✓ Lembretes fixos removidos.")
        return
    if args.acao == "aguardar":
        q = f"?ate={args.ate}&timeout={args.timeout}" + (f"&desde={args.desde}" if args.desde else "") \
            + ("&respostas=0" if args.sem_respostas else "")
        try:
            ev = A._req(url + "/api/professor/aguardar" + q, timeout=args.timeout + 30)
        except Exception as e:                    # página fechada no meio da espera
            sys.exit(f"✗ a página parou de responder: {e}")
        if ev.get("erro"):
            sys.exit(f"✗ {ev['erro']}")
        if args.json:
            print(json.dumps(ev, ensure_ascii=False, indent=1))
            return
        if ev["evento"] == "mensagem_aluno":
            import conversa as C
            print(cor("Mensagem do aluno na página:", "negrito"))
            print(C.texto_mensagem(ev["mensagem"]))
            print("(responda com ./piano professor dizer \"...\"; depois rode o aguardar de novo — nada se perde)")
            return
        if ev["evento"] == "timeout":
            print(f"(passaram {args.timeout:g} s e ainda não houve {args.ate.replace('_', ' de ')})")
            print(_texto_status(ev["status"]))
            return
        if ev["evento"] == "fim_sessao":
            estado = {"concluida": "terminou", "interrompida": "foi INTERROMPIDA/abandonada"}.get(ev.get("status"), ev.get("status"))
            print(cor(f"Sessão '{ev['titulo']}' {estado}: {'APROVADA ✓' if ev.get('aprovado') else 'REPROVADA ✗'}", "negrito"))
        print(_texto_evento(ev))


# ----------------------------------------------------------------- escala / acordes / peça / treino
def ex_escala(args):
    return construir_escala(tom=args.tom, modo=args.modo, tipo=args.tipo, oitavas=args.oitavas, maos=args.maos,
                            direcao=args.direcao, figura=args.figura, bpm=args.bpm, articulacao=args.articulacao,
                            art_md=args.art_md, art_me=args.art_me, dinamica=args.dinamica,
                            movimento=args.movimento, inicio=getattr(args, "inicio", 1),
                            oitava=getattr(args, "oitava", None))


def ex_acordes(args):
    return construir_acordes(tom=args.tom, modo=args.modo, tipo=args.tipo, progressao=args.progressao,
                             maos=args.maos, estilo=args.estilo, figura=args.figura, bpm=args.bpm,
                             conducao=not args.fundamental)


def ex_peca(args):
    ex = carregar_peca(args.nome, args.compassos)
    if args.bpm:
        ex["bpm"] = args.bpm
    if args.so_mao:
        ex["notas"] = [n for n in ex["notas"] if n.get("mao") == args.so_mao]
        ex["dinamicas"] = [s for s in ex["dinamicas"] if s.get("mao") in (None, args.so_mao)]
        ex["titulo"] += f" — só {args.so_mao}"
        ex.pop("equilibrio", None)
    return ex


def cmd_escala(args, cfg):
    try:
        ex = ex_escala(args)
    except ValueError as e:
        raise SystemExit(f"escala: {e}")
    rodar_exercicio(ex, args, cfg)


def cmd_acordes(args, cfg):
    rodar_exercicio(ex_acordes(args), args, cfg)


def cmd_tocar(args, cfg):
    rodar_exercicio(ex_peca(args), args, cfg)


def cmd_treino(args, cfg):
    hab = carregar_habilidades()
    item = hab.get(args.id)
    if not item:
        sys.exit(f"Habilidade '{args.id}' não está em exercicios/habilidades.json. Disponíveis: {', '.join(sorted(hab))}")
    print(cor(f"\n### Treino {args.id}: {item['nome']}", "negrito"))
    print(f"    Critério de domínio: {item.get('criterio', '-')}")
    comandos = item.get("treino") or []
    if not comandos:
        sys.exit("Esta habilidade não tem treino automático (é avaliada em aula).")
    resumo = []
    for k, c in enumerate(comandos):
        sub = construir_parser().parse_args(shlex.split(c))
        for nome in ("bpm", "click", "contagem"):
            v = getattr(args, nome)
            if v is not None and hasattr(sub, nome):
                setattr(sub, nome, v)
        for flag in ("ja", "uma_vez", "so_contagem", "curto"):
            if getattr(args, flag) and hasattr(sub, flag):
                setattr(sub, flag, True)
        sub.habilidade = args.id
        sub.parte = f"{k + 1}/{len(comandos)}"
        if item.get("criterios"):
            sub.criterios = json.dumps(item["criterios"])
        print(cor(f"\n--- Parte {k + 1}/{len(comandos)}: ./piano {c}", "azul"))
        if sub.cmd in ("escala", "acordes", "tocar"):
            ex = {"escala": ex_escala, "acordes": ex_acordes, "tocar": ex_peca}[sub.cmd](sub)
            res = rodar_exercicio(ex, sub, cfg, rotulo=f"{args.id}-{k + 1}")
            melhor = max(res, key=lambda r: (r["aprovado"], r["pontuacao"] or 0), default=None)
            resumo.append((c, melhor))
        else:
            sub.func(sub, cfg)
            resumo.append((c, None))
    print(cor(f"\n### Resumo do treino {args.id}", "negrito"))
    for c, m in resumo:
        if m is None:
            print(f"  {c}: veja o resultado acima")
        else:
            print(f"  {'✓' if m['aprovado'] else '✗'} {c} — melhor: {m['pontuacao']}/100, "
                  f"BPM {m['tempo']['bpm_real']}, desvio {m['tempo']['desvio_medio_ms']} ms")


# ----------------------------------------------------------------- sem MIDI
def cmd_ver(args, cfg):
    hab = carregar_habilidades()
    if args.alvo in hab:
        item = hab[args.alvo]
        print(f"{args.alvo}: {item['nome']}\n  área: {item.get('area')} · nível {item.get('nivel')}\n"
              f"  critério: {item.get('criterio')}")
        for c in item.get("treino", []):
            print(f"  treino: ./piano {c}")
        if item.get("pagina"):
            print("  na página (plano ou professor abrir --exercicio): " + json.dumps(item["pagina"], ensure_ascii=False))
        return
    if args.alvo.startswith(("escala", "acordes", "tocar")):
        sub = construir_parser().parse_args(shlex.split(args.alvo))
        try:
            ex = {"escala": ex_escala, "acordes": ex_acordes, "tocar": ex_peca}[sub.cmd](sub)
        except ValueError as e:
            raise SystemExit(f"{sub.cmd}: {e}")
    else:
        ns = argparse.Namespace(nome=args.alvo, compassos=args.compassos, bpm=None, so_mao=None)
        ex = ex_peca(ns)
    mostrar_exercicio(ex)


def _carregar(caminho: str) -> tuple[Path, dict]:
    p = Path(caminho.strip())
    if not p.is_absolute() and not p.exists():
        p = RAIZ / caminho
    return p, json.loads(p.read_text(encoding="utf-8"))


def cmd_avaliar(args, cfg):
    p, dados = _carregar(args.arquivo)
    if args.exercicio:
        ex = carregar_peca(args.exercicio, args.compassos)
        if args.bpm:
            ex["bpm"] = args.bpm
    else:
        ex = dados.get("exercicio")
        if not ex:
            if dados.get("tipo") == "livre" or not dados.get("avaliacao"):
                # captura livre: sem gabarito, só as medidas do que foi tocado (não é certo/errado)
                from avaliador import analise_livre, texto_analise_livre
                a = analise_livre(dados["eventos"], dados.get("grade"))
                print(json.dumps(a, ensure_ascii=False, indent=1) if args.json else texto_analise_livre(a))
                print(cor("  (sem partitura de referência: para certo/errado, use --exercicio NOME)", "cinza"))
                return
            sys.exit("A captura não tem exercício associado; use --exercicio NOME.")
    av = avaliar(ex, dados["eventos"], dados.get("grade"))
    if args.json:
        print(json.dumps(av, ensure_ascii=False, indent=1))
    else:
        print(relatorio_texto(av))
    if args.salvar:
        dados["avaliacao"], dados["exercicio"] = av, ex
        gravar_json(p, dados)
        print(f"(avaliação gravada em {p})")


def _texto_registro(d: dict) -> str:
    tipo = d.get("tipo")
    if tipo == "notas":
        r = d["resumo"]
        return (f"Leitura de notas ({d.get('modo')}, {d.get('clave')}, {d['faixa'][0]}–{d['faixa'][1]}): "
                f"{r['acertos']}/{r['total']} ({r['acerto_pct']}%), tempo médio {r['tempo_medio_s']} s, "
                f"erros {r['erros_por_nota']} → {'APROVADO' if r['aprovado'] else 'não aprovado'}")
    if tipo == "teoria":
        r = d["avaliacao"]
        return (f"Teoria no piano{' (página)' if d.get('origem') == 'web' else ''} "
                f"({', '.join(d['exercicio'].get('params', {}).get('tipos', []))}): {r['certas']}/{r['total']} certas de "
                f"primeira ({r['acerto_pct']}%), {r['tempo_medio_s']} s/pergunta"
                + ("; " + " | ".join(r["observacoes"][:4]) if r.get("observacoes") else "")
                + f" → {'APROVADO' if r['aprovado'] else 'não aprovado'}")
    if tipo == "ritmo-sessao":
        r = d["resumo"]
        return (f"Sessão de ritmo nível {d.get('nivel')} ({d.get('modo_ritmo')}, ♩={d.get('bpm')}): {r['aprovadas']}/{r['rodadas']}"
                f" rodadas, desvio médio {r['desvio_medio_ms']} ms, tendência {r['tendencia_ms']} ms → "
                f"{'APROVADO' if r['aprovado'] else 'não aprovado'}")
    if tipo == "leitura-sessao":
        r = d["resumo"]
        un = "pergunta" if d.get("modo") == "teoria" else "nota"
        extra = (f", tempo médio {r['tempo_medio_s']} s/{un}" if r.get("tempo_medio_s") is not None
                 else f", desvio médio {r['desvio_medio_ms']} ms")
        return (f"{_titulo_leitura(d)}: {r['aprovadas']}/{r['rodadas']} rodadas, {r['pct_notas_certas']}% notas certas"
                f"{extra} → {'APROVADO' if r['aprovado'] else 'não aprovado'}").replace(
                    "notas certas", "certas de primeira" if d.get("modo") == "teoria" else "notas certas")
    if tipo == "plano-sessao":
        v = d.get("veredito") or {}
        dur = f", durou {round((d.get('duracao_s') or 0) / 60, 1)} min (estimado {round((d.get('estimado_s') or 0) / 60, 1)})"
        tc = texto_conduta(d.get("conduta"))
        linhas = [f"Sessão do professor '{d.get('titulo')}' ({d.get('status')}, aula {d.get('aula') or '-'}{dur}): "
                  f"{'APROVADA' if v.get('aprovado') else 'REPROVADA'}" + (f" ({tc})" if tc else "")]
        for e in d.get("etapas", []):
            ve = e["veredito"]
            rs = e["rodadas"]
            extra = "; ".join(f"{r['notas_certas']}/{r['notas_total']} notas"
                              + (f", {r['pct_bom']}% no tempo" if r.get("pct_bom") is not None else "")
                              + (f", {r['tempo_medio_s']} s/nota" if r.get("tempo_medio_s") is not None else "")
                              + (" ✓" if r["aprovado"] else " ✗") for r in rs)
            tce = texto_conduta(e.get("conduta"))
            linhas.append(f"  {'✓' if ve['passou'] else '✗'} {e['titulo']}: {ve['aprovadas']}/{ve['feitas']} aprovadas"
                          f" (mín. {ve['min_aprovadas']}, {e.get('duracao_s') or '?'} s) — {extra}"
                          + (f" · conduta {tce}" if tce else ""))
            for c in (e.get("conduta") or {}).get("nao_verificado", []):
                linhas.append(f"      (conduta não conferida: {c})")
        if v.get("motivos"):
            linhas.append("  Por quê: " + "; ".join(v["motivos"]))
        if d.get("comentario_professor"):
            linhas.append("  Comentário do professor: " + d["comentario_professor"])
        return "\n".join(linhas)
    if tipo == "leitura-notas":
        v = d["avaliacao"]
        return (f"Só notas (página): {v['acerto_pct']}% de primeira, {v['tempo_medio_s']} s/nota → "
                f"{'APROVADO' if v['aprovado'] else 'não aprovado'}. " + " ".join(v.get("observacoes", [])))
    if tipo == "livre":
        from avaliador import analise_livre, texto_analise_livre
        a = d.get("analise") or {}
        if "hesitacoes" not in a and d.get("eventos"):           # captura antiga: recalcula as medidas novas
            a = analise_livre(d["eventos"], d.get("grade"))
        return texto_analise_livre(a)
    if d.get("avaliacao"):
        return relatorio_texto(d["avaliacao"])
    return json.dumps(d, ensure_ascii=False)[:2000]


def _titulo_leitura(d):
    modo = d.get("modo") or "leitura"
    faixa = "–".join(d.get("faixa") or [])
    if modo in ("tecnica", "peca", "teoria"):
        return f"{d.get('titulo') or modo} (página)"
    nome = {"leitura": "Leitura à 1ª vista", "notas": "Só notas", "ritmo": "Só ritmo"}.get(modo, modo)
    partes = [p for p in (f"nível {d.get('nivel')}" if d.get("nivel") and modo != "notas" else None, faixa or None,
                          f"♩={d.get('bpm')}" if d.get("bpm") and modo != "notas" else None) if p]
    return f"{nome}{' (página)' if d.get('origem') == 'web' else ''} ({', '.join(partes)})"


def cmd_ultimo(args, cfg):
    marcador = GRAV / "ultimo.txt"
    if args.n > 1 or not marcador.exists():
        arquivos = sorted(a for a in GRAV.glob("*/*.json") if not a.name.startswith("aula-"))[-args.n:]
    else:
        arquivos = [RAIZ / marcador.read_text(encoding="utf-8").strip()]
    if not arquivos:
        sys.exit("Nenhuma gravação ainda.")
    for a in arquivos:
        d = json.loads(a.read_text(encoding="utf-8"))
        print(cor(f"\n[{a.relative_to(RAIZ).as_posix()}] {d.get('quando')} · habilidade {d.get('habilidade') or '-'}", "cinza"))
        if args.json:
            saida = {k: v for k, v in d.items() if k not in ("eventos", "exercicio")}
            print(json.dumps(saida, ensure_ascii=False, indent=1))
        else:
            print(_texto_registro(d))


def cmd_resumo(args, cfg):
    desde = args.desde or "0000-00-00"
    ate = args.ate or "9999-99-99"
    linhas = []
    for a in sorted(GRAV.glob("*/*.json")):
        dia = a.parent.name
        if not (desde <= dia <= ate):
            continue
        try:
            d = json.loads(a.read_text(encoding="utf-8"))
        except Exception:
            continue
        if args.habilidade and d.get("habilidade") != args.habilidade:
            continue
        hora = a.name[:6]
        tipo = d.get("tipo")
        hab = d.get("habilidade") or "-"
        if tipo == "notas":
            r = d["resumo"]
            info = f"{r['acerto_pct']}% em {r['total']} · {r['tempo_medio_s']} s/nota"
            ok = r["aprovado"]
        elif tipo == "teoria" and d.get("origem") == "web":
            continue                       # rodadas de teoria da página: a sessão resume
        elif tipo == "teoria":
            r = d["avaliacao"]
            info = f"teoria · {r['acerto_pct']}% de primeira em {r['total']} · {r['tempo_medio_s']} s/pergunta"
            ok = r["aprovado"]
        elif tipo == "ritmo-sessao":
            r = d["resumo"]
            info = f"{r['aprovadas']}/{r['rodadas']} rodadas · desvio {r['desvio_medio_ms']} ms"
            ok = r["aprovado"]
        elif tipo == "leitura-sessao":
            r = d["resumo"]
            info = (f"{r['aprovadas']}/{r['rodadas']} rodadas · {r['pct_notas_certas']}% notas · "
                    + (f"{r['tempo_medio_s']} s/nota" if r.get("tempo_medio_s") is not None
                       else f"desvio {r['desvio_medio_ms']} ms"))
            ok = r["aprovado"]
        elif tipo == "plano-sessao":
            v = d.get("veredito") or {}
            r = d.get("resumo") or {}
            info = (f"{v.get('etapas_aprovadas')}/{len(d.get('etapas', []))} etapas · {r.get('aprovadas')}/{r.get('rodadas')}"
                    f" rodadas · {r.get('pct_notas_certas')}% notas" + (f" · aula {d['aula']}" if d.get("aula") else "")
                    + (" · interrompida" if d.get("status") == "interrompida" else "")
                    + (f" · {round(d['duracao_s'] / 60)} min" if d.get("duracao_s") else "")
                    + (f" · {texto_conduta(d.get('conduta'))}" if texto_conduta(d.get("conduta")) else ""))
            ok = v.get("aprovado")
        elif tipo in ("ritmo", "leitura", "leitura-notas"):
            continue                       # as rodadas aparecem resumidas na sessão
        elif d.get("origem") == "web" and d.get("modo") in ("tecnica", "peca"):
            continue                       # rodadas de técnica/peça da página: idem (a sessão resume)
        elif tipo == "livre":
            info = f"{d.get('analise', {}).get('tocadas')} notas · {d.get('nome') or ''}"
            ok = None
        elif tipo == "aula":
            r = d.get("resumo") or {}
            hora = (d.get("inicio") or "T000000")[11:19].replace(":", "")
            info = (f"{round((d.get('duracao_s') or 0) / 60)} min · {r.get('notas')} notas · "
                    f"{r.get('exercicios')} exercício(s) · {d.get('estado')}")
            ok = None
        elif d.get("avaliacao"):
            v = d["avaliacao"]
            t = v["tempo"]
            info = (f"{v['notas']['precisao_pct']}% notas · ♩ {t['bpm_alvo']:g}→{t['bpm_real']} · desvio {t['desvio_medio_ms']} ms"
                    f" · hes {t['hesitacoes']} · {v['pontuacao']}/100")
            ok = v["aprovado"]
        else:
            continue
        titulo = (d.get("exercicio") or {}).get("titulo")
        if not titulo:
            titulo = {"notas": f"Leitura de notas ({d.get('modo')}, {d.get('clave')})",
                      "ritmo-sessao": f"Ritmo nível {d.get('nivel')} ({d.get('modo_ritmo')}, ♩={d.get('bpm')})",
                      "leitura-sessao": _titulo_leitura(d),
                      "plano-sessao": f"Plano: {d.get('titulo')}",
                      "livre": f"Captura livre {d.get('nome') or ''}",
                      "aula": "Gravação da aula inteira"}.get(tipo, tipo)
        linhas.append({"dia": dia, "hora": f"{hora[:2]}:{hora[2:4]}", "tipo": tipo, "habilidade": hab,
                       "titulo": titulo, "info": info, "aprovado": ok, "arquivo": a.relative_to(RAIZ).as_posix()})
    if args.json:
        print(json.dumps(linhas, ensure_ascii=False, indent=1))
        return
    if not linhas:
        print("Nenhuma gravação no período.")
        return
    for x in linhas:
        marca = "  " if x["aprovado"] is None else ("✓ " if x["aprovado"] else "✗ ")
        print(f"{marca}{x['dia']} {x['hora']}  {x['habilidade']:<12} {x['titulo'][:58]:<58}  {x['info']}")
    print(f"\n{len(linhas)} registro(s); {sum(1 for x in linhas if x['aprovado'])} aprovado(s).")


# ----------------------------------------------------------------- parser
def _comuns(p):
    p.add_argument("--click", choices=["som", "piano", "visual", "nenhum"],
                   help="metrônomo: som (PC), piano (via MIDI), visual, nenhum (use o do celular)")
    p.add_argument("--contagem", type=int, help="compassos de contagem antes de começar (padrão: config)")
    p.add_argument("--so-contagem", action="store_true", help="clique só na contagem; depois silêncio")
    p.add_argument("--ja", action="store_true", help="não espera Enter (útil quando o Claude roda o comando)")
    p.add_argument("--uma-vez", action="store_true", help="uma tentativa só (sem perguntar 'de novo?')")
    p.add_argument("--curto", action="store_true", help="não desenha pauta/teclado")
    p.add_argument("--silencio", type=float, help="segundos de silêncio que encerram a gravação sem clique")
    p.add_argument("--habilidade", help="ID da habilidade (para o progresso)")
    p.add_argument("--parte", help=argparse.SUPPRESS)
    p.add_argument("--criterios", help="JSON com critérios extras, ex.: '{\"desvio_medio_max_ms\": 40}'")


def construir_parser():
    ap = argparse.ArgumentParser(prog="piano", description="Tutor de piano — exercícios com captura MIDI",
                                 epilog="Também: ./piano progresso {hoje,registrar,estado,iniciar,aula,item,adicionar,md} (estado das habilidades; ./piano progresso -h).")
    sp = ap.add_subparsers(dest="cmd")

    p = sp.add_parser("portas", help="lista portas MIDI (e testa o piano com --teste 10)")
    p.add_argument("--teste", type=float, default=0, help="segundos mostrando as notas recebidas")
    p.set_defaults(func=cmd_portas)

    p = sp.add_parser("calibrar", help="mede o atraso do clique (som/piano) para medir timing com justiça")
    p.add_argument("--click", choices=["som", "piano", "visual"])
    p.add_argument("--bpm", type=float, default=80)
    p.add_argument("--ja", action="store_true")
    p.set_defaults(func=cmd_calibrar)

    p = sp.add_parser("capturar", help="captura livre (salva .json + .mid)")
    p.add_argument("--bpm", type=float, help="liga o metrônomo do script nesse andamento")
    p.add_argument("--compasso", default="4/4")
    p.add_argument("--segundos", type=float)
    p.add_argument("--subdivisao", type=int, default=2, help="grade para medir timing (2 = colcheias)")
    p.add_argument("--nome", help="rótulo da gravação")
    _comuns(p)
    p.set_defaults(func=cmd_capturar)

    p = sp.add_parser("notas", help="leitura de notas: pauta, nome, tecla ou sequência")
    p.add_argument("--modo", choices=["pauta", "nome", "tecla", "sequencia"], default="pauta")
    p.add_argument("--clave", choices=["sol", "fa", "dupla"])
    p.add_argument("--faixa", choices=sorted(FAIXAS), help="faixas prontas (ex.: sol-basica, fa-basica, dupla-ampla)")
    p.add_argument("--de", help="nota mais grave (ex.: C4)")
    p.add_argument("--ate", help="nota mais aguda (ex.: G5)")
    p.add_argument("--n", type=int, default=20, help="número de questões")
    p.add_argument("--seq", type=int, default=4, help="notas por questão no modo sequencia")
    p.add_argument("--acidentes", action="store_true", help="inclui sustenidos e bemóis")
    p.add_argument("--com-oitava", action="store_true", help="no modo nome, exige a oitava certa")
    p.add_argument("--foco", help="notas com peso maior, ex.: A3,B3,C4")
    p.add_argument("--limite", type=float, default=30, help="segundos por questão")
    p.add_argument("--sem-correcao", action="store_true", help="não pede para tocar a nota certa após errar")
    p.add_argument("--sem-limpar", action="store_true", help="não limpa a tela entre questões")
    p.add_argument("--semente", type=int)
    _comuns(p)
    p.set_defaults(func=cmd_notas)

    p = sp.add_parser("teoria", help="teoria respondida no piano: tom/semitom, intervalos, tríades M/m, escala pela fórmula")
    p.add_argument("--tipos", default="passo", help="passo,intervalo,triade,escala (separados por vírgula)")
    p.add_argument("--n", type=int, default=10, help="número de perguntas")
    p.add_argument("--raizes", help="notas de partida, ex.: C,D,G,Bb (padrão: as 7 brancas)")
    p.add_argument("--qualidades", default="M,m", help="tríades: M, m ou M,m")
    p.add_argument("--invertida", action="store_true", help="tríade em qualquer inversão (padrão: estado fundamental)")
    p.add_argument("--sem-limpar", action="store_true", help="não limpa a tela entre perguntas")
    p.add_argument("--semente", type=int)
    _comuns(p)
    p.set_defaults(func=cmd_teoria)

    p = sp.add_parser("ritmo", help="leitura rítmica (ler) ou ditado/eco (eco) com metrônomo")
    p.add_argument("--nivel", type=int, default=1, choices=sorted(NIVEIS_RITMO))
    p.add_argument("--padrao", help="padrão fixo na DSL, ex.: 'x/q x/q x/e x/e x/q | x/h x/h'")
    p.add_argument("--compasso", help="4/4, 3/4, 2/4… (padrão: sorteado conforme o nível)")
    p.add_argument("--compassos", type=int, default=2)
    p.add_argument("--bpm", type=float, default=70)
    p.add_argument("--rodadas", type=int, default=6)
    p.add_argument("--modo", choices=["ler", "eco"], default="ler")
    p.add_argument("--mostrar", action="store_true", help="no modo eco, mostra a grade antes")
    p.add_argument("--semente", type=int)
    _comuns(p)
    p.set_defaults(func=cmd_ritmo)

    p = sp.add_parser("leitura", help="leitura à primeira vista: partitura (notas + ritmo) tocada com metrônomo")
    p.add_argument("--faixa", default="sol-basica", choices=sorted(FAIXAS),
                   help="notas usadas (sol-basica, fa-basica, central, dupla-basica…)")
    p.add_argument("--de", help="nota mais grave (substitui a faixa)")
    p.add_argument("--ate", help="nota mais aguda")
    p.add_argument("--nivel", type=int, default=1, choices=sorted(NIVEIS_RITMO), help="nível rítmico (1–8)")
    p.add_argument("--saltos", type=int, default=2, help="maior salto em graus: 1 = só graus vizinhos, 2 = terças, 4 = quintas")
    p.add_argument("--acidentes", default="nenhum", choices=["nenhum", "alguns", "G", "D", "A", "E", "F", "Bb", "Eb"],
                   help="nenhum · alguns (♯/♭ soltos) · G/D/F (tonalidade: as notas da armadura valem a partitura toda)")
    p.add_argument("--compasso", help="4/4, 3/4, 2/4 (padrão: sorteado conforme o nível)")
    p.add_argument("--compassos", type=int, default=2)
    p.add_argument("--bpm", type=float, default=60)
    p.add_argument("--rodadas", type=int, default=5)
    p.add_argument("--partitura", help="partitura fixa na DSL, ex.: 'C4/q D4/q E4/h | G4/w'")
    p.add_argument("--sem-limpar", action="store_true")
    p.add_argument("--semente", type=int)
    _comuns(p)
    p.set_defaults(func=cmd_leitura)

    p = sp.add_parser("catalogo", help="analisa a pasta de músicas (por nível) e monta o catálogo de exercícios")
    p.add_argument("--pasta", help="outra pasta de MIDIs (padrão: ../musicas ou pasta_musicas no config.json)")
    p.add_argument("--nivel", help="só lista um nível (iniciante, facil, medio, dificil, especialista)")
    p.add_argument("--mostrar", help="detalha os trechos de uma peça (id)")
    p.add_argument("--voz", help="com --mostrar: vozes a listar, ex.: melodia,baixo (com --notas: MD,ME, MJ, "
                                 "melodia, baixo, melodia+baixo; padrão MD,ME)")
    p.add_argument("--notas", action="store_true",
                   help="com --mostrar: as notas de cada compasso por voz (nomes, figuras, pausas, ligaduras; "
                        "'= c.1' marca compasso repetido; melodia/baixo na oitava que a página usa)")
    p.add_argument("--compassos", help="com --mostrar --notas: só estes compassos, ex.: 1-8")
    p.set_defaults(func=cmd_catalogo)

    p = sp.add_parser("planos", help="lista os planos de sessão do professor (planos/*.json) e seus resultados")
    p.add_argument("--validar", action="store_true", help="confere se cada etapa gera um exercício válido")
    p.set_defaults(func=cmd_planos)

    p = sp.add_parser("sessao", help="marca aula e/ou comentário do professor numa gravação")
    p.add_argument("arquivo", help="gravacoes/AAAA-MM-DD/....json")
    p.add_argument("--aula", help="\"aula N - AAAAMMDD\" (\"\" tira)")
    p.add_argument("--comentario", help="texto do professor (\"\" apaga)")
    p.set_defaults(func=cmd_sessao)

    p = sp.add_parser("web", help="abre a página de exercícios no navegador (partitura de verdade, sessões salvas)")
    p.add_argument("--porta", type=int, default=8765)
    p.add_argument("--sem-abrir", action="store_true", help="não abre o navegador sozinho")
    p.add_argument("--simular", action="store_true", help="piano simulado (para testar a página)")
    p.add_argument("--aula", action="store_true", help="já começa gravando a aula inteira")
    p.add_argument("--plano", metavar="ID",
                   help="com --aula: abre já com este plano (validado como no professor abrir; inválido = a página "
                        "nem abre). A 1ª coisa que o aluno vê é a 1ª partitura com o selo (ex.: 🧊 a frio). Com outra "
                        "página viva, liga a gravação e abre o plano nela")
    p.add_argument("--comentario", help="com --plano: comentário do professor que aparece com o plano")
    p.set_defaults(func=cmd_web)

    p = sp.add_parser("memoria", help="atualiza o banco de métricas (memoria.db) e mostra inválidas/divergências")
    p.set_defaults(func=cmd_memoria)
    p = sp.add_parser("reconstruir", help="apaga e refaz o banco (e o índice da busca) a partir das gravações")
    p.add_argument("--sem-indice", action="store_true")
    p.set_defaults(func=cmd_reconstruir)
    p = sp.add_parser("historico", help="tentativas de um exercício/habilidade: melhor, tendência, onde erra")
    p.add_argument("--exercicio", help="parte do título (ex.: 'Escala de Sol')")
    p.add_argument("--habilidade", help="ID (ex.: ESC-01)")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_historico)
    p = sp.add_parser("perfil-erros", help="o que se repete nas últimas aulas (para escolher o foco da aula)")
    p.add_argument("--aulas", type=int, default=6)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_perfil_erros)
    p = sp.add_parser("aulas", help="últimas aulas: execuções, aprovadas, resumo")
    p.add_argument("--n", type=int, default=5)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_aulas)

    p = sp.add_parser("resumo-aula", help="resumo automático (10–15 linhas, tags) da última aula ou de --data")
    p.add_argument("--data", help="AAAA-MM-DD (sem gravação da aula: usa as execuções do dia)")
    p.add_argument("--aula", help="gravacoes/AAAA-MM-DD/aula-HHMM.json")
    p.add_argument("--salvar", action="store_true", help="grava em historico/resumos/ (o encerrar já faz)")
    p.set_defaults(func=cmd_resumo_aula)

    p = sp.add_parser("comparar", help="compara duas gravações (A antes, B depois): melhorou / piorou / igual")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_comparar)

    p = sp.add_parser("transcrever", help="captura COM clique → peça na DSL (exercicios/pecas/), para conferir")
    p.add_argument("captura", help="gravação de ./piano capturar --bpm N (precisa do clique)")
    p.add_argument("--nome", required=True, help="nome do arquivo (exercicios/pecas/<nome>.json)")
    p.add_argument("--compasso", default="4/4")
    p.add_argument("--grade", type=float, default=0.5, help="menor figura: 0.25, 0.5 (colcheia) ou 1")
    p.add_argument("--divisao", help="nota que separa as mãos (dela para cima = MD; padrão C4)")
    p.add_argument("--anacruse", type=float, default=0.0, help="tempos de anacruse")
    p.add_argument("--tom", help="armadura para a grafia (ex.: G, F, Bb); padrão: estimada")
    p.add_argument("--titulo")
    p.add_argument("--so-mostrar", action="store_true", help="só mostra, não grava")
    p.add_argument("--forcar", action="store_true", help="substitui se já existir")
    p.set_defaults(func=cmd_transcrever)

    p = sp.add_parser("professor", help="professor → página aberta: abrir plano, aguardar o resultado, status")
    p.add_argument("acao", choices=["abrir", "aguardar", "status", "dizer"])
    p.add_argument("id", nargs="?", help="abrir: id do plano em planos/ · dizer: o texto ('-' = lê da entrada)")
    p.add_argument("--exercicio", help="abrir: exercício avulso no formato de uma etapa de plano (JSON)")
    p.add_argument("--titulo", help="abrir avulso: título")
    p.add_argument("--comentario", help="abrir: comentário do professor (plano ou avulso)")
    p.add_argument("--habilidade", help="abrir avulso: habilidade (critérios dela valem; ou \"habilidade\" no JSON)")
    p.add_argument("--degrau", help="abrir avulso: degrau D1–D5 (ou \"degrau\" no JSON)")
    p.add_argument("--conduta", choices=["ensino", "primeira_vista", "a_frio", "aquecimento"],
                   help="abrir avulso: conduta do exercício (conduta-exercicios.md; ou \"conduta\" no JSON)")
    p.add_argument("--substituir", action="store_true",
                   help="abrir: se já houver plano em andamento, salva-o como interrompido e abre o novo")
    p.add_argument("--tipo", choices=["fala", "teoria", "dica", "lembrete", "feedback"], default="fala",
                   help="dizer: tipo da mensagem (lembrete também fica fixo no cartão do exercício)")
    p.add_argument("--detalhe", help="dizer: texto que abre em 'ver detalhe' ('-' = lê da entrada; `-` em só um "
                                     "dos dois: texto ou detalhe)")
    p.add_argument("--pergunta", action="store_true", help="dizer: espera resposta (Lá0 vira Pronto até ele responder)")
    p.add_argument("--limpar-lembretes", action="store_true", help="dizer: tira os lembretes fixos do cartão")
    p.add_argument("--ate", choices=["fim_sessao", "fim_rodada", "resposta"], default="fim_sessao",
                   help="aguardar: até quando (mensagem do aluno sempre acorda; 'resposta' = só ela)")
    p.add_argument("--sem-respostas", action="store_true", help="aguardar: não acordar com mensagem do aluno")
    p.add_argument("--timeout", type=float, default=900, help="aguardar: segundos (padrão 900)")
    p.add_argument("--desde", help="aguardar: nº do evento (padrão: o que você ainda não viu; 'agora' = só os novos)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_professor)

    p = sp.add_parser("aula", help="gravação da aula inteira (vive dentro da página ./piano web)")
    p.add_argument("acao", choices=["iniciar", "encerrar", "status", "recente"])
    p.add_argument("--s", type=float, help="recente: últimos N segundos (padrão 30)")
    p.add_argument("--desde", help="recente: desde HH:MM[:SS]")
    p.add_argument("--ate", help="recente: até HH:MM[:SS] (com --desde)")
    p.add_argument("--arquivo", help="recente: lê uma aula gravada (gravacoes/AAAA-MM-DD/aula-HHMM.json)")
    p.add_argument("--forcar", action="store_true",
                   help="encerrar: antes do mínimo (45 min) — só se o aluno pedir; exige --motivo")
    p.add_argument("--motivo", help="encerrar --forcar: o que o aluno pediu (fica gravado na aula)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_aula)

    p = sp.add_parser("escala", help="escala / arpejo / pentacorde")
    p.add_argument("--tom", default="C", help="C, G, D, F, A, E, Bb… (ou Dó, Sol…)")
    p.add_argument("--modo", default="maior", choices=["maior", "menor", "menor-harmonica", "menor-melodica"])
    p.add_argument("--tipo", default="escala", choices=["escala", "arpejo", "pentacorde"])
    p.add_argument("--oitavas", type=int, default=1)
    p.add_argument("--maos", default="MD", choices=["MD", "ME", "MJ"])
    p.add_argument("--direcao", default="sobe-desce", choices=["sobe-desce", "sobe"])
    p.add_argument("--figura", default="e", help="q=semínima, e=colcheia, s=semicolcheia, et=tercina")
    p.add_argument("--bpm", type=float, default=60)
    p.add_argument("--articulacao", choices=["legato", "staccato"])
    p.add_argument("--art-md", choices=["legato", "staccato"])
    p.add_argument("--art-me", choices=["legato", "staccato"])
    p.add_argument("--dinamica", help="p, f, mf, p-f, f-p, cresc-dim, md-forte, me-forte")
    p.add_argument("--movimento", default="paralelo", choices=["paralelo", "contrario"])
    p.add_argument("--oitava", type=int, metavar="N",
                   help="oitava da 1ª nota (ex.: --tom G --oitava 5 começa no Sol5; com MJ, a da MD — a ME fica uma "
                        "oitava abaixo). Variação de D2: outra oitava")
    p.add_argument("--inicio", type=int, default=1, choices=range(1, 8), metavar="GRAU",
                   help="começa no grau 1–7 da escala, sobe até a mesma nota (--oitavas) e desce (ex.: --tom G "
                        "--inicio 5 = Ré4 Mi4 Fá#4 … Ré5: a nota do grau mais perto da tônica de sempre); o dedo fica preso à nota (dedilhado contínuo de 2 oitavas, "
                        "sem o 5º dos extremos). Só escala, movimento paralelo. Variação de D2: começar do meio")
    _comuns(p)
    p.set_defaults(func=cmd_escala)

    p = sp.add_parser("acordes", help="cadências, inversões e tríades")
    p.add_argument("--tom", default="C")
    p.add_argument("--modo", default="maior", choices=["maior", "menor"])
    p.add_argument("--tipo", default="cadencia", choices=["cadencia", "inversoes", "triades"])
    p.add_argument("--progressao", default="I IV V I")
    p.add_argument("--maos", default="MD", choices=["MD", "ME", "MJ"])
    p.add_argument("--estilo", default="bloco", choices=["bloco", "quebrado"])
    p.add_argument("--figura", default="h")
    p.add_argument("--bpm", type=float, default=60)
    p.add_argument("--fundamental", action="store_true", help="cadência com todos os acordes em estado fundamental")
    _comuns(p)
    p.set_defaults(func=cmd_acordes)

    p = sp.add_parser("tocar", help="toca uma peça/exercício de exercicios/*.json")
    p.add_argument("nome")
    p.add_argument("--compassos", help="trecho, ex.: 1-4")
    p.add_argument("--bpm", type=float)
    p.add_argument("--so-mao", choices=["MD", "ME"], help="avalia só uma mão")
    _comuns(p)
    p.set_defaults(func=cmd_tocar)

    p = sp.add_parser("treino", help="roda o treino de uma habilidade da ementa (exercicios/habilidades.json)")
    p.add_argument("id")
    p.add_argument("--bpm", type=float)
    p.add_argument("--click", choices=["som", "piano", "visual", "nenhum"])
    p.add_argument("--contagem", type=int)
    p.add_argument("--so-contagem", action="store_true")
    p.add_argument("--ja", action="store_true")
    p.add_argument("--uma-vez", action="store_true")
    p.add_argument("--curto", action="store_true")
    p.set_defaults(func=cmd_treino)

    p = sp.add_parser("ver", help="mostra um exercício/peça/habilidade sem tocar")
    p.add_argument("alvo", help="nome da peça, ID de habilidade, ou comando entre aspas: 'escala --tom G'")
    p.add_argument("--compassos")
    p.set_defaults(func=cmd_ver)

    p = sp.add_parser("avaliar", help="(re)avalia uma captura .json")
    p.add_argument("arquivo")
    p.add_argument("--exercicio", help="compara com outra peça/exercício (ex.: para capturas livres)")
    p.add_argument("--compassos")
    p.add_argument("--bpm", type=float)
    p.add_argument("--json", action="store_true")
    p.add_argument("--salvar", action="store_true")
    p.set_defaults(func=cmd_avaliar)

    p = sp.add_parser("ultimo", help="mostra o resultado da última gravação (ou das N últimas)")
    p.add_argument("--n", type=int, default=1)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ultimo)

    p = sp.add_parser("resumo", help="tabela das tentativas (ex.: desde a última aula)")
    p.add_argument("--desde", help="AAAA-MM-DD")
    p.add_argument("--ate", help="AAAA-MM-DD")
    p.add_argument("--habilidade")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_resumo)
    return ap


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = construir_parser()
    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return
    args.func(args, carregar_config())


if __name__ == "__main__":
    main()
