# -*- coding: utf-8 -*-
"""Testes do avaliador com performances simuladas.  Rode: python3 scripts/testes.py [-v] [-k TEXTO] [-x] [--tempos]
(-h explica as opções; sem opções roda todos, como o ./verificar.sh)."""
from __future__ import annotations

import io
import itertools
import re
import os
import sys
import traceback
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from avaliador import avaliar, relatorio_texto  # noqa: E402
from exercicios import carregar_peca, construir_acordes, construir_escala, construir_ritmo, gerar_ritmo  # noqa: E402
from notacao import grade_ritmo, pauta, teclado  # noqa: E402
from simular import simular  # noqa: E402
from teoria import ler_nota, parse_linha  # noqa: E402

VERBOSO = "-v" in sys.argv
TESTES = []


def teste(fn):
    TESTES.append(fn)
    return fn


SERIAIS: set = set()


def serial(fn):
    """Teste que mede tempo real com folga de poucos ms: com -j ele roda sozinho, depois dos outros (sem
    disputar CPU com testes em paralelo). Use abaixo de @teste."""
    SERIAIS.add(fn.__name__)
    return fn


def mostra(av):
    if VERBOSO:
        print(relatorio_texto(av))


# ---------------------------------------------------------------- teoria
@teste
def t_teoria_escalas_e_dedos():
    ex = construir_escala("D", maos="MD")
    nomes = [n["nome"] for n in ex["notas"]][:8]
    assert nomes == ["D4", "E4", "F#4", "G4", "A4", "B4", "C#5", "D5"], nomes
    ex = construir_escala("F", maos="MD")
    assert [n["nome"] for n in ex["notas"]][3] == "Bb4"
    assert [n["dedo"] for n in ex["notas"]][:8] == [1, 2, 3, 4, 1, 2, 3, 4]
    ex = construir_escala("C", maos="ME", oitavas=2)
    assert [n["dedo"] for n in ex["notas"]][:15] == [5, 4, 3, 2, 1, 3, 2, 1, 4, 3, 2, 1, 3, 2, 1]
    ex = construir_escala("A", modo="menor-harmonica", maos="MD")
    assert [n["nome"] for n in ex["notas"]][6] == "G#5"
    assert ler_nota("Sib3").midi == 58 and ler_nota("Dó4").midi == 60 and ler_nota("F#2").midi == 42


@teste
def t_dsl_ligadura_anacruse_barras():
    notas, din, avisos, fim = parse_linha("x/q | C4/h~ C4/q D4/q | E4/w |", "MD", "4/4", anacruse=1)
    assert not avisos, avisos
    c4 = [n for n in notas if n["p"] == 60][0]
    assert c4["d"] == 3.0 and c4["comp"] == 1 and c4["tempo"] == 1
    assert notas[0]["comp"] == 0          # anacruse
    _, _, avisos, _ = parse_linha("C4/q D4/q | E4/q |", "MD", "4/4")
    assert avisos                         # barra fora do lugar


@teste
def t_pecas_carregam():
    for nome in ("ode-alegria-md", "ode-alegria-mj", "minueto-sol-petzold-md", "ritmos-diferentes-C", "legato-staccato-C"):
        ex = carregar_peca(nome)
        assert ex["notas"] and not ex.get("avisos"), (nome, ex.get("avisos"))
    ex = carregar_peca("ode-alegria-md", "5-8")
    assert len(ex["notas"]) == 15 and ex["notas"][0]["comp"] == 5, (len(ex["notas"]), ex["notas"][0])


# ---------------------------------------------------------------- avaliação de notas
@teste
def t_escala_perfeita():
    ex = construir_escala("C", maos="MD", bpm=60)
    ev, gr = simular(ex, jitter_ms=10)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["notas"]["corretas"] == 15 and av["aprovado"], av["criterios"]
    assert abs(av["tempo"]["bpm_real"] - 60) < 2
    assert av["tempo"]["desvio_medio_ms"] < 20


@teste
def t_nota_errada_e_faltando_e_extra():
    ex = construir_escala("G", maos="MD", bpm=60)
    ev, gr = simular(ex, erradas={6: 77}, faltando={10}, extras=[(3.25, 50)])   # Fá5 em vez de Fá#5
    av = avaliar(ex, ev, gr)
    mostra(av)
    n = av["notas"]
    assert (n["erradas"], n["faltando"], n["extras"]) == (1, 1, 1), n
    err = [d for d in av["detalhe"] if d["status"] == "errada"][0]
    assert err["esperada"] == "Fá#5" and err["tocada"] == "Fá5", err
    assert not av["aprovado"]
    assert any("errada" in o for o in av["observacoes"])


@teste
def t_hesitacao_nao_estraga_alinhamento():
    ex = construir_escala("C", maos="MD", bpm=60, oitavas=2)
    ev, gr = simular(ex, hesitacao=(9, 1.3))
    # sem clique (pulso próprio): o desvio é medido por trecho, as notas continuam certas
    av = avaliar(ex, ev, None)
    mostra(av)
    assert av["notas"]["corretas"] == len(ex["notas"])
    assert av["tempo"]["hesitacoes"] == 1, av["tempo"]
    assert av["tempo"]["desvio_medio_ms"] < 25
    assert not av["aprovado"]
    # com clique (a régua): parou 1,3 tempo e seguiu deslocado → o resto é nota certa FORA DO LUGAR
    av = avaliar(ex, ev, gr)
    n = av["notas"]
    assert n["corretas"] == 9 and n["fora_do_lugar"] == len(ex["notas"]) - 9 and n["erradas"] == 0, n
    assert av["tempo"]["hesitacoes"] == 1 and not av["aprovado"]
    assert any(o.startswith("De c.") and "fora do lugar" in o for o in av["observacoes"]), av["observacoes"]


@teste
def t_correndo_e_acelerando():
    ex = construir_escala("C", maos="MD", bpm=60, oitavas=2)
    ev, gr = simular(ex, bpm_real=70, com_grade=False)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert 68 < av["tempo"]["bpm_real"] < 72
    assert not av["criterios"]["bpm_tolerancia_pct"]["ok"]


@teste
def t_metronomo_celular_sem_grade():
    ex = construir_escala("F", maos="ME", bpm=60)
    ev, _ = simular(ex, atraso_ms=37, jitter_ms=10)
    av = avaliar(ex, ev, None)
    mostra(av)
    assert av["aprovado"] and av["tempo"]["metronomo"] is None


@teste
def t_maos_juntas_assincronia():
    ex = construir_escala("C", maos="MJ", bpm=60)
    ev, gr = simular(ex, assinc_me_ms=55)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["notas"]["corretas"] == 30
    assert 45 < av["maos"]["assincronia_media_ms"] < 65, av["maos"]
    assert not av["criterios"]["assincronia_media_max_ms"]["ok"]


@teste
def t_passagem_do_polegar():
    ex = construir_escala("C", maos="MD", bpm=60)
    ev, gr = simular(ex, jitter_ms=5, atrasos_nota={3: 90})     # Fá4 (polegar por baixo) atrasado
    av = avaliar(ex, ev, gr)
    mostra(av)
    ps = av["dedilhado"]["passagens"]
    fa = [p for p in ps if p["nota"] == "Fá4" and p["direcao"] == "sobe"][0]
    assert fa["suspeita"] and fa["atraso_ms"] > 50, fa
    assert len(ps) == 2       # subida (3→1 em Fá) e descida (1→3 em Mi)


@teste
def t_legato_staccato():
    ex = carregar_peca("legato-staccato-C")
    ev, gr = simular(ex, legato=1.0, staccato=0.35)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["articulacao"]["legato"]["pct_ok"] == 100 and av["articulacao"]["staccato"]["pct_ok"] == 100
    ev, gr = simular(ex, legato=0.6, staccato=0.9)
    av = avaliar(ex, ev, gr)
    assert av["articulacao"]["legato"]["pct_ok"] < 50 and av["articulacao"]["staccato"]["pct_ok"] < 50
    assert not av["aprovado"]


@teste
def t_dinamica_e_equilibrio():
    ex = construir_escala("C", tipo="pentacorde", maos="MD", figura="q", bpm=72, dinamica="p-f")
    ev, gr = simular(ex)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["criterios"]["dinamica_ok"]["ok"], av["dinamica"]
    ex = carregar_peca("ode-alegria-mj")
    ev, gr = simular(ex, vel_por_mao={"MD": 60, "ME": 75})
    av = avaliar(ex, ev, gr)
    assert av["dinamica"]["equilibrio"]["ok"] is False
    ex = construir_escala("C", maos="MD", figura="q", bpm=72, dinamica="cresc-dim")
    ev, gr = simular(ex)
    av = avaliar(ex, ev, gr)
    assert all(c["ok"] for c in av["dinamica"]["checagens"]), av["dinamica"]["checagens"]


@teste
def t_acordes_e_cadencia():
    ex = construir_acordes("C", tipo="cadencia", progressao="I IV V7 I", maos="MJ")
    nomes = [n["nome"] for n in ex["notas"] if n["mao"] == "MD"]
    assert nomes[:9] == ["C4", "E4", "G4", "C4", "F4", "A4", "B3", "F4", "G4"], nomes
    ev, gr = simular(ex, espalhamento_ms=15)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["notas"]["corretas"] == len(ex["notas"]) and av["aprovado"], av["criterios"]
    ev, gr = simular(ex, espalhamento_ms=120)
    av = avaliar(ex, ev, gr)
    assert av["acordes"]["espalhamento_medio_ms"] > 40 and not av["aprovado"]


@teste
def t_peca_mao_juntas():
    ex = carregar_peca("ode-alegria-mj")
    ev, gr = simular(ex, vel_por_mao={"MD": 75, "ME": 55}, jitter_ms=12)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["aprovado"], av["criterios"]


@teste
def t_dó_repetido_no_topo_reprova_e_diz_por_que():
    ex = construir_escala("C", maos="MD", figura="q", bpm=72)
    spb = 60 / 72
    ev, gr = simular(ex, jitter_ms=8, extras=[(8, 72)], hesitacao=(8, spb))   # Dó5 de novo, descida 1 tempo depois
    av = avaliar(ex, ev, gr)                    # o Dó5 a mais empurrou a descida inteira 1 tempo fora do clique
    mostra(av)
    assert not av["aprovado"] and av["notas"]["fora_do_lugar"] == 7, av["notas"]
    assert av["notas"]["extras"] == 1 and av["extras"][0]["repetida"]
    assert av["tempo"]["hesitacoes"] == 0 and av["tempo"]["insercoes"] == 1, av["tempo"]
    assert any(o.startswith("Repetiu") for o in av["observacoes"]), av["observacoes"]
    assert any("empurraram" in o for o in av["observacoes"])
    assert not any(o.startswith("De c.") for o in av["observacoes"])            # sem repetir a mesma explicação
    assert not any("parada" in o or "Hesitou" in o for o in av["observacoes"])


@teste
def t_tocou_outro_exercicio():
    pedido = construir_escala("C", tipo="pentacorde", maos="MD", figura="q", bpm=72)
    tocado = construir_escala("C", maos="MD", figura="q", bpm=72)              # escala inteira
    ev, gr = simular(tocado)
    av = avaliar(pedido, ev, gr)
    mostra(av)
    assert not av["aprovado"]
    assert av["observacoes"][0].startswith("NÃO foi o exercício pedido"), av["observacoes"]
    assert "Dó4 Ré4 Mi4 Fá4 Sol4 Fá4 Mi4 Ré4 Dó4" in av["observacoes"][0]


@teste
def t_nota_a_mais_reprova_peca():
    ex = carregar_peca("ode-alegria-md")
    ev, gr = simular(ex, extras=[(4.5, 65)])
    av = avaliar(ex, ev, gr)
    assert av["notas"]["corretas"] == len(ex["notas"]) and not av["aprovado"]
    assert not av["criterios"]["extras_max"]["ok"]


# ---------------------------------------------------------------- ritmo
@teste
def t_ritmo_com_metronomo():
    ex = construir_ritmo("x/q x/q x/e x/e x/q | x/h. r/q", "4/4", 70)
    ev, gr = simular(ex, jitter_ms=15, latencia_ms=40)
    gr["latencia_s"] = 0.040          # calibrado
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["notas"]["corretas"] == 6 and av["aprovado"], av
    assert abs(av["tempo"]["tendencia_vs_metronomo_ms"]) < 20
    ev, gr = simular(ex, faltando={2}, extras=[(6.5, 60)], jitter_ms=10)
    av = avaliar(ex, ev, gr)
    assert av["notas"]["faltando"] == 1 and av["notas"]["extras"] == 1, av["notas"]
    assert av["detalhe"][2]["status"] == "faltou"


@teste
def t_duracao_das_notas():
    """Mínima solta na metade = curta; semínima segurada por cima da pausa = longa; staccato, pedal e a
    última nota ainda presa não são cobrados; ritmo, leitura, peça e técnica cobram por padrão."""
    from avaliador import julgar_duracao
    from exercicios import construir_leitura
    assert julgar_duracao(2, 1.0) == "curta" and julgar_duracao(2, 1.6) == "ok" and julgar_duracao(1, 0.65) == "ok"
    assert julgar_duracao(1, 0.5) == "curta" and julgar_duracao(1, 1.4) == "longa" and julgar_duracao(0.5, 0.3) == "ok"
    assert julgar_duracao(4, 3.4) == "curta" and julgar_duracao(4, 3.6) == "ok"
    assert julgar_duracao(1, 0.3, art="st") is None and julgar_duracao(1, 0.3, pedal=True) is None
    assert julgar_duracao(1, 1.5, art="leg") == "ok" and julgar_duracao(1, 0.5, art="leg") == "curta"
    assert julgar_duracao(1, 3.0, presa=True) == "ok"

    def mexer(ev, i, nova_dur_s):            # muda quando a i-ésima nota (ordem dos ataques) é solta
        ons = [e for e in ev if e["tipo"] == "on"]
        on = ons[i]
        off = next(e for e in ev if e["tipo"] == "off" and e["nota"] == on["nota"] and e["t"] > on["t"])
        off["t"] = round(on["t"] + nova_dur_s, 5)
        ev.sort(key=lambda e: (e["t"], e["tipo"] == "on"))

    ex = construir_leitura("C4/q D4/q E4/h | F4/q r/q G4/h |", "4/4", 60)
    ev, gr = simular(ex, jitter_ms=5, legato=0.92)
    av = avaliar(ex, ev, gr)
    assert av["duracao"]["pct_ok"] == 100 and av["aprovado"], relatorio_texto(av)
    assert av["criterios"]["duracao_min_pct"]["ok"]
    mexer(ev, 2, 0.9)                        # mínima (2 t a ♩=60) solta em 0,9 s
    mexer(ev, 3, 1.9)                        # semínima segurada por cima da pausa
    av = avaliar(ex, ev, gr)
    du = av["duracao"]
    assert du["curtas"] == 1 and du["longas"] == 1 and not av["aprovado"], du
    assert av["detalhe"][2]["duracao"] == "curta" and av["detalhe"][3]["duracao"] == "longa"
    assert not av["criterios"]["duracao_min_pct"]["ok"]
    assert any(o.startswith("Duração:") and "c.1 t.3" in o and "mínima" in o for o in av["observacoes"]), av["observacoes"]
    assert " Duração: " in relatorio_texto(av)
    # gravação antiga (sem o critério): reavaliar sem cobrar o critério novo
    av2 = avaliar(ex, ev, gr, so_criterios=set(av["criterios"]) - {"duracao_min_pct"})
    assert "duracao_min_pct" not in av2["criterios"] and av2["aprovado"]

    # ritmo: o mesmo, com "qualquer tecla"
    exr = construir_ritmo("x/h x/q x/q | x/w |", "4/4", 60)
    ev, gr = simular(exr, jitter_ms=5, legato=0.9)
    assert avaliar(exr, ev, gr)["aprovado"]
    mexer(ev, 0, 0.8)
    av = avaliar(exr, ev, gr)
    assert av["detalhe"][0]["duracao"] == "curta" and not av["aprovado"]
    assert "x " not in next(o for o in av["observacoes"] if o.startswith("Duração:"))

    # última nota ainda segurada quando a gravação acaba: não é "longa"
    ev, gr = simular(exr, jitter_ms=5, legato=0.9)
    ult = max(e["t"] for e in ev if e["tipo"] == "on")
    ev = [e for e in ev if not (e["tipo"] == "off" and e["t"] > ult)] + [{"t": ult + 3.9, "tipo": "cc", "cc": 1, "valor": 0, "canal": 0}]
    assert avaliar(exr, ev, gr)["detalhe"][-1]["duracao"] == "ok"

    # staccato não entra; pedal não entra
    ex = carregar_peca("legato-staccato-C")
    ev, gr = simular(ex, legato=0.95, staccato=0.35)
    av = avaliar(ex, ev, gr)
    st_idx = [i for i, n in enumerate(ex["notas"]) if n.get("art") == "st"]
    assert st_idx and all("duracao" not in av["detalhe"][i] for i in st_idx)
    # pedal: mede o que SOA (até soltar a tecla ou o pedal). Pedal preso: as notas soam → ok, nunca "longa".
    ev, gr = simular(exr, jitter_ms=5, legato=0.3)
    ev += [{"t": 0.0, "tipo": "cc", "cc": 64, "valor": 127, "canal": 0}]
    av = avaliar(exr, ev, gr)
    assert av["duracao"]["com_pedal"] == 3 and av["duracao"]["pct_ok"] == 100 and av["criterios"]["duracao_min_pct"]["ok"]
    assert "duracao" not in av["detalhe"][-1]          # a última ainda soava (pedal) quando a gravação parou
    # pedal solto junto com a tecla (não segurou nada): a mínima e a semibreve curtas continuam curtas
    ev, gr = simular(exr, jitter_ms=5, legato=0.3)
    ons = sorted(e["t"] for e in ev if e["tipo"] == "on")
    for t in ons:
        ev += [{"t": t + 0.01, "tipo": "cc", "cc": 64, "valor": 127, "canal": 0},
               {"t": t + 0.2, "tipo": "cc", "cc": 64, "valor": 0, "canal": 0}]
    av = avaliar(exr, ev, gr)
    assert av["detalhe"][0]["duracao"] == "curta" and not av["criterios"]["duracao_min_pct"]["ok"], av["duracao"]

    # o critério vale por padrão em todos os tipos tocados (menos "Só notas" e teoria, que não passam por aqui)
    from avaliador import CRITERIOS_PADRAO
    for tipo in ("escala", "acordes", "peca", "tecnica", "ritmo", "leitura"):
        assert CRITERIOS_PADRAO[tipo].get("duracao_min_pct") == 85, tipo


@teste
def t_ritmo_atrasado_detectado():
    ex = construir_ritmo("x/q x/q x/q x/q | x/q x/q x/q x/q", "4/4", 60)
    ev, gr = simular(ex, atraso_ms=110, jitter_ms=5)
    av = avaliar(ex, ev, gr)
    mostra(av)
    assert av["tempo"]["tendencia_vs_metronomo_ms"] > 90 and not av["aprovado"]


@teste
def t_gerador_ritmo_niveis():
    import random
    rng = random.Random(3)
    for nivel in range(1, 9):
        for _ in range(15):
            padrao, comp = gerar_ritmo(nivel, rng=rng)
            ex = construir_ritmo(padrao, comp, 70, nivel=nivel)
            assert not ex["avisos"], (nivel, padrao, ex["avisos"])
            grade_ritmo(ex["notas"], comp)


# ---------------------------------------------------------------- desenho
@teste
def t_desenho():
    s = pauta([ler_nota("C4")], "sol")
    assert "o" in s and "─o─" in s           # Dó central com linha suplementar
    s = pauta([ler_nota("F#5")], "sol")
    assert "#o" in s
    k = teclado(60, 72, {61: "▲"})
    assert "▲" in k


@teste
def t_leitura_primeira_vista():
    import random
    from exercicios import construir_leitura, gerar_leitura
    from notacao import partitura
    for nv in range(1, 9):                       # todo nível gera partitura válida dentro da faixa
        lin, comp = gerar_leitura(nv, 60, 67, rng=random.Random(nv))
        ex = construir_leitura(lin, comp, 60)
        assert not ex["avisos"], (lin, ex["avisos"])
        assert all(60 <= n["p"] <= 67 for n in ex["notas"] if n["p"] is not None)
        assert "Contagem" in partitura(ex["notas"], comp)
    ex = construir_leitura("E4/q F4/q G4/h | G4/e F4/e E4/q D4/h |", "4/4", 60)
    av = avaliar(ex, *simular(ex, bpm_real=60, jitter_ms=10, com_grade=True, semente=1))
    assert av["aprovado"] and av["tempo"]["referencia"] == "metronomo"
    av = avaliar(ex, *simular(ex, bpm_real=60, jitter_ms=10, com_grade=True, semente=1, erradas={2: 69}))
    assert not av["aprovado"]                    # nota errada reprova, mesmo com ritmo perfeito
    av = avaliar(ex, *simular(ex, bpm_real=60, jitter_ms=10, com_grade=True, semente=1,
                              atrasos_nota={1: 250, 3: 250, 5: 250}))
    assert not av["aprovado"]                    # notas certas fora do tempo reprovam


@teste
def t_leitura_acidentes_e_armadura():
    import random
    from exercicios import ARMADURAS, construir_leitura, gerar_leitura, sortear_nomes
    rng = random.Random(5)
    for arm, sinais in (("G", {"F": "#"}), ("D", {"F": "#", "C": "#"}), ("F", {"B": "b"})):
        nomes, a = sortear_nomes(40, 60, 76, 2, arm, rng)
        assert a == arm and ARMADURAS[arm] == sinais
        for nm in nomes:                         # toda nota da escala respeita a armadura
            letra = nm[0]
            assert (nm[1] if nm[1] in "#b" else "") == sinais.get(letra, ""), (arm, nm)
        lin, comp = gerar_leitura(3, 60, 72, rng=rng, acidentes=arm)
        assert gerar_leitura.ultima_armadura == arm and not construir_leitura(lin, comp, 60, armadura=arm)["avisos"]
    nomes, a = sortear_nomes(200, 60, 72, 2, "alguns", rng)
    alt = [n for n in nomes if n[1] in "#b"]
    assert a == "C" and 10 < len(alt) < 90
    assert not any(n[:2] in ("E#", "B#", "Cb", "Fb") for n in alt)
    ex = construir_leitura("F#4/q F4/q G4/h |", "4/4", 60)
    av = avaliar(ex, *simular(ex, bpm_real=60, jitter_ms=5, com_grade=True, semente=1, erradas={0: 65}))
    assert not av["aprovado"] and "Fá#4" in av["observacoes"][0]   # tocou Fá natural no lugar de Fá♯


def _smf(faixas, tpb=480, bpm=100):
    """MIDI mínimo: faixas = [(nome, [(inicio_tempos, nota, dur_tempos), ...])]."""
    import struct

    def vlq(v):
        out = [v & 0x7F]
        v >>= 7
        while v:
            out.insert(0, (v & 0x7F) | 0x80)
            v >>= 7
        return bytes(out)
    trks = []
    tempo = int(60_000_000 / bpm)
    meta = vlq(0) + b"\xff\x51\x03" + tempo.to_bytes(3, "big") + vlq(0) + b"\xff\x58\x04\x04\x02\x18\x08"
    trks.append(meta + vlq(0) + b"\xff\x2f\x00")
    for nome, notas in faixas:
        ev = []
        for b, p, d in notas:
            ev.append((round(b * tpb), 0x90, p, 80))
            ev.append((round((b + d) * tpb), 0x80, p, 0))
        ev.sort()
        dados, t = vlq(0) + b"\xff\x03" + vlq(len(nome)) + nome.encode(), 0
        for tt, st_, p, v in ev:
            dados += vlq(tt - t) + bytes([st_, p, v])
            t = tt
        trks.append(dados + vlq(0) + b"\xff\x2f\x00")
    out = b"MThd" + struct.pack(">IHHH", 6, 1, len(trks), tpb)
    for t in trks:
        out += b"MTrk" + struct.pack(">I", len(t)) + t
    return out


@teste
def t_catalogo_de_musicas():
    import tempfile
    from pathlib import Path
    import musicas as MU
    from exercicios import exercicio_da_musica
    antigo = (MU.MUS, MU.CATALOGO)                      # restaurado no fim (não vazar para os outros testes)
    try:
        _catalogo_em_pasta_temporaria(MU, Path, tempfile, exercicio_da_musica)
    finally:
        MU.MUS, MU.CATALOGO = antigo


def _catalogo_em_pasta_temporaria(MU, Path, tempfile, exercicio_da_musica):
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        MU.MUS, MU.CATALOGO = base / "pecas", base / "catalogo.json"
        fonte = base / "src"
        (fonte / "1_facil").mkdir(parents=True)
        # melodia em Sol maior com atrasos de extração (±0.04 tempo) e uma nota "picada"
        md = [(0.03, 67, 1), (1.02, 71, 1), (2.0, 74, 0.08), (2.15, 74, 0.85), (3.0, 72, 1),
              (4.0, 71, 2), (6.01, 66, 2)]
        me = [(0.0, 43, 4), (4.0, 50, 2), (6.0, 50, 2)]
        (fonte / "1_facil" / "Teste - Banda.mid").write_bytes(_smf([("upper", md), ("lower", me)]))
        # MIDI "de partitura" (na grade), com notas repetidas de verdade: não pode emendar
        (fonte / "1_facil" / "Teste - Repetidas.mid").write_bytes(_smf([("", [(0, 64, 0.25), (0.25, 64, 0.25), (0.5, 64, 0.5)]), ("", [(0, 48, 1)])]))
        itens = MU.atualizar_catalogo(fonte)
        assert [m["id"] for m in itens] == ["teste-banda", "teste-repetidas"] and itens[0]["nivel"] == "fácil", itens
        rep = MU.carregar_musica("teste-repetidas")
        assert len([n for n in rep["notas"] if n["mao"] == "MD"]) == 3 and rep["ajustes"]["emendas"] == 0
        assert MU.soletrar_na_tonalidade(66, "Bb") == "F#4" and MU.soletrar_na_tonalidade(64, "Bb") == "E4"
        m = MU.carregar_musica("teste-banda")
        assert m["tonalidade"]["armadura"] == "G" and m["bpm"] == 100 and m["compasso"] == "4/4"
        assert m["ajustes"]["emendas"] == 1                               # Ré picado virou uma nota só
        mel = [n for n in m["notas"] if n["mao"] == "MD"]
        assert [n["b"] for n in mel] == [0.0, 1.0, 2.0, 3.0, 4.0, 6.0]   # alinhado à grade
        assert "F#4" in [n["nome"] for n in mel]                          # grafia com ♯ em Sol maior
        t = MU.trecho({"musica": "teste-banda", "voz": "melodia+baixo", "compassos": "1-2"})
        assert {n["mao"] for n in t["notas"]} == {"MD", "ME"} and t["armadura"] == "G"
        for modo in ("notas", "ritmo", "leitura"):
            ex = exercicio_da_musica({"musica": "teste-banda", "voz": "melodia", "compassos": "1-2"}, modo, 60)
            assert ex["notas"], modo
        ex = exercicio_da_musica({"musica": "teste-banda", "voz": "melodia+baixo", "compassos": "1-2"}, "leitura", 60)
        av = avaliar(ex, *simular(ex, bpm_real=60, jitter_ms=8, com_grade=True, semente=2))
        assert av["aprovado"], av["observacoes"]
        av = avaliar(ex, *simular(ex, bpm_real=60, jitter_ms=8, com_grade=True, semente=2, erradas={0: 60}))
        assert not av["aprovado"]


# ---------------------------------------------------------------- gravação da aula (piano simulado)
import contextlib as _ctx  # noqa: E402
import json as _json  # noqa: E402
import tempfile as _tmp  # noqa: E402
from pathlib import Path  # noqa: E402
import threading as _th  # noqa: E402
import time as _time  # noqa: E402
from datetime import date as _date  # noqa: E402


@_ctx.contextmanager
def _raiz_temporaria():
    """Aponta piano.RAIZ/GRAV para uma pasta temporária (não suja gravacoes/ de verdade)."""
    import piano as P
    antigo = (P.RAIZ, P.GRAV, list(P.AO_SALVAR), list(P.AULA_DE))
    with _tmp.TemporaryDirectory() as d:
        P.RAIZ, P.GRAV = Path(d), Path(d) / "gravacoes"
        P.GRAV.mkdir()
        try:
            yield P
        finally:
            P.RAIZ, P.GRAV = antigo[0], antigo[1]
            P.AO_SALVAR[:] = antigo[2]
            P.AULA_DE[:] = antigo[3]


def _esperar(cond, s=3.0):
    fim = _time.time() + s
    while _time.time() < fim:
        if cond():
            return True
        _time.sleep(0.02)
    return False


def _notas_sim(ent, base, notas, passo=0.25, dur=0.2, vel=60):
    ev = []
    for i, n in enumerate(notas):
        ev.append({"t": base + i * passo, "tipo": "on", "nota": n, "vel": vel + i, "canal": 0})
        ev.append({"t": base + i * passo + dur, "tipo": "off", "nota": n, "vel": 0, "canal": 0})
    ent.agendar(ev)


@teste
def t_aula_grava_tudo_e_le_trecho():
    import aula as A
    from web import EntradaSimulada
    with _raiz_temporaria() as P:
        ent, hub = EntradaSimulada(), A.Hub()
        ent.ouvintes.append(hub.receber)
        _notas_sim(ent, ent.agora(), [60])                     # antes da aula: não entra
        _time.sleep(0.4)
        hub.iniciar_aula(ent.nome)
        base = ent.agora() + 0.05
        _notas_sim(ent, base, [60, 62, 64])                    # entre exercícios
        ent.agendar([{"t": base + 1.0 + k * 0.01, "tipo": "on", "nota": n, "vel": 70, "canal": 0}
                     for k, n in enumerate((60, 64, 67))]      # acorde, 20 ms de espalhamento
                    + [{"t": base + 1.6, "tipo": "off", "nota": n, "vel": 0, "canal": 0} for n in (60, 64, 67)]
                    + [{"t": base + 1.1, "tipo": "cc", "cc": 64, "valor": 127, "canal": 0}])
        assert _esperar(lambda: len(hub.aula.eventos) >= 13, 10)        # margem para a suíte sob carga
        hub.marcar("exercicio_inicio", rotulo="escala", origem="terminal")
        P.salvar_gravacao({"tipo": "escala", "eventos": [{"t": 0, "tipo": "on", "nota": 60, "vel": 1, "canal": 0}],
                           "avaliacao": {"aprovado": True}}, "teste")
        hub.ao_salvar("gravacoes/x.json", {"tipo": "escala", "eventos": [1], "avaliacao": {"aprovado": True}})
        r = hub.aula.recente(s=10)
        assert r["resumo"]["notas"] == 6 and r["resumo"]["ataques"] == 4, r["resumo"]
        acorde = r["ataques"][-1]
        assert [n["nome"] for n in acorde["notas"]] == ["Dó4", "Mi4", "Sol4"] and acorde["espalhamento_ms"] == 20
        assert [a["delta_ms"] for a in r["ataques"]] == [None, 250, 250, 500]
        assert r["ataques"][0]["notas"][0]["dur_s"] == 0.2 and r["resumo"]["pedal_baixou"] == 1
        assert any(m["tipo"] == "exercicio_fim" and m["arquivo"] == "gravacoes/x.json" and m["aprovado"] for m in r["marcas"])
        texto = A.texto_trecho(r)
        assert "Dó4 (70, 0.60) + Mi4" in texto and "acorde espalhado 20 ms" in texto and "pedal ↓" in texto, texto
        so_ultimo = hub.aula.recente(desde=r["ataques"][-1]["hora"])         # HH:MM:SS.cc
        assert so_ultimo["resumo"]["ataques"] == 1, so_ultimo["resumo"]
        base_arq = hub.aula.base
        fim = hub.encerrar_aula()
        d = _json.loads(base_arq.with_suffix(".json").read_text(encoding="utf-8"))
        assert fim["estado"] == d["estado"] == "encerrada" and not base_arq.with_suffix(".jsonl").exists()
        assert d["resumo"]["notas"] == 6 and [m["tipo"] for m in d["marcas"]][0] == "aula_inicio"
        assert d["marcas"][-1]["tipo"] == "aula_fim" and d["eventos"][0]["t"] > 0
        assert A.ultima_aula() == base_arq.with_suffix(".json")
        r2 = A.trecho(A.carregar_aula(base_arq.with_suffix(".json")), s=60)     # lida do disco, depois da aula
        assert r2["resumo"]["notas"] == 6


@teste
def t_aula_que_caiu_vira_interrompida():
    import aula as A
    with _raiz_temporaria():
        g = A.GravacaoAula("piano simulado")
        for k in range(5):
            g.evento({"t": 0, "tipo": "on", "nota": 60 + k, "vel": 50, "canal": 0}, g.perf0 + 0.1 * k + 0.01)
        g.marcar("exercicio_inicio", rotulo="x")
        g._parar.set()
        g._thread.join()
        g._escrever_jsonl()                    # o que estava no disco quando o processo "morreu"
        g._jsonl.close()
        js = g.base.with_suffix(".json")
        assert _json.loads(js.read_text(encoding="utf-8"))["estado"] == "gravando"
        assert len(A.carregar_aula(js)["eventos"]) == 5          # o .jsonl é mais novo que o .json
        rec = A.recuperar_interrompidas()
        d = _json.loads(js.read_text(encoding="utf-8"))
        assert rec == [js.relative_to(A.P.RAIZ).as_posix()] and d["estado"] == "interrompida", (rec, d["estado"])
        assert len(d["eventos"]) == 5 and not g.base.with_suffix(".jsonl").exists()
        assert A.recuperar_interrompidas() == []


@teste
def t_aula_relogio_com_ajuste_de_hora():
    import aula as A
    from datetime import datetime
    ini = datetime(2026, 12, 12, 14, 0, 0)
    rel = A.Relogio([(0.0, ini), (100.0, "2026-12-12T14:01:43")])      # relógio do sistema pulou +3 s
    assert rel.hora(50) == "14:00:50.00" and rel.hora(101) == "14:01:44.00"
    assert abs(rel.t_de(datetime(2026, 12, 12, 14, 1, 44)) - 101) < 1e-6
    ev = [{"t": 99.0, "tipo": "on", "nota": 60, "vel": 60, "canal": 0},
          {"t": 101.0, "tipo": "on", "nota": 62, "vel": 60, "canal": 0}]
    d = A.montar_dados(ini, None, ev, [], "encerrada", duracao_s=120, ancoras=[[0.0, ini.isoformat()], [100.0, "2026-12-12T14:01:43"]])
    r = A.trecho(d, desde="14:01:43")
    assert [a["hora"] for a in r["ataques"]] == ["14:01:44.00"], r["ataques"]


@teste
def t_aula_terminal_usa_piano_da_pagina():
    """Servidor da página (simulado) + comando de terminal (EntradaRemota) no mesmo processo."""
    import aula as A
    import web as W
    with _raiz_temporaria() as P, _ctx.redirect_stdout(io.StringIO()):
        srv, url = W.criar_servidor({"click_padrao": "visual"}, porta=18765, simular=True)
        url = url.rstrip("/")
        _th.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        try:
            assert A.servidor_url() == url
            assert A._req(url + "/api/aula/iniciar", {})["ok"]
            r = A.EntradaRemota(url, "escala --tom C")
            try:
                assert "pela página" in r.nome and r.aula
                try:
                    A.EntradaRemota(url, "outro")
                    raise AssertionError("dois comandos de terminal ao mesmo tempo")
                except A.Ocupado:
                    pass
                A._req(url + "/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 90, "compassos": 1})
                assert A._req(url + "/api/tocar", {}).get("_http") == 409      # a página não rouba o piano
                r.zerar()
                A._req(url + "/api/simular/tocar", {"eventos": [{"dt": 0.3 * i, "tipo": "on", "nota": 60 + i}
                                                              for i in range(4)]})
                assert _esperar(lambda: r.n_ataques() == 4, 10)            # margem para a suíte sob carga
                ts = [e["t"] for e in r.copiar_eventos()]
                assert all(abs((b - a) - 0.3) < 0.002 for a, b in zip(ts, ts[1:])), ts   # tempos exatos
                assert r.proxima_nota(timeout=1)["nota"] == 60
                P.salvar_gravacao({"tipo": "escala", "eventos": r.copiar_eventos(), "avaliacao": {"aprovado": False}},
                                  "escala-terminal")
            finally:
                r.fechar()
            st = A._req(url + "/api/aula")
            assert st["terminal"] is None and st["aula"]["notas"] == 4, st
            rec = A._req(url + "/api/aula/recente?s=20")
            tipos = [m["tipo"] for m in rec["marcas"]]
            assert tipos[:3] == ["aula_inicio", "terminal_abriu", "exercicio_inicio"] and "terminal_fechou" in tipos, tipos
            assert any(m["tipo"] == "exercicio_fim" and m["arquivo"].endswith("escala-terminal.json")
                       and m["aprovado"] is False for m in rec["marcas"])
            assert A._req(url + "/api/tocar", {}).get("ok")                    # liberou: a página toca de novo
            assert _esperar(lambda: A._req(url + "/api/status")["fase"] == "resultado", 15)
            st = A._req(url + "/api/aula")["aula"]
            assert st["exercicios"] >= 2 and st["notas"] > 4, st               # rodada da página também na aula
        finally:
            srv.shutdown()
            W.encerrar_servidor(srv)
        d = _json.loads(next(P.GRAV.glob("*/aula-*.json")).read_text(encoding="utf-8"))
        assert d["estado"] == "interrompida" and "encerrada" in d["motivo"]      # página fechou com a aula aberta
        assert not A.estado_servidor().exists() and A.servidor_url() is None


# ---------------------------------------------------------------- página: técnica e peça (item 1a)
def _parse_cli(comando):
    import shlex
    import piano as P
    return P.construir_parser().parse_args(shlex.split(comando))


def _resumo_nota(ex):
    return [(n["p"], round(n["b"], 4), n["d"], n.get("dedo"), n.get("mao"), n.get("art")) for n in ex["notas"]]


@teste
def t_pagina_tecnica_igual_ao_terminal():
    import piano as P
    import web as W
    comandos = ["escala --tom C --maos MD --figura e --bpm 60",
                "escala --tom G --maos ME --tipo arpejo --figura e --bpm 60",
                "escala --tipo pentacorde --tom C --maos MJ --movimento contrario --figura e --bpm 66",
                "escala --tom C --oitavas 2 --maos MJ --figura e --bpm 72 --dinamica cresc-dim",
                "acordes --tipo cadencia --progressao 'I IV V7 I' --tom G --maos MJ --bpm 72",
                "acordes --tipo triades --maos MD --bpm 60",
                "escala --tipo pentacorde --tom C --maos MD --articulacao staccato --bpm 60"]
    for c in comandos:
        modo, ex = W.novo_exercicio({"modo": "tecnica", "comando": c})
        sub = _parse_cli(c)
        ref = (P.ex_escala if sub.cmd == "escala" else P.ex_acordes)(sub)
        assert modo == "tecnica"
        assert _resumo_nota(ex) == _resumo_nota(ref), c
        assert ex["criterios"] == ref["criterios"], (c, ex["criterios"], ref["criterios"])
        assert ex["bpm"] == ref["bpm"] and ex["titulo"] == ref["titulo"] and ex["tipo"] == ref["tipo"], c
        pub = W.ex_publico(ex, modo)
        assert len(pub["notas"]) == len(ex["notas"]) and all("dedo" in n and "art" in n for n in pub["notas"])
        if "MJ" in c:
            assert pub["clave"] == "dupla", c
    # ♩ trocado pela página e critérios da habilidade + extras por cima
    _, ex = W.novo_exercicio({"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60",
                              "bpm": 48, "habilidade": "ESC-01", "criterios": {"desvio_max_ms": 90}})
    assert ex["bpm"] == 48 and ex["habilidade"] == "ESC-01"
    assert ex["criterios"]["legato_min_pct"] == 80 and ex["criterios"]["desvio_max_ms"] == 90
    # dinâmica chega à página
    _, ex = W.novo_exercicio({"modo": "tecnica", "comando": "escala --tom C --maos MD --figura q --dinamica p-f"})
    assert [s["tipo"] for s in W.ex_publico(ex, "tecnica")["dinamicas"]] == ["p", "f"]


@teste
def t_pagina_peca_trecho_e_mao():
    import argparse
    import piano as P
    import web as W
    modo, ex = W.novo_exercicio({"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-4", "so_mao": "MD",
                                 "bpm": 70})
    ref = P.ex_peca(argparse.Namespace(nome="ode-alegria-mj", compassos="1-4", bpm=70, so_mao="MD"))
    assert modo == "peca" and _resumo_nota(ex) == _resumo_nota(ref) and ex["notas"]
    assert {n["mao"] for n in ex["notas"]} == {"MD"} and ex["bpm"] == 70
    assert ex["peca"] == {"nome": "ode-alegria-mj", "compassos": "1-4", "so_mao": "MD"}
    _, inteira = W.novo_exercicio({"modo": "peca", "nome": "ode-alegria-mj"})
    assert {n["mao"] for n in inteira["notas"]} == {"MD", "ME"} and len(inteira["notas"]) > len(ex["notas"])
    assert W.ex_publico(inteira, "peca")["clave"] == "dupla"
    nomes = {p["nome"] for p in W.listar_pecas()}
    assert {"ode-alegria-mj", "ode-alegria-md", "legato-staccato-C"} <= nomes, nomes
    assert not [p for p in W.listar_pecas() if p.get("erro")]


@teste
def t_pagina_erros_claros_sem_traceback():
    import web as W
    ruins = [{"modo": "tecnica"}, {"modo": "tecnica", "comando": "tocar ode-alegria-mj"},
             {"modo": "tecnica", "comando": "escala --tom"}, {"modo": "tecnica", "comando": "escala --maos XX"},
             {"modo": "tecnica", "comando": "escala --tom 'C"}, {"modo": "peca"},
             {"modo": "peca", "nome": "nao-existe-essa"}, {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "4-1"},
             {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "abc"},
             {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "90-95"},
             {"modo": "peca", "nome": "ode-alegria-mj", "so_mao": "MX"}, {"modo": "xyz"}]
    err = io.StringIO()
    with _ctx.redirect_stderr(err):
        for par in ruins:
            try:
                W.novo_exercicio(par)
            except ValueError as e:
                assert str(e), par
            else:
                raise AssertionError(f"deveria recusar: {par}")


@_ctx.contextmanager
def _pagina_simulada(porta, cfg=None):
    import aula as A
    import web as W
    with _raiz_temporaria() as P, _ctx.redirect_stdout(io.StringIO()):
        srv, url = W.criar_servidor({"click_padrao": "visual", "contagem_padrao": 1, **(cfg or {})}, porta=porta, simular=True)
        url = url.rstrip("/")
        _th.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        try:
            yield P, url, (lambda caminho, dados=None: A._req(url + caminho, dados))
        finally:
            srv.shutdown()
            W.encerrar_servidor(srv)


def _rodada(req, roteiro, s=25):
    assert req("/api/simular/proxima", roteiro)["ok"]
    assert req("/api/tocar", {"contagem": 1}).get("ok")
    assert _esperar(lambda: req("/api/status")["fase"] in ("resultado", "erro"), s)
    st = req("/api/status")
    assert st["fase"] == "resultado", st
    return st["resultado"]


@teste
def t_pagina_rodada_de_tecnica_e_peca_simulada():
    import argparse
    import aula as A
    with _pagina_simulada(18766) as (P, url, req):
        r = req("/api/novo", {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 240",
                              "habilidade": "ESC-01"})
        assert r["ex"]["modo"] == "tecnica" and r["ex"]["notas"][0]["dedo"] == 1, r
        res = _rodada(req, {"jitter_ms": 5})
        assert res["aprovado"], res["observacoes"]
        assert res["tecnica"]["criterios"] and all(c["ok"] for c in res["tecnica"]["criterios"])
        assert any(c["nome"] == "legato_min_pct" for c in res["tecnica"]["criterios"])     # critério da habilidade
        d = _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))
        assert (d["tipo"], d["modo"], d["origem"], d["habilidade"]) == ("escala", "tecnica", "web", "ESC-01")
        # nota errada: reprova e aponta a nota
        res = _rodada(req, {"jitter_ms": 5, "erradas": {"3": 1}})
        assert not res["aprovado"] and res["marcas"][3]["status"] == "errada", res["marcas"][:5]
        # reabrir a rodada salva mostra a técnica
        g = req("/api/gravacao?arquivo=" + res["arquivo"])
        assert g["ex"]["modo"] == "tecnica" and g["resultado"]["marcas"][3]["status"] == "errada"
        # outro exercício fecha a sessão anterior, com título
        r = req("/api/novo", {"modo": "tecnica", "comando": "escala --tom C --maos MJ --figura e --bpm 240"})
        assert r["sessao_fechada"] and r["sessao_fechada"]["resumo"]["rodadas"] == 2
        sess = _json.loads((P.RAIZ / r["sessao_fechada"]["arquivo"]).read_text(encoding="utf-8"))
        assert sess["modo"] == "tecnica" and sess["titulo"].startswith("Escala") and sess["faixa"] == []
        # mãos juntas com a ME atrasada: a assincronia aparece
        res = _rodada(req, {"jitter_ms": 3, "assinc_me_ms": 60})
        assert res["tecnica"]["maos"]["assincronia_media_ms"] > 40
        assert not res["aprovado"]                                   # padrão MJ: assincronia ≤ 35 ms
        # mudar só o ♩ NÃO fecha a sessão
        r = req("/api/novo", {"modo": "tecnica", "comando": "escala --tom C --maos MJ --figura e --bpm 200"})
        assert r["sessao_fechada"] is None
        # peça
        r = req("/api/novo", {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-2", "bpm": 240})
        assert r["sessao_fechada"] and r["ex"]["clave"] == "dupla"
        res = _rodada(req, {"jitter_ms": 5})
        d = _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))
        assert d["tipo"] == "peca" and d["modo"] == "peca"
        fim = req("/api/sessao/fim", {})
        assert fim["arquivo"]
        sessoes = req("/api/sessoes")["sessoes"]
        assert [s["modo"] for s in sessoes][:3] == ["peca", "tecnica", "tecnica"], [s["modo"] for s in sessoes]
        assert any(x["nome"] == "ode-alegria-mj" for x in req("/api/pecas")["pecas"])
        # resumo do terminal: sessões aparecem, rodadas da página não (como na leitura)
        out = io.StringIO()
        with _ctx.redirect_stdout(out):
            P.cmd_resumo(argparse.Namespace(desde=None, ate=None, habilidade=None, json=True), {})
        linhas = _json.loads(out.getvalue())
        assert [x["tipo"] for x in linhas] == ["leitura-sessao"] * 3, [x["tipo"] for x in linhas]
        assert any("(página)" in x["titulo"] and "Escala" in x["titulo"] for x in linhas)
        out = io.StringIO()
        with _ctx.redirect_stdout(out):
            P.cmd_ultimo(argparse.Namespace(n=4, json=False), {})
        assert "Escala" in out.getvalue() and "rodadas" in out.getvalue()
        # terminal usando o piano: a página não começa rodada de técnica
        req("/api/novo", {"modo": "tecnica", "comando": "escala --tom C --maos MD --bpm 240"})
        t = A.EntradaRemota(url, "escala --tom C")
        try:
            assert req("/api/tocar", {}).get("_http") == 409
        finally:
            t.fechar()


@teste
def t_pagina_nao_manda_seguir_o_cursor():
    """Pedido de 2026-12-19: na rodada com clique não há cursor; nenhum texto manda segui-lo nem a página recebe as
    notas tocadas antes do fim."""
    import web as W
    for par in ({"modo": "leitura"}, {"modo": "ritmo"}, {"modo": "tecnica", "comando": "escala --tom C"},
                {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-2"}):
        modo, ex = W.novo_exercicio(par)
        for conduta in ("ensino", "primeira_vista", "a_frio", "aquecimento"):
            e = W.explicacao(dict(ex, conduta=conduta), modo)
            assert "cursor" not in " ".join([e["o_que"], *e["passos"]]).lower(), (modo, conduta, e)
    with _pagina_simulada(18777) as (P, url, req):
        req("/api/novo", {"modo": "leitura", "bpm": 160, "compassos": 2, "compasso": "2/4"})
        assert req("/api/simular/proxima", {"jitter_ms": 5})["ok"] and req("/api/tocar", {}).get("ok")
        vistos = []
        assert _esperar(lambda: vistos.append(req("/api/status")) or vistos[-1]["fase"] == "resultado", 15)
        tocando = [s for s in vistos if s["fase"] == "tocando"]
        assert tocando and all("beat" in s and "tocadas" not in s and "resultado" not in s for s in tocando), tocando[:2]
        assert vistos[-1]["resultado"]["marcas"]


@teste
def t_pagina_contagem_sempre_de_1_compasso():
    """Pedido de 2026-12-19: 1 compasso, mesmo com 2 na configuração ou vindo de uma página antiga aberta."""
    import web as W
    with _pagina_simulada(18779, {"contagem_padrao": 2}) as (P, url, req):
        assert "contagem_padrao" not in req("/api/info")
        for comp, bpc in (("4/4", 4), ("3/4", 3), ("2/4", 2)):
            req("/api/novo", {"modo": "ritmo", "nivel": 1, "compasso": comp, "compassos": 1, "bpm": 240, "contagem": 2})
            assert req("/api/simular/proxima", {"jitter_ms": 5})["ok"] and req("/api/tocar", {"contagem": 2}).get("ok")
            assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 15)
            d = _json.loads((P.RAIZ / req("/api/status")["resultado"]["arquivo"]).read_text(encoding="utf-8"))
            assert d["grade"]["contagem_b"] == bpc, (comp, d["grade"])
        # com o piano de verdade, a captura recebe a mesma contagem
        visto, original = [], P.capturar_exercicio
        P.capturar_exercicio = lambda ent, ex, clique, bpm, contagem, *a, **k: visto.append(contagem) or 1 / 0
        W.E.simular = False
        try:
            W._rodada_tempo(W.E.ex, W.E.modo, "visual")
        except ZeroDivisionError:
            pass
        finally:
            P.capturar_exercicio, W.E.simular = original, True
        assert visto == [1], visto


@teste
def t_pagina_recebe_a_duracao_de_cada_nota():
    """A barra de duração usa o que o avaliador mediu (ok, curta, longa, não julgada); faltou e gravação antiga: sem dado."""
    import web as W
    from exercicios import construir_leitura
    ex = construir_leitura("C4/q D4/q E4/h | F4/q r/q G4/h |", "4/4", 60)
    ex["notas"][1]["art"] = "st"
    ev, gr = simular(ex, jitter_ms=3, legato=0.95, faltando=[4], duracoes={2: 1.2, 3: 1.9})
    av = avaliar(ex, ev, gr)
    marcas, _ = W.marcas_de(av, ex)
    assert [m.get("duracao") for m in marcas] == ["ok", None, "curta", "longa", None], marcas
    assert [(m.get("valor_b"), m.get("dur_tocada_b")) for m in marcas] == \
        [(1, 0.95), (1, 0.4), (2, 1.2), (1, 1.9), (None, None)], marcas
    for d in av["detalhe"]:                                     # gravação antiga: avaliação sem as medidas por nota
        for k in ("valor_b", "dur_tocada_b", "duracao"):
            d.pop(k, None)
    assert all("valor_b" not in m and "duracao" not in m for m in W.marcas_de(av, ex)[0])
    # da rodada simulada até reabrir em Sessões salvas
    with _pagina_simulada(18780) as (P, url, req):
        req("/api/novo", {"modo": "tecnica", "comando": "escala --tom C --maos MJ --figura q --bpm 240"})
        res = _rodada(req, {"jitter_ms": 2, "duracoes": {"0": 0.2}})
        assert res["marcas"][0]["duracao"] == "curta" and res["marcas"][2]["duracao"] == "ok", res["marcas"][:3]
        assert req("/api/gravacao?arquivo=" + res["arquivo"])["resultado"]["marcas"] == res["marcas"]


@teste
def t_planos_aceitam_tecnica_e_peca():
    import planos as PL
    import web as W
    bom = PL.normalizar({"titulo": "t", "etapas": [
        {"exercicio": {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60"}, "rodadas": 3},
        {"exercicio": {"modo": "peca", "nome": "ode-alegria-md", "compassos": "1-4"}, "rodadas": 2}]}, "x")
    assert PL.validar(bom, lambda par: W.novo_exercicio(par)) == []
    ruim = PL.normalizar({"titulo": "t", "etapas": [
        {"exercicio": {"modo": "tecnica", "comando": "escala --tom H"}, "rodadas": 3},
        {"exercicio": {"modo": "peca", "nome": "nao-existe"}, "rodadas": 2}]}, "y")
    erros = PL.validar(ruim, lambda par: W.novo_exercicio(par))
    assert len(erros) == 2 and "etapa 1" in erros[0] and "etapa 2" in erros[1], erros


@teste
def t_pagina_todos_os_treinos_da_ementa_montam():
    """Todo treino de escala/acordes de habilidades.json monta na página com os critérios da habilidade,
    e critério de articulação sem notas para medir é recusado (não reprova o aluno por algo não medido)."""
    import shlex
    import web as W
    from exercicios import carregar_habilidades
    n = 0
    for hid, item in carregar_habilidades().items():
        for c in item.get("treino") or []:
            if shlex.split(c)[0] in ("escala", "acordes"):
                W.novo_exercicio({"modo": "tecnica", "comando": c, "habilidade": hid})
                n += 1
            elif shlex.split(c)[0] == "teoria":                  # treino de teoria: o parser do terminal aceita
                import piano as P
                P.construir_parser().parse_args(shlex.split(c))
    assert n >= 30, n
    try:
        W.novo_exercicio({"modo": "tecnica", "comando": "escala --tipo pentacorde --tom C --maos MD",
                          "habilidade": "TEC-01"})
        raise AssertionError("legato_min_pct sem notas em legato deveria ser recusado")
    except ValueError as e:
        assert "legato" in str(e)


# ---------------------------------------------------------------- `null` tira um critério herdado (aula 5)
_STACCATO_SOL = "escala --tom G --maos MD --figura e --bpm 60 --articulacao staccato"
_TIRA_LEGATO = {"legato_min_pct": None, "staccato_min_pct": 80}


@teste
def t_criterio_null_validacao_do_plano():
    """Aula 5: D2 da ESC-02 (legato 80) em staccato. Com `null` na etapa o plano COM a habilidade valida; sem o
    `null` continua recusado; critério desconhecido continua dando erro; `null` sem efeito é aceito."""
    import random
    import planos as PL
    import web as W
    construir = lambda par: W.novo_exercicio(par, random.Random(0))       # noqa: E731

    def plano(criterios, hab="ESC-02", exercicio=None):
        return PL.normalizar({"titulo": "t", "habilidade": hab, "etapas": [
            {"exercicio": exercicio or {"modo": "tecnica", "comando": _STACCATO_SOL}, "criterios": criterios}]}, "t")
    assert PL.validar(plano(_TIRA_LEGATO), construir) == []
    erros = PL.validar(plano({"staccato_min_pct": 80}), construir)
    assert len(erros) == 1 and "legato_min_pct não tem como ser medido" in erros[0], erros
    erros = PL.validar(plano({"legato_min_pct": None, "nao_existe_pct": 3}), construir)
    assert len(erros) == 1 and "critério desconhecido: nao_existe_pct" in erros[0], erros
    assert PL.validar(plano({"legato_min_pct": None, "espalhamento_max_ms": None}), construir) == []
    # também dentro do `exercicio`, e a etapa vence o exercício (null na etapa tira o que o exercício pôs)
    ex = {"modo": "tecnica", "comando": _STACCATO_SOL, "criterios": {"legato_min_pct": None}}
    assert PL.validar(plano({"staccato_min_pct": 80}, exercicio=ex), construir) == []
    ex = {"modo": "tecnica", "comando": _STACCATO_SOL, "criterios": {"desvio_max_ms": 90}}
    par = PL.criterios_na_etapa(dict(ex), {"criterios": {"desvio_max_ms": None}})
    _, mont = construir(dict(par, habilidade="ESC-02", criterios=dict(par["criterios"], legato_min_pct=None)))
    assert "desvio_max_ms" not in mont["criterios"] and "legato_min_pct" not in mont["criterios"], mont["criterios"]
    # leitura (modo sem articulação): null tira o critério da habilidade também
    d = plano({"pct_bom_min": None}, hab="LEI-03", exercicio={"modo": "leitura", "de": "C4", "ate": "G4"})
    assert PL.validar(d, construir) == []
    _, mont = construir(PL.criterios_na_etapa({"modo": "leitura", "de": "C4", "ate": "G4", "habilidade": "LEI-03"},
                                              d["etapas"][0]))
    assert "pct_bom_min" not in mont["criterios"] and mont["criterios_tirados"] == ["pct_bom_min"], mont


@teste
def t_criterio_null_no_avaliador():
    """O avaliador não recebe a chave tirada, nem pelo padrão do tipo (duracao_min_pct da escala), e alvo None
    (gravação estranha) não quebra nem reprova."""
    import web as W
    from avaliador import mesclar_criterios
    _, ex = W.novo_exercicio({"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60",
                              "habilidade": "ESC-01", "criterios": {"duracao_min_pct": None, "legato_min_pct": None}})
    assert "duracao_min_pct" not in ex["criterios"] and "legato_min_pct" not in ex["criterios"], ex["criterios"]
    evs, gr = simular(ex, jitter_ms=5, semente=1)
    av = avaliar(ex, evs, gr)
    assert "duracao_min_pct" not in av["criterios"] and "legato_min_pct" not in av["criterios"], av["criterios"]
    assert "desvio_medio_max_ms" in av["criterios"] and av["aprovado"], av["criterios"]
    assert "duracao_min_pct" in avaliar(dict(ex, criterios_tirados=[]), evs, gr)["criterios"]   # sem a marca: volta
    estranho = dict(ex, criterios=dict(ex["criterios"], staccato_min_pct=None))       # sem padrão: não aparece
    assert "staccato_min_pct" not in avaliar(estranho, evs, gr)["criterios"]
    from avaliador import _checar
    assert _checar({"erros_max": None}, av) == {}                                     # alvo None: não cobra
    # a regra em si
    t = []
    assert mesclar_criterios({"erros_max": 0}, {"erros_max": None}, tirados=t) == {}
    assert t == ["erros_max"]
    assert mesclar_criterios({}, {"erros_max": None}, {"erros_max": 2}, tirados=t) == {"erros_max": 2} and t == []
    try:
        mesclar_criterios({}, {"desvio_medo_max_ms": 40})
        raise AssertionError("critério com nome errado deveria dar erro")
    except ValueError as e:
        assert "desvio_medo_max_ms" in str(e)


@teste
def t_criterio_null_no_terminal():
    """`--criterios '{"legato_min_pct": null}'` no terminal: tira (também o padrão do avaliador); nome errado = erro."""
    import piano as P
    from exercicios import construir_escala
    ex = construir_escala("C", maos="MD", figura="e", bpm=60)
    ex["criterios"] = dict(ex["criterios"], legato_min_pct=80)
    ex["criterios"] = P.criterios_do_terminal(ex["criterios"], '{"legato_min_pct": null, "duracao_min_pct": null}', ex)
    assert "legato_min_pct" not in ex["criterios"] and set(ex["criterios_tirados"]) == {"legato_min_pct",
                                                                                         "duracao_min_pct"}
    evs, gr = simular(ex, jitter_ms=5, semente=1)
    assert "duracao_min_pct" not in avaliar(ex, evs, gr)["criterios"]
    tirados = []
    crit = P.criterios_do_terminal({"faltas_max": 0, "duracao_min_pct": 85}, '{"duracao_min_pct": null}',
                                   tirados=tirados)
    assert crit == {"faltas_max": 0} and tirados == ["duracao_min_pct"]
    for ruim in ('{"xyz": 1}', "{nao é json"):
        try:
            P.criterios_do_terminal({}, ruim)
            raise AssertionError(ruim)
        except SystemExit as e:
            assert "--criterios" in str(e), e
    # teoria: o padrão da sessão também respeita o tirado
    import teoria_quiz as Q
    s = Q.Sessao([], {"acerto_min_pct": 90, "tempo_medio_max_s": 4.0}, tirados=["tempo_medio_max_s"])
    assert s.crit == {"acerto_min_pct": 90}, s.crit


@teste
def t_criterio_null_pagina_plano_e_avulso():
    """O plano da aula 5 roda na página com a habilidade: a sessão grava ESC-02 e a régua não tem legato; o
    avulso (`professor abrir --exercicio`) faz o mesmo."""
    with _pagina_com_planos(18816) as (P, url, req, PL):
        (PL.PLANOS / "t-staccato.json").write_text(_json.dumps({
            "titulo": "Sol staccato", "habilidade": "ESC-02", "degrau": "D2",
            "etapas": [{"titulo": "Staccato", "rodadas": 1, "min_aprovadas": 1,
                        "exercicio": {"modo": "tecnica", "comando": _STACCATO_SOL.replace("60", "200")},
                        "criterios": _TIRA_LEGATO}]}), encoding="utf-8")
        r = req("/api/professor/abrir", {"plano": "t-staccato"})
        assert r.get("ok"), r
        res = _rodada(req, {"jitter_ms": 5})
        nomes = [c["nome"] for c in res["tecnica"]["criterios"]]
        assert "legato_min_pct" not in nomes and "staccato_min_pct" in nomes, nomes
        rod = _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))
        assert rod["habilidade"] == "ESC-02", rod.get("habilidade")
        assert "legato_min_pct" not in rod["exercicio"]["criterios"]
        assert "legato_min_pct" not in rod["avaliacao"]["criterios"]
        sess = _json.loads((P.RAIZ / res["plano_fim"]["arquivo"]).read_text(encoding="utf-8"))
        assert sess["etapas"][0]["habilidade"] == "ESC-02", sess["etapas"][0]
        # avulso, com o null no JSON da etapa
        r = req("/api/professor/abrir", {"etapa": {"titulo": "Staccato avulso", "rodadas": 1, "habilidade": "ESC-02",
                                                   "exercicio": {"modo": "tecnica",
                                                                 "comando": _STACCATO_SOL.replace("60", "200")},
                                                   "criterios": _TIRA_LEGATO}})
        assert r.get("ok"), r
        res = _rodada(req, {"jitter_ms": 5})
        assert "legato_min_pct" not in [c["nome"] for c in res["tecnica"]["criterios"]]
        assert _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))["habilidade"] == "ESC-02"
        # sem o null: recusado antes de abrir
        r = req("/api/professor/abrir", {"etapa": {"titulo": "x", "rodadas": 1, "habilidade": "ESC-02",
                                                   "exercicio": {"modo": "tecnica", "comando": _STACCATO_SOL}}})
        assert not r.get("ok") and "legato_min_pct" in _json.dumps(r, ensure_ascii=False), r


# ---------------------------------------------------------------- escala: --oitava e --inicio (variações de D2)
def _escala_cli(comando):
    import piano as P
    return P.ex_escala(_parse_cli(comando))


def _nd(ex, mao):
    return [f"{n['nome']}/{n['dedo']}" for n in ex["notas"] if n["mao"] == mao]


@teste
def t_escala_inicio_notas_dedos_titulo():
    """O dedo fica preso à nota (dedilhado contínuo de 2 oitavas, sem o 5º dos extremos); 1ª nota = a do grau mais
    perto da tônica de sempre; sobe até a mesma nota e desce."""
    ex = _escala_cli("escala --tom C --maos MD --inicio 5")
    assert _nd(ex, "MD") == ["G3/2", "A3/3", "B3/4", "C4/1", "D4/2", "E4/3", "F4/1", "G4/2",
                             "F4/1", "E4/3", "D4/2", "C4/1", "B3/4", "A3/3", "G3/2"], _nd(ex, "MD")
    assert ex["titulo"] == "Escala de Dó maior — mão direita — 1 oitava — começando no Sol — ♩=60 em colcheias"
    ex = _escala_cli("escala --tom G --maos ME --inicio 4")
    assert _nd(ex, "ME")[:8] == ["C4/2", "D4/1", "E4/3", "F#4/2", "G4/1", "A4/4", "B4/3", "C5/2"], _nd(ex, "ME")
    assert _nd(ex, "ME")[8:] == _nd(ex, "ME")[:7][::-1] and "começando no Dó" in ex["titulo"]
    ex = _escala_cli("escala --tom G --maos MD --inicio 5")
    assert [n["nome"] for n in ex["notas"]][:8] == ["D4", "E4", "F#4", "G4", "A4", "B4", "C5", "D5"]
    # MJ: as duas mãos no mesmo grau, uma oitava entre elas; 2 oitavas; figura/articulação/dinâmica passam
    ex = _escala_cli("escala --tom G --maos MJ --inicio 2 --oitavas 2 --figura q --articulacao staccato "
                     "--dinamica p-f")
    md, me = _nd(ex, "MD"), _nd(ex, "ME")
    assert len(md) == len(me) == 29 and md[0] == "A4/2" and me[0] == "A3/4" and md[14] == "A6/2", (md[:3], me[:3])
    assert {n["art"] for n in ex["notas"]} == {"st"} and [s["tipo"] for s in ex["dinamicas"]] == ["p", "f"]
    assert ex["params"]["inicio"] == 2 and "começando no Lá" in ex["titulo"]
    # Fá maior MD (padrão próprio): Sib = 4, Dó = 1
    assert _nd(_escala_cli("escala --tom F --maos MD --inicio 4"), "MD")[:3] == ["Bb4/4", "C5/1", "D5/2"]


@teste
def t_escala_oitava_e_inicio_1_identico():
    import json as J
    ex = _escala_cli("escala --tom C --maos MJ --oitava 5")
    assert [n["nome"] for n in ex["notas"] if n["mao"] == "MD"][:8] == [f"{x}5" for x in "CDEFGAB"] + ["C6"]
    assert [n["nome"] for n in ex["notas"] if n["mao"] == "ME"][0] == "C4" and " — Dó5 — " in ex["titulo"]
    assert _nd(ex, "MD") == [x.replace("4/", "5/").replace("5/5", "6/5") for x in
                             _nd(_escala_cli("escala --tom C --maos MJ"), "MD")]      # mesmos dedos
    ex = _escala_cli("escala --tom G --maos MD --oitava 5")
    assert ex["notas"][0]["nome"] == "G5" and " — Sol5 — " in ex["titulo"]
    ex = _escala_cli("escala --tom C --maos MD --inicio 5 --oitava 4")
    assert ex["notas"][0]["nome"] == "G4" and "começando no Sol4" in ex["titulo"]
    for c in ("escala --tom C --maos MD", "escala --tom G --maos MJ --oitavas 2 --figura q --articulacao staccato",
              "escala --tom F --maos ME --dinamica p-f", "escala --tipo arpejo --tom G --maos MJ",
              "escala --tipo pentacorde --tom C --maos MJ --movimento contrario"):
        assert J.dumps(_escala_cli(c), sort_keys=True) == J.dumps(_escala_cli(c + " --inicio 1"), sort_keys=True), c
    # erros claros
    for c, trecho in (("escala --tom C --maos MD --oitava 2", "grave demais"),
                      ("escala --tom C --maos ME --oitava 6", "agudo demais"),
                      ("escala --tom C --maos MD --oitava 8", "fora do piano"),
                      ("escala --tom G --maos ME --oitava 0", "fora do piano"),
                      ("escala --tipo arpejo --inicio 3", "só vale para escala"),
                      ("escala --maos MJ --movimento contrario --inicio 2", "contrario")):
        try:
            _escala_cli(c)
            raise AssertionError(f"deveria recusar: {c}")
        except ValueError as e:
            assert trecho in str(e), (c, e)
    err = io.StringIO()
    with _ctx.redirect_stderr(err):
        try:
            _parse_cli("escala --inicio 8")
            raise AssertionError("--inicio 8 deveria ser recusado")
        except SystemExit:
            pass


@teste
def t_escala_inicio_na_pagina_plano_e_avaliacao():
    """O mesmo texto de comando na página e nos planos; polegar e legato continuam medidos."""
    import random
    import planos as PL
    import web as W
    from avaliador import avaliar
    c = "escala --tom C --maos MD --figura e --bpm 60 --inicio 5"
    modo, ex = W.novo_exercicio({"modo": "tecnica", "comando": c, "habilidade": "ESC-01"})
    assert ex["titulo"] == _escala_cli(c)["titulo"] and _nd(ex, "MD") == _nd(_escala_cli(c), "MD")
    assert ex["criterios"]["legato_min_pct"] == 80
    evs, gr = simular(ex, jitter_ms=5, semente=3)
    av = avaliar(ex, evs, gr)
    assert av["aprovado"], av["criterios"]
    pas = av["dedilhado"]["passagens"]
    assert {(p["nota"], p["dedos"]) for p in pas} >= {("Dó4", "4→1"), ("Fá4", "3→1"), ("Mi4", "1→3"), ("Si3", "1→4")}, pas
    construir = lambda par: W.novo_exercicio(par, random.Random(0))       # noqa: E731
    for cmd in (c, "escala --tom G --maos MJ --figura e --bpm 60 --oitava 5"):
        d = PL.normalizar({"titulo": "t", "etapas": [{"exercicio": {"modo": "tecnica", "comando": cmd}}]}, "t")
        assert PL.validar(d, construir) == [], cmd
    d = PL.normalizar({"titulo": "t", "etapas": [{"exercicio": {"modo": "tecnica",
                                                                 "comando": "escala --maos MD --oitava 1"}}]}, "t")
    erros = PL.validar(d, construir)
    assert len(erros) == 1 and "grave demais" in erros[0], erros


# ---------------------------------------------------------------- catálogo: notas de cada compasso
def _peca_sintetica(pasta):
    """4/4, 4 compassos. MD: c.1 pausa + Dó Mi Fá; c.2 Ré mínima + Sol ligado ao c.3; c.3 Lá; c.4 = c.1.
    ME: Dó2 semibreve em todos (baixo sobe uma oitava, como na página)."""
    md = [(1, 1, 60), (2, 1, 64), (3, 1, 65), (4, 2, 62), (6, 4, 67), (10, 2, 69), (13, 1, 60), (14, 1, 64),
          (15, 1, 65)]
    notas = [{"b": b, "d": d, "p": p, "mao": "MD"} for b, d, p in md]
    notas += [{"b": 4 * k, "d": 4, "p": 36, "mao": "ME"} for k in range(4)]
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "teste-sintetica.json").write_text(_json.dumps({
        "id": "teste-sintetica", "titulo": "Peça sintética", "compasso": "4/4", "bpm": 80,
        "tonalidade": {"armadura": "C"}, "analise": {"n_compassos": 4}, "notas": sorted(notas, key=lambda n: n["b"])}),
        encoding="utf-8")


@teste
def t_catalogo_notas_por_compasso():
    import tempfile
    from pathlib import Path
    import musicas as MU
    antigo = MU.MUS
    with tempfile.TemporaryDirectory() as tmp:
        MU.MUS = Path(tmp) / "pecas"
        try:
            _peca_sintetica(MU.MUS)
            r = MU.notas_por_compasso("teste-sintetica", ("MD", "ME"))
            md = {ln["c"]: ln for v in r["vozes"] if v["voz"] == "MD" for ln in v["compassos"]}
            me = {ln["c"]: ln for v in r["vozes"] if v["voz"] == "ME" for ln in v["compassos"]}
            assert md[1]["texto"] == "𝄽 ♩  Dó4 ♩  Mi4 ♩  Fá4 ♩", md[1]["texto"]            # pausa aparece
            assert md[2]["texto"] == "Ré4 𝅗𝅥  Sol4 𝅗𝅥~", md[2]["texto"]                      # ligadura para o c.3
            assert md[3]["texto"] == "~Sol4 𝅗𝅥  Lá4 𝅗𝅥", md[3]["texto"]
            assert md[3]["itens"][0]["liga_antes"] and md[2]["itens"][1]["liga_depois"]
            assert md[4]["igual_a"] == 1 and md[2]["igual_a"] is None and md[3]["igual_a"] is None
            assert me[1]["texto"] == "Dó2 𝅝" and [me[c]["igual_a"] for c in (1, 2, 3, 4)] == [None, 1, 1, 1]
            txt = MU.texto_notas_por_compasso(r)
            assert "  c.4   MD  𝄽 ♩  Dó4 ♩  Mi4 ♩  Fá4 ♩   (= c.1)" in txt, txt
            assert txt.index("c.1   MD") < txt.index("c.1   ME") < txt.index("c.2   MD")       # por compasso
            # trecho: só os compassos pedidos, mas a repetição olha os anteriores
            r = MU.notas_por_compasso("teste-sintetica", ("MD",), "3-4")
            assert [ln["c"] for ln in r["vozes"][0]["compassos"]] == [3, 4]
            assert r["vozes"][0]["compassos"][1]["igual_a"] == 1
            # baixo: a oitava que a página usa (Dó2 → Dó3), e o texto avisa; MJ = MD + ME
            r = MU.notas_por_compasso("teste-sintetica", ("baixo",))
            assert r["vozes"][0]["oitava_ajustada"] == 1 and r["vozes"][0]["compassos"][0]["texto"] == "Dó3 𝅝"
            assert "baixo: oitava ajustada +1" in MU.texto_notas_por_compasso(r)
            ex = MU.trecho({"musica": "teste-sintetica", "voz": "baixo", "compassos": "1-4"})
            assert {n["p"] for n in ex["notas"]} == {48} and "oitava ajustada" in ex["titulo"]
            assert [v["voz"] for v in MU.notas_por_compasso("teste-sintetica", ("MJ",))["vozes"]] == ["MD", "ME"]
            for vozes, comp, trecho_erro in ((("xyz",), None, "desconhecida"), (("MD",), "3-9", "fora da música")):
                try:
                    MU.notas_por_compasso("teste-sintetica", vozes, comp)
                    raise AssertionError((vozes, comp))
                except ValueError as e:
                    assert trecho_erro in str(e), e
            # CLI
            import piano as P
            args = P.construir_parser().parse_args(["catalogo", "--mostrar", "teste-sintetica", "--notas",
                                                    "--compassos", "1-2"])
            with _ctx.redirect_stdout(io.StringIO()) as out:
                args.func(args, {})
            assert "c.2   MD  Ré4 𝅗𝅥  Sol4 𝅗𝅥~" in out.getvalue() and "c.3" not in out.getvalue(), out.getvalue()
        finally:
            MU.MUS = antigo


# ---------------------------------------------------------------- regra de andamento nos planos (item 1b)
def _rods(seq, bpms=None):
    return [{"aprovado": c == "o", "bpm": (bpms[i] if bpms else None)} for i, c in enumerate(seq)]


@teste
def t_andamento_regra_pura():
    import planos as PL
    a = {"ini": 48, "alvo": 60, "passo": 4}
    assert PL.andamento_estado(a, [])["bpm"] == 48
    assert PL.andamento_estado(a, _rods("ooo"))["trilha"] == [48, 48, 52]           # 3 limpas → +4
    assert PL.andamento_estado(a, _rods("ooooo"))["bpm"] == 52                       # contador zera ao subir
    assert PL.andamento_estado(a, _rods("o" * 9))["bpm"] == 60
    assert PL.andamento_estado(a, _rods("o" * 15))["bpm"] == 60                      # nunca passa do alvo
    assert PL.andamento_estado(a, _rods("xx"))["trilha"] == [48, 44]                 # 2 falhas → −4
    assert PL.andamento_estado(a, _rods("x" * 20))["bpm"] == 36                      # piso padrão = ini − 3 passos
    assert PL.andamento_estado(dict(a, piso=46), _rods("xxxx"))["bpm"] == 46
    assert PL.andamento_estado(a, _rods("oxoxoxox"))["bpm"] == 48                    # alternando não mexe
    assert PL.andamento_estado(a, _rods("ooxooo"))["bpm"] == 52                      # falha quebra a sequência
    assert PL.andamento_estado({"alvo": 80}, [])["bpm"] == 56                        # ini padrão = 70% do alvo
    st = PL.andamento_estado(a, _rods("ooooo", [56, 60, 60, 52, 60]))
    assert st["aprovadas_no_alvo"] == 3 and st["bpm_max_aprovado"] == 60


@teste
def t_andamento_etapa_so_aprova_no_alvo():
    import planos as PL
    p = PL.normalizar({"etapas": [{"exercicio": {"modo": "leitura"}, "andamento": {"ini": 52, "alvo": 60}}]}, "x")
    e = p["etapas"][0]
    assert e["ate_aprovar"] and e["min_aprovadas"] == 3 and e["max_rodadas"] == 30
    abaixo = _rods("oooooo", [52, 52, 52, 56, 56, 56])
    st = PL.estado_etapa(e, abaixo)
    assert not st["passou"] and not st["concluida"] and st["aprovadas"] == 0 and st["andamento"]["bpm"] == 60
    st = PL.estado_etapa(e, abaixo + _rods("oxoo", [60, 60, 60, 60]))
    assert st["passou"] and st["concluida"] and st["aprovadas"] == 3
    p2 = PL.normalizar({"etapas": [{"exercicio": {"modo": "leitura"}, "andamento": {"ini": 52, "alvo": 60},
                                    "max_rodadas": 4}]}, "y")
    st = PL.estado_etapa(p2["etapas"][0], _rods("oooo", [52, 52, 52, 56]))
    assert st["concluida"] and not st["passou"]
    v = PL.veredito(p2, [_rods("oooo", [52, 52, 52, 56])])
    assert not v["aprovado"] and v["motivos"]
    assert "♩=60" in PL.descrever_aceite(p)[0] and "+4" in PL.descrever_aceite(p)[0]


@teste
def t_andamento_validacao_e_estimativa():
    import planos as PL
    import web as W
    construir = lambda par: W.novo_exercicio(par)            # noqa: E731

    def erros(etapa):
        try:
            return PL.validar(PL.normalizar({"etapas": [etapa]}, "z"), construir)
        except ValueError as e:                              # andamento inválido já trava ao carregar
            return [str(e)]
    tec = {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 60"}
    assert erros({"exercicio": tec, "andamento": {"ini": 48, "alvo": 60}}) == []
    assert any("ini" in m for m in erros({"exercicio": tec, "andamento": {"ini": 70, "alvo": 60}}))
    assert any("notas" in m for m in erros({"exercicio": {"modo": "notas"}, "andamento": {"alvo": 60}}))
    assert any("alvo" in m for m in erros({"exercicio": tec, "andamento": {"ini": 50}}))
    assert any("piso" in m for m in erros({"exercicio": tec, "andamento": {"ini": 50, "alvo": 60, "piso": 55}}))
    com = PL.estimar(PL.normalizar({"etapas": [{"exercicio": tec, "andamento": {"ini": 48, "alvo": 60}}]}, "a"),
                     {"fator": 1.0, "amostras": 0})
    sem = PL.estimar(PL.normalizar({"etapas": [{"exercicio": tec, "rodadas": 3}]}, "b"), {"fator": 1.0, "amostras": 0})
    assert com["total_s"] > sem["total_s"] > 3 * 8, (com, sem)      # escala de 1 oitava ♩=60: ~12 s por rodada


@teste
def t_plano_com_andamento_simulado():
    import planos as PL
    with _pagina_simulada(18767) as (P, url, req):
        antigo = (PL.PLANOS, PL.GRAV)
        PL.PLANOS, PL.GRAV = P.RAIZ / "planos", P.GRAV
        PL.PLANOS.mkdir()
        try:
            (PL.PLANOS / "t-andamento.json").write_text(_json.dumps({
                "titulo": "Pentacorde subindo o ♩", "habilidade": "TEC-01",
                "etapas": [{"titulo": "Pentacorde", "min_aprovadas": 2,
                            "exercicio": {"modo": "tecnica",
                                          "comando": "escala --tipo pentacorde --tom C --maos MD --figura e "
                                                     "--articulacao legato"},
                            "andamento": {"ini": 200, "alvo": 208, "passo": 8, "limpas": 2, "falhas": 2}}]}),
                encoding="utf-8")
            assert req("/api/plano/iniciar", {"id": "t-andamento"})["plano"]
            roteiro = "ooxxoooo"
            esperado = [200, 200, 208, 208, 200, 200, 208, 208]
            vistos = []
            for c in roteiro:
                r = req("/api/novo", {})
                vistos.append(r["ex"]["bpm"])
                res = _rodada(req, {"jitter_ms": 4} if c == "o" else {"jitter_ms": 4, "erradas": {"2": 1}})
                assert res["aprovado"] == (c == "o"), (c, res["observacoes"])
            assert vistos == esperado, vistos
            fim = res["plano_fim"]
            assert fim["veredito"]["aprovado"] and fim["status"] == "concluida", fim
            d = _json.loads((P.RAIZ / fim["arquivo"]).read_text(encoding="utf-8"))
            ve = d["etapas"][0]["veredito"]
            assert ve["andamento"]["aprovadas_no_alvo"] == 2 and ve["andamento"]["trilha"][-1] == 208
            assert [r["bpm"] for r in d["etapas"][0]["rodadas"]] == esperado
        finally:
            PL.PLANOS, PL.GRAV = antigo


@teste
def t_todos_os_planos_do_professor_validam():
    import random
    import planos as PL
    import web as W
    ids = [f.stem for f in PL.PLANOS.glob("*.json")]
    assert {"exemplo-tec-01-pentacordes", "exemplo-esc-01-do-maior"} <= set(ids), ids
    for ident in ids:
        d = PL.carregar(ident)
        assert PL.validar(d, lambda par: W.novo_exercicio(par, random.Random(0))) == [], ident
        assert PL.estimar(d, {"fator": 1.0, "amostras": 0})["total_s"] > 0, ident
    d = PL.carregar("exemplo-esc-01-do-maior")
    assert all(e["andamento"]["alvo"] == 60 and e["ate_aprovar"] for e in d["etapas"])


# ---------------------------------------------------------------- teoria no piano (item 2a)
def _toc(ps, t0=0.0, dt=0.0):
    return [{"t": t0 + k * dt, "p": p} for k, p in enumerate(ps)]


@teste
def t_teoria_respostas_certas():
    import teoria_quiz as Q
    from teoria import ler_nota
    casos = [("triade", "D4", {"qualidade": "m"}, "Ré–Fá–Lá", [62, 65, 69]),
             ("triade", "B3", {"qualidade": "M"}, "Si–Ré♯–Fá♯", [59, 63, 66]),
             ("passo", "E4", {"passo": 1}, "Fá4", [65]),
             ("passo", "C4", {"passo": 1}, "Dó♯4/Ré♭4", [61]),
             ("passo", "F4", {"passo": 2, "direcao": "abaixo"}, "Ré♯4/Mi♭4", [63]),
             ("passo", "B4", {"passo": 1}, "Dó5", [72]),
             ("intervalo", "Ab3", {"intervalo": "3M"}, "Dó4", [60]),
             ("intervalo", "E4", {"intervalo": "5J"}, "Si4", [71]),
             ("intervalo", "B3", {"intervalo": "2m"}, "Dó4", [60]),
             ("escala", "D4", {}, "Ré Mi Fá♯ Sol Lá Si Dó♯ Ré", [62, 64, 66, 67, 69, 71, 73, 74]),
             ("escala", "F4", {}, "Fá Sol Lá Si♭ Dó Ré Mi Fá", [65, 67, 69, 70, 72, 74, 76, 77])]
    for tipo, raiz, k, resp, esperado in casos:
        p = Q.pergunta(tipo, ler_nota(raiz), **k)
        assert p["resposta"] == resp and p["esperado"] == esperado, (tipo, raiz, p["resposta"], p["esperado"])
        dt = 0.01 if tipo == "triade" else 0.4
        assert Q.corrigir(p, _toc(esperado, dt=dt))["status"] == "certo", (tipo, raiz)
    p = Q.pergunta("triade", ler_nota("D4"), qualidade="m")
    assert Q.corrigir(p, _toc([50, 53, 57], dt=0.01))["status"] == "certo"            # outra oitava vale
    p = Q.pergunta("escala", ler_nota("D4"))
    assert Q.corrigir(p, _toc([50, 52, 54, 55, 57, 59, 61, 62], dt=0.3))["status"] == "certo"
    assert Q.corrigir(p, _toc([62, 64, 66], dt=0.3))["status"] == "esperando"
    p = Q.pergunta("passo", ler_nota("C4"), passo=1)
    assert Q.corrigir(p, _toc([61]))["status"] == "certo"                              # Dó♯ = Ré♭ pela tecla


@teste
def t_teoria_correcao_rigorosa():
    import teoria_quiz as Q
    from teoria import ler_nota
    re_m = Q.pergunta("triade", ler_nota("D4"), qualidade="m")
    r = Q.corrigir(re_m, _toc([62, 66, 69], dt=0.01))                                  # Ré maior no lugar de Ré menor
    assert r["status"] == "errado" and "Fá♯" in r["motivo"] and "faltou Fá" in r["motivo"], r
    r = Q.corrigir(re_m, _toc([62, 65, 69, 74], dt=0.01))                              # Ré dobrado
    assert r["status"] == "errado" and "4 notas" in r["motivo"], r
    r = Q.corrigir(re_m, _toc([65, 69, 74], dt=0.01))                                  # 1ª inversão
    assert r["status"] == "errado" and "invertida" in r["motivo"] and "Ré embaixo" in r["motivo"], r
    livre = Q.pergunta("triade", ler_nota("D4"), qualidade="m", fundamental=False)
    assert Q.corrigir(livre, _toc([65, 69, 74], dt=0.01))["status"] == "certo"         # se o professor liberar
    r = Q.corrigir(re_m, _toc([62, 65, 69], dt=0.5))                                    # arpejado
    assert r["status"] == "errado" and "juntas" in r["motivo"], r
    ok = Q.corrigir(re_m, _toc([62, 65, 69], dt=0.03))
    assert ok["status"] == "certo" and ok["espalhamento_ms"] == 60
    assert Q.corrigir(re_m, _toc([62, 65]), agora=0.1)["status"] == "esperando"         # janela ainda aberta
    r = Q.corrigir(re_m, _toc([62, 65]), agora=0.5)
    assert r["status"] == "errado" and "faltou Lá" in r["motivo"], r
    p = Q.pergunta("escala", ler_nota("D4"))
    r = Q.corrigir(p, _toc([62, 64, 66, 67, 69, 71, 72], dt=0.3))                      # Dó no lugar de Dó♯
    assert r["status"] == "errado" and r["motivo"].startswith("7ª nota") and "Dó♯" in r["motivo"] \
        and "um tom" in r["motivo"], r
    r = Q.corrigir(p, _toc([64, 66], dt=0.3))
    assert r["status"] == "errado" and "começou em Mi" in r["motivo"], r
    p = Q.pergunta("passo", ler_nota("E4"), passo=1)
    r = Q.corrigir(p, _toc([66]))
    assert r["status"] == "errado" and "2 semitons acima" in r["motivo"] and "era Fá4" in r["motivo"], r


@teste
def t_teoria_sorteio():
    import random
    import teoria_quiz as Q
    a = Q.gerar(["passo", "triade", "escala", "intervalo"], 30, random.Random(5))
    b = Q.gerar(["passo", "triade", "escala", "intervalo"], 30, random.Random(5))
    assert [x["texto"] for x in a] == [x["texto"] for x in b]                          # determinístico
    assert all(x["texto"] != y["texto"] for x, y in zip(a, a[1:]))                    # nunca repete em seguida
    assert {x["tipo"] for x in a} == set(Q.TIPOS)
    uma = Q.gerar(["triade"], 3, random.Random(1), raizes=["D"], qualidades=("m",))      # não trava
    assert [x["texto"] for x in uma] == ["Toque a tríade de Ré menor (estado fundamental)"] * 3
    so = Q.gerar(["triade"], 12, random.Random(1), qualidades=("m",))
    assert all("menor" in x["texto"] for x in so)
    for x in a:                                                                        # resposta certa passa sempre
        dt = 0.01 if x["tipo"] == "triade" else 0.4
        assert Q.corrigir(x, _toc(Q.resposta_certa(x), dt=dt))["status"] == "certo", x["texto"]


@teste
def t_teoria_sessao_tempo_e_janela():
    import teoria_quiz as Q
    from teoria import ler_nota
    ps = [Q.pergunta("triade", ler_nota("D4"), qualidade="m"), Q.pergunta("passo", ler_nota("E4"), passo=1)]
    s = Q.Sessao(ps, inicio=10.0)
    assert s.receber(12.0, 62) is None and s.receber(12.02, 65) is None and s.receber(12.04, 69) is None
    assert s.tick(12.2) is None                                       # janela do acorde ainda aberta
    r = s.tick(12.31)
    assert r["evento"] == "certo" and s.idx == 1 and s.marcas[0]["tempo_s"] == 2.0
    assert s.receber(12.35, 74) is None                               # resto do acorde: ignorado
    r = s.receber(14.0, 66)
    assert r["evento"] == "errado" and s.idx == 1 and len(s.marcas[1]["tentativas"]) == 1
    r = s.receber(15.0, 65)
    assert r["evento"] == "certo" and s.fim and s.marcas[1]["status"] == "corrigida"
    assert s.marcas[1]["tempo_s"] == round(15.0 - 12.31, 2)          # desde que a pergunta apareceu
    res = s.resultado()
    assert res["acerto_pct"] == 50.0 and not res["aprovado"] and res["erradas"] == 1
    assert any("2 semitons" in o for o in res["observacoes"]), res["observacoes"]
    s = Q.Sessao(ps[:1], {"tempo_medio_max_s": 1.0}, inicio=0.0)     # certo, mas devagar: reprova pelo tempo
    s.receber(3.0, 62); s.receber(3.0, 65); s.receber(3.0, 69); s.tick(3.4)   # noqa: E702
    res = s.resultado()
    assert res["acerto_pct"] == 100 and not res["aprovado"] and not res["criterios"]["tempo_medio_max_s"]["ok"]
    s = Q.Sessao(ps, inicio=0.0)
    assert "Parou antes do fim (0/2)." in s.resultado()["observacoes"] and not s.resultado()["aprovado"]


@teste
def t_teoria_no_terminal_com_piano_simulado():
    import web as W
    with _raiz_temporaria() as P:
        ent = W.EntradaSimulada()
        antigo = P.abrir_entrada
        P.abrir_entrada = lambda cfg: ent
        try:
            evs, t = [], 0.6
            for alturas, dt in (([62, 65, 69], 0.01), ([62, 66, 69], 0.01), ([62, 65, 69], 0.01)):
                for k, a in enumerate(alturas):
                    evs += [{"t": t + k * dt, "tipo": "on", "nota": a, "vel": 64, "canal": 0},
                            {"t": t + k * dt + 0.1, "tipo": "off", "nota": a, "vel": 0, "canal": 0}]
                t += 0.9
            ent.agendar(evs)
            args = P.construir_parser().parse_args(["teoria", "--tipos", "triade", "--raizes", "D", "--qualidades", "m",
                                                    "--n", "2", "--ja", "--sem-limpar", "--curto", "--semente", "1",
                                                    "--habilidade", "TEO-02"])
            with _ctx.redirect_stdout(io.StringIO()) as out:
                args.func(args, {})
        finally:
            P.abrir_entrada = antigo
        txt = out.getvalue()
        assert "✗ tocou Ré4–Fá♯4/Sol♭4–Lá4" in txt and "RESULTADO: ainda não" in txt, txt
        arq = sorted(P.GRAV.glob("*/*teoria*.json"))[-1]
        d = _json.loads(arq.read_text(encoding="utf-8"))
        assert (d["tipo"], d["habilidade"]) == ("teoria", "TEO-02") and d["avaliacao"]["acerto_pct"] == 50.0
        assert [m["status"] for m in d["respostas"]] == ["ok", "corrigida"]
        assert "Teoria no piano (triade): 1/2 certas de primeira" in P._texto_registro(d)


@teste
def t_pagina_teoria_simulada():
    with _pagina_simulada(18768) as (P, url, req):
        r = req("/api/novo", {"modo": "teoria", "tipos": "nada"})
        assert "tipo de pergunta desconhecido" in r.get("erro", ""), r
        r = req("/api/novo", {"modo": "teoria", "tipos": "triade", "n": 3, "qualidades": "m", "raizes": "D",
                              "habilidade": "TEO-02"})
        assert r["ex"]["modo"] == "teoria" and len(r["ex"]["perguntas"]) == 3 and r["ex"]["notas"] == []
        assert "na teoria não tem Ouvir" in req("/api/ouvir", {}).get("erro", "")
        res = _rodada(req, {"teoria": [["certa"], ["certa"], ["certa"]], "pausa_s": 0.6})
        assert res["aprovado"] and res["acerto_pct"] == 100 and res["tempo_medio_s"] < 1.5, res
        res = _rodada(req, {"teoria": [["certa"], [[62, 66, 69], "certa"], [[65, 69, 74], "certa"]], "pausa_s": 0.6})
        assert not res["aprovado"] and res["acerto_pct"] == 33.3, res
        assert [m["status"] for m in res["marcas"]] == ["ok", "corrigida", "corrigida"]
        assert "invertida" in res["marcas"][2]["tentativas"][0]["motivo"]
        d = _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))
        assert (d["tipo"], d["origem"], d["habilidade"]) == ("teoria", "web", "TEO-02")
        g = req("/api/gravacao?arquivo=" + res["arquivo"])
        assert g["ex"]["modo"] == "teoria" and g["resultado"]["marcas"][1]["status"] == "corrigida"
        fim = req("/api/sessao/fim", {})
        assert fim["resumo"]["rodadas"] == 2 and fim["resumo"]["aprovadas"] == 1
        sess = _json.loads((P.RAIZ / fim["arquivo"]).read_text(encoding="utf-8"))
        assert sess["modo"] == "teoria" and sess["titulo"].startswith("Teoria no piano")
        assert "certas de primeira" in P._texto_registro(sess) and "s/pergunta" in P._texto_registro(sess)


@teste
def t_notas_juntas_gerador():
    import random as _r
    from exercicios import juntar_notas, sortear_nomes, construir_leitura, gerar_leitura, notas_da_faixa
    rng = _r.Random(7)
    for arm in ("C", "G", "D", "A", "E", "F", "Bb", "Eb"):
        escala = {m for m, _n in notas_da_faixa(60, 79, arm)}
        for juntas, tam in (("2", {2}), ("3", {3}), ("23", {2, 3}), ("123", {1, 2, 3})):
            nomes, a = sortear_nomes(12, 60, 79, 2, arm, rng)
            toks = juntar_notas(nomes, juntas, 60, 79, a, rng)
            ex = construir_leitura(" ".join(t + "/q" for t in toks), "4/4", 60, armadura=a)
            assert not ex["avisos"], ex["avisos"]
            por_b = {}
            for n in ex["notas"]:
                por_b.setdefault(n["b"], []).append(n["p"])
            assert {len(v) for v in por_b.values()} <= tam, (arm, juntas, toks)
            assert all(59 <= p <= 80 and p in escala for v in por_b.values() for p in v), (arm, toks)  # armadura: ±1 semitom
            if juntas != "123":
                assert {len(v) for v in por_b.values()} == tam or juntas == "23", (juntas, toks)
    toks = juntar_notas(["C4"] * 6, "123", 60, 79, "C", _r.Random(1))
    assert any(t.startswith("[") for t in toks), toks          # mistura garante ao menos um grupo
    assert juntar_notas(["C4", "D4"], "1", 60, 79) == ["C4", "D4"]
    linha, _c = gerar_leitura(2, 60, 79, "4/4", 2, 2, _r.Random(3), "Bb", "3")
    assert all(t.startswith(("[", "r/", "|")) for t in linha.split()), linha


@teste
def t_pagina_notas_duplas_e_triplas_simulada():
    with _pagina_simulada(18771) as (P, url, req):
        assert "juntas inválido" in req("/api/novo", {"modo": "notas", "juntas": "9"}).get("erro", "")
        r = req("/api/novo", {"modo": "notas", "faixa": "sol-basica", "n": 4, "juntas": "3", "acidentes": "G"})
        ex = r["ex"]
        assert "só triplas" in ex["titulo"] and "Sol maior" in ex["titulo"], ex["titulo"]
        grupos = {}
        for n in ex["notas"]:
            grupos.setdefault(n["b"], []).append(n["p"])
        gs = list(grupos.values())
        assert len(gs) == 4 and all(len(g) == 3 for g in gs), gs
        res = _rodada(req, {"notas": [["certa"]] * 4, "pausa_s": 0.3})
        assert res["aprovado"] and res["acerto_pct"] == 100 and res["notas"]["total"] == 4, res
        assert all(m["status"] == "ok" for m in res["marcas"])
        errada = gs[1][:2] + [gs[1][2] + 1]
        res = _rodada(req, {"notas": [["certa"], [gs[1][:2], errada, "certa"], ["certa"], ["certa"]], "pausa_s": 0.3})
        assert not res["aprovado"] and res["acerto_pct"] == 75, res
        m = res["marcas"]
        assert [x["status"] for x in m[3:6]] == ["corrigida"] * 3 and m[4]["parte_de"] == 3 and m[5]["parte_de"] == 3
        assert len(m[3]["tentativas"]) == 2 and m[3]["tentativas"][0].count("+") == 1, m[3]
        assert m[3]["alvo"].count("+") == 2 and m[4]["tempo_s"] is None
        assert any(o.startswith("Errou:") and "+" in o for o in res["observacoes"]), res["observacoes"]
        import memoria as M
        d = _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))
        e = M.extrair(d)
        assert len(e["erros"]) == 1 and e["erros"][0]["esperada"] == m[3]["alvo"], e["erros"]
        r = req("/api/novo", {"modo": "leitura", "faixa": "sol-basica", "juntas": "12", "nivel": 1, "compassos": 2})
        assert "algumas duplas" in r["ex"]["titulo"], r["ex"]["titulo"]


@teste
def t_catalogo_sem_semana_e_ementa_so_aprovada():
    """O catálogo não tem calendário; a semana vem do ementa.json e só vale depois da aprovação do aluno."""
    import io
    import shutil
    import tempfile
    from contextlib import redirect_stdout
    import progresso as PR
    cat = PR.catalogo()
    assert all("semana" not in c and isinstance(c.get("nivel"), int) for c in cat.values())
    assert "LEI-08" in cat and cat["LEI-08"]["pagina"]["juntas"] == "23"
    d = Path(tempfile.mkdtemp(prefix="ementa-"))
    velhos = (PR.EMENTA, PR.ARQ, PR.MD, PR.CAT_MD)
    try:
        PR.EMENTA, PR.ARQ, PR.MD, PR.CAT_MD = d / "ementa.json", d / "progresso.json", d / "progresso.md", d / "cat.md"
        shutil.copy2(velhos[3], PR.CAT_MD)
        st = PR.carregar()
        assert PR.semana_atual(st, "2026-12-20") is None and PR.semana_da("LEI-02") is None
        PR.gerar_md(st)
        assert "ainda não existe" in PR.MD.read_text(encoding="utf-8")
        assert "| 5 | LEI-08 |" in PR.CAT_MD.read_text(encoding="utf-8")
        PR.EMENTA.write_text(_json.dumps({"inicio": "2026-12-15", "aprovada_em": None,
                                          "semanas": {"LEI-02": 1, "ESC-03": 2, "XXX-99": 3}}), encoding="utf-8")
        assert PR.carregar_ementa() is None                                  # rascunho não vale
        assert any("XXX-99" in p for p in PR.problemas_ementa(_json.loads(PR.EMENTA.read_text()), cat))
        e = {"inicio": "2026-12-15", "aprovada_em": "2026-12-14", "semanas": {"LEI-02": 1, "ESC-03": 2}}
        PR.EMENTA.write_text(_json.dumps(e), encoding="utf-8")
        assert PR.problemas_ementa(e, cat) == []
        assert PR.semana_atual(st, "2026-12-15") == 1 and PR.semana_atual(st, "2026-12-23") == 2
        st["aulas"] = [{"data": "2026-12-14"}]
        buf = io.StringIO()
        with redirect_stdout(buf):
            PR.cmd_hoje(st, type("A", (), {"data": "2026-12-23"})())
        out = buf.getvalue()
        assert "semana 2" in out and "S1 LEI-02" in out and "S2 ESC-03" in out, out
    finally:
        PR.EMENTA, PR.ARQ, PR.MD, PR.CAT_MD = velhos
        shutil.rmtree(d, ignore_errors=True)


@teste
def t_trecho_nao_perde_a_marca_mais_nova():
    """`aula recente` ("o que eu fiz agora?") cortava a marca recém-criada: o fim do trecho vinha do relógio de
    parede (âncoras), que pode ficar uns ms atrás do relógio das marcas. Derrubava testes ao acaso (terminal_fechou,
    exercicio_fim, resposta do aluno)."""
    import aula as A
    from datetime import datetime, timedelta
    ini = (datetime.now() - timedelta(seconds=5.1)).isoformat(timespec="milliseconds")
    d = {"inicio": ini, "estado": "gravando", "duracao_s": 5.2, "ancoras": [[0.0, ini]],
         "eventos": [{"t": 4.0, "tipo": "on", "nota": 60, "vel": 70, "canal": 0},
                     {"t": 4.5, "tipo": "off", "nota": 60, "vel": 0, "canal": 0}],
         "marcas": [{"t": 5.25, "hora": "-", "tipo": "exercicio_fim", "arquivo": "gravacoes/x.json", "aprovado": True}]}
    r = A.trecho(d, s=10)                                   # relógio de parede ≈ 5,1 s; a marca está em 5,25 s
    assert [m["tipo"] for m in r["marcas"]] == ["exercicio_fim"], r["marcas"]
    assert "gravacoes/x.json" in A.texto_trecho(r)


@teste
def t_resumo_aula_compara_o_mesmo_exercicio():
    """Aula 2: o resumo juntou o RIT-00 (terminal, só contagem) com o RIT-01 (página) pelo título e comparou a ÚLTIMA
    tentativa da aula anterior (outra habilidade, 193 ms) com a MELHOR de hoje; o D5 e o D1 saíam juntos como "D5"."""
    import memoria as M
    import resumo_aula as R
    rit, esc = "Leitura rítmica — nível 1 — 4/4", "Escala de Dó maior — mão direita"
    linhas = [  # (quando, exercício, habilidade, degrau, aprovado, ♩, desvio)
        ("2026-12-13T16:05:00", rit, None, None, 1, 70, 6.2),
        ("2026-12-13T16:05:30", rit, None, None, 0, 70, 29.8),
        ("2026-12-13T16:13:00", rit, "RIT-00", None, 0, 72, 193.4),
        ("2026-12-13T16:14:00", esc, None, None, 1, 60, 13.5),
        ("2026-12-17T16:53:00", esc, None, "D5", 0, 60, 31.5),
        ("2026-12-17T17:06:00", rit, None, "D1", 1, 70, 28.8),
        ("2026-12-17T17:07:00", rit, None, "D1", 0, 70, 81.0),
        ("2026-12-17T17:13:00", esc, None, "D1", 0, 60, 111.5),
        ("2026-12-17T17:15:00", esc, None, "D1", 1, 60, 30.7)]
    with _tmp.TemporaryDirectory() as d:
        con = M.conectar(Path(d) / "memoria.db")
        for k, (q, ex, hab, deg, ap, bpm, dv) in enumerate(linhas):
            con.execute("INSERT INTO execucao (arquivo, hash, quando, data, exercicio, exercicio_titulo, habilidade, "
                        "degrau, valida, aprovado, bpm_alvo, desvio_medio_ms) VALUES (?,?,?,?,?,?,?,?,1,?,?,?)",
                        (f"g/{k}.json", str(k), q, q[:10], ex, ex, hab, deg, ap, bpm, dv))
        txt = R.gerar(con, Path(d), data="2026-12-17")["texto"]
        con.close()
    assert "193.4" not in txt, txt                                     # o RIT-00 não entra na comparação
    assert f"{rit} (D1): 2 tentativa(s), 1 aprovada(s)" in txt, txt
    assert "vs 2026-12-13 (melhor de cada aula): desvio 6.2 → 28.8 ms" in txt, txt
    assert f"{esc} (D5): 1 tentativa(s), 0 aprovada(s)" in txt and f"{esc} (D1): 2 tentativa(s), 1 aprovada(s)" in txt
    assert "desvio 13.5 → 30.7 ms" in txt and "desvio 13.5 → 31.5 ms" in txt, txt


@teste
def t_resumo_aula_ignora_texto_do_modelo():
    """Histórico com as linhas do modelo sem preencher: o resumo gravava o texto do modelo como "[dito na aula]"
    (macro "`Semana N · X/Y …`", decisões "manter a semana, subir ♩, trocar peça):")."""
    import memoria as M
    import resumo_aula as R
    modelo = (Path(__file__).resolve().parent.parent / "historico" / "_modelo.md").read_text(encoding="utf-8")
    assert "- Prioridade 1:" in modelo and "- **Macro**" in modelo
    with _tmp.TemporaryDirectory() as d:
        (Path(d) / "historico").mkdir()
        (Path(d) / "historico" / "2026-12-17.md").write_text(
            modelo.replace("- Prioridade 1:", "- Prioridade 1: polegar da ME"), encoding="utf-8")
        con = M.conectar(Path(d) / "memoria.db")
        txt = R.gerar(con, Path(d), data="2026-12-17")["texto"]
        (Path(d) / "historico" / "2026-12-17.md").write_text(
            "## Objetivos\n- **Micro:** LEI-03 passou D1.\n- **Macro** (semana): Semana 1 · 0/3 fechados\n"
            "## Observações do professor\n- Decisões (ex.: manter a semana): manter a semana 1\n", encoding="utf-8")
        txt2 = R.gerar(con, Path(d), data="2026-12-17")["texto"]
        con.close()
    assert "[dito na aula] prioridade: polegar da ME" in txt, txt
    for lixo in ("Semana N", "no ritmo | adiantado", "trocar peça", "o que fechou"):
        assert lixo not in txt, (lixo, txt)
    assert "macro: não registrado" in txt, txt
    for certo in ("micro: LEI-03 passou D1.", "macro: Semana 1 · 0/3 fechados", "decisões: manter a semana 1"):
        assert "[dito na aula] " + certo in txt2, (certo, txt2)       # preenchido continua entrando


@teste
def t_criterio_tirado_em_so_notas_nao_derruba_a_rodada():
    """`null` tira o critério (planos.py), mas a rodada de "Só notas" lia os dois direto: KeyError no fim e a rodada
    inteira se perdia, sem gravação."""
    with _pagina_simulada(18816) as (P, url, req):
        def rodada(crit, **roteiro):
            r = req("/api/novo", {"modo": "notas", "faixa": "sol-basica", "n": 2, "criterios": crit})
            assert r.get("ex"), r
            return _rodada(req, dict({"notas": [["certa"], ["certa"]]}, **roteiro))
        # sem o tempo: devagar passa, e não reclama de demora
        res = rodada({"tempo_medio_max_s": None}, pausa_s=0.3)
        assert res["aprovado"] and not res["observacoes"], res
        assert "tempo_medio_max_s" not in _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))["avaliacao"]["criterios"]
        # sem o acerto: errar não reprova, o tempo continua valendo
        assert rodada({"acerto_min_pct": None}, pausa_s=0.05, notas=[[[40], "certa"], ["certa"]])["aprovado"]
        assert not rodada({"acerto_min_pct": None, "tempo_medio_max_s": 0.1}, pausa_s=0.3)["aprovado"]
        # os dois critérios de sempre não mudaram
        assert not rodada({}, pausa_s=0.05, notas=[[[40], "certa"], ["certa"]])["aprovado"]


@teste
def t_resultado_leva_a_meta_que_valeu():
    """A tela dizia sempre "alvo ≤ 2 s" e "alvo ≥ 85%", mesmo com outro critério na etapa: o resultado (na hora e
    reaberto em Sessões salvas) leva a meta com que a rodada foi julgada."""
    with _pagina_simulada(18818) as (P, url, req):
        assert req("/api/novo", {"modo": "notas", "faixa": "sol-basica", "n": 2, "criterios": {"tempo_medio_max_s": 1.3}}).get("ex")
        res = _rodada(req, {"pausa_s": 0.05, "notas": [["certa"], ["certa"]]})
        assert res["criterios"] == {"acerto_min_pct": 90, "tempo_medio_max_s": 1.3}, res
        assert req("/api/gravacao?arquivo=" + res["arquivo"])["resultado"]["criterios"] == res["criterios"]
        assert req("/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 240, "compassos": 1, "criterios": {"pct_bom_min": 95}}).get("ex")
        res = _rodada(req, {"jitter_ms": 5})
        assert (res["criterios"]["pct_bom_min"], res["criterios"]["duracao_min_pct"]) == (95, 85), res["criterios"]
        assert req("/api/gravacao?arquivo=" + res["arquivo"])["resultado"]["criterios"] == res["criterios"]


@teste
def t_dois_pedidos_de_tocar_comecam_uma_rodada_so():
    """A conferência da conduta rodava antes de a rodada ser marcada: enquanto ela durava (segundos, no Windows), um
    2º pedido (outra aba, Lá0 + Espaço) começava outra rodada por cima. E se ela falhar, a página não pode travar."""
    import web as W
    with _pagina_simulada(18819) as (P, url, req):
        assert req("/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 240, "compassos": 1}).get("ex")
        assert req("/api/simular/proxima", {"jitter_ms": 5})["ok"]
        original = W.verificar_conduta
        try:
            def quebra():
                raise RuntimeError("falha de propósito")
            W.verificar_conduta = quebra
            with _ctx.redirect_stderr(io.StringIO()):
                assert req("/api/tocar", {}).get("erro") and req("/api/status")["fase"] == "pronto"
            W.verificar_conduta = lambda: (_time.sleep(0.4), original())[1]
            saidas = []
            pedidos = [_th.Thread(target=lambda: saidas.append(req("/api/tocar", {}))) for _ in range(3)]
            for x in pedidos:
                x.start()
            _time.sleep(0.2)
            assert "espere" in req("/api/novo", {"modo": "ritmo", "nivel": 1}).get("erro", "")     # nem troca a partitura
            for x in pedidos:
                x.join()
        finally:
            W.verificar_conduta = original
        assert sorted(bool(s.get("ok")) for s in saidas) == [False, False, True], saidas
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 20)
        assert len(list(P.GRAV.glob("*/*ritmo-web*.json"))) == 1


@teste
def t_la0_da_tempo_de_repousar_a_mao():
    """Lá0 é a tecla mais grave: a mão precisa voltar para o lugar (pedido do aluno, 2026-12-22). A rodada só começa
    depois do cronômetro, em todos os modos; Parar ou o professor abrir outra coisa durante ele = não aconteceu."""
    import web as W
    assert W.PREPARO_S == 3.0
    ritmo = {"modo": "ritmo", "nivel": 1, "bpm": 240, "compassos": 1}
    gravadas = lambda P: [f for f in P.GRAV.glob("*/*.json") if "sessao" not in f.name]  # noqa: E731
    fase = lambda req: req("/api/status")["fase"]  # noqa: E731
    antes, W.PREPARO_S = W.PREPARO_S, 0.6
    try:
        with _pagina_simulada(18822) as (P, url, req):
            for k, (ex, sim) in enumerate([(ritmo, {"jitter_ms": 5}),
                                           ({"modo": "notas", "faixa": "sol-basica", "n": 1}, {"pausa_s": 0.05, "notas": [["certa"]]}),
                                           ({"modo": "teoria", "tipo": "tons", "n": 1}, {"pausa_s": 0.05})]):
                r = req("/api/novo", ex)
                assert r.get("ex"), r
                assert req("/api/simular/proxima", sim)["ok"]
                t0 = _time.monotonic()
                assert req("/api/tocar", {"via": "piano"}).get("preparo_s") == 0.6
                st = req("/api/status")
                assert st["fase"] == "preparo" and 0 < st["preparo_s"] <= 0.6, st
                assert req("/api/tocar", {"via": "piano"}).get("erro") and req("/api/novo", ex).get("erro")
                assert _esperar(lambda: fase(req) != "preparo") and _time.monotonic() - t0 >= 0.6, ex
                assert _esperar(lambda: fase(req) in ("resultado", "erro"), 20) and fase(req) == "resultado"
                assert len(gravadas(P)) == k + 1
            # Espaço e o botão começam na hora
            assert req("/api/novo", ritmo).get("ex")
            assert "preparo_s" not in req("/api/tocar", {"via": "tecla"}) and fase(req) != "preparo"
            assert _esperar(lambda: fase(req) == "resultado", 20)
            # Parar no cronômetro: volta a "pronto", nada gravado, e a partitura ainda pode ser tocada
            n = len(gravadas(P))
            assert req("/api/tocar", {"via": "piano"}).get("ok") and req("/api/parar", {}).get("ok")
            assert _esperar(lambda: fase(req) == "pronto", 2)
            _time.sleep(0.7)
            assert fase(req) == "pronto" and len(gravadas(P)) == n
            # o professor abre outra coisa no meio do cronômetro: ela entra, e a rodada antiga não começa
            assert req("/api/tocar", {"via": "piano"}).get("ok")
            r = req("/api/professor/abrir", {"etapa": {"titulo": "Prova", "exercicio": ritmo}})
            assert not r.get("erro"), r
            _time.sleep(0.7)
            assert fase(req) == "pronto" and len(gravadas(P)) == n, fase(req)
    finally:
        W.PREPARO_S = antes


@teste
def t_nota_no_cronometro_do_la0_conta_como_tocou_antes():
    """Primeira vista e a frio: ensaiar durante o cronômetro também é ensaiar. No ensino, não conta nada."""
    import web as W
    antes, W.PREPARO_S = W.PREPARO_S, 0.4
    try:
        with _pagina_simulada(18823) as (P, url, req):
            for conduta, viola in (("primeira_vista", True), ("ensino", False)):
                assert req("/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 240, "compassos": 1, "conduta": conduta}).get("ex")
                W.E.ex["conduta"] = conduta
                assert req("/api/simular/proxima", {"jitter_ms": 5})["ok"]
                assert req("/api/tocar", {"via": "piano"}).get("ok")
                W.E.ent.injetar({"tipo": "on", "nota": 60, "vel": 50, "canal": 0})
                assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 20)
                res = req("/api/status")["resultado"]
                assert res["aprovado"] and res["notas"]["extras"] == 0, res                # não entra na rodada
                assert [v["tipo"] for v in res["conduta"]["violacoes"]] == (["tocou_antes"] if viola else []), res["conduta"]
            # em "Só notas", tecla esbarrada ao repousar a mão não vira tentativa errada
            assert req("/api/novo", {"modo": "notas", "faixa": "sol-basica", "n": 2}).get("ex")
            assert req("/api/simular/proxima", {"pausa_s": 0.05, "notas": [["certa"], ["certa"]]})["ok"]
            assert req("/api/tocar", {"via": "piano"}).get("ok")
            W.E.ent.injetar({"tipo": "on", "nota": 40, "vel": 50, "canal": 0})
            assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 20)
            res = req("/api/status")["resultado"]
            assert res["aprovado"] and not any(m["tentativas"] for m in res["marcas"]), res["marcas"]
    finally:
        W.PREPARO_S = antes


@teste
def t_tocar_durante_o_ouvir_e_recusado():
    """Espaço ou Lá0 com o exemplo tocando começava a rodada por cima; quando o exemplo acabava, a fase voltava para
    "pronto" no meio da rodada e a tela a largava."""
    with _pagina_simulada(18820) as (P, url, req):
        assert req("/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 240, "compassos": 1}).get("ex")
        assert req("/api/ouvir", {}).get("ok")
        r = req("/api/tocar", {"via": "tecla"})
        assert r.get("aguarde") and "exemplo" in r["erro"], r
        assert _esperar(lambda: req("/api/status")["fase"] == "pronto", 20)
        assert _rodada(req, {"jitter_ms": 5})["aprovado"]


@teste
def t_indice_de_gravacoes_le_cada_arquivo_uma_vez():
    """O índice (trecho já visto na primeira vista, lista de planos) só abre arquivo novo ou alterado."""
    from arquivos import IndiceJson, gravar_json
    with _tmp.TemporaryDirectory() as d:
        dia = Path(d) / "2026-12-20"
        dia.mkdir()
        lidos = []
        ind = IndiceJson(lambda x: (lidos.append(x["v"]), x["v"])[1], lambda pasta, nome: not nome.startswith("aula-"))
        ver = lambda: [(f.name, v) for f, v in ind.ler(d)]  # noqa: E731
        assert ver() == []
        gravar_json(dia / "b.json", {"v": 2})
        gravar_json(dia / "a.json", {"v": 1})
        gravar_json(dia / "aula-1000.json", {"v": 99})
        (dia / "ruim.json").write_text('{"v": 5', encoding="utf-8")
        assert ver() == [("a.json", 1), ("b.json", 2)] and ver() == ver() and sorted(lidos) == [1, 2], lidos
        gravar_json(dia / "a.json", {"v": 10})                                  # alterado
        gravar_json(dia / "ruim.json", {"v": 5})                                # agora legível
        (dia / "b.json").unlink()                                               # apagado
        assert ver() == [("a.json", 10), ("ruim.json", 5)] and sorted(lidos) == [1, 2, 5, 10], lidos
        assert ind.ler(Path(d) / "nao-existe") == []


@teste
def t_primeira_vista_acha_trecho_tocado_nesta_mesma_pagina():
    """O índice é lido quando a página abre: o que for gravado depois também conta como já visto."""
    from arquivos import gravar_json
    import web as W
    with _pagina_simulada(18821) as (P, url, req):
        fonte = {"musica": "Prova", "voz": "MD", "compassos": [1, 2]}
        assert W._fonte_ja_tocada(fonte) is None
        (P.GRAV / "2026-12-20").mkdir()
        gravar_json(P.GRAV / "2026-12-20" / "101500_leitura-web.json", {"exercicio": {"fonte": dict(fonte, bpm=60)}})
        assert W._fonte_ja_tocada(fonte) == "gravacoes/2026-12-20/101500_leitura-web.json"
        assert W._fonte_ja_tocada(dict(fonte, compassos=[3, 4])) is None


@teste
def t_calibrar_com_a_pagina_aberta_vale_na_rodada_seguinte():
    """O `./piano calibrar` grava no config.json em outro processo; a página guardava a config de quando abriu e
    continuava medindo com a latência antiga."""
    import web as W
    with _pagina_simulada(18817, {"latencia_ms": {"som": 0}}) as (P, url, req):
        antiga, P.CONFIG = P.CONFIG, P.RAIZ / "config.json"
        try:
            assert req("/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 240, "compassos": 1}).get("ex")
            _rodada(req, {"jitter_ms": 5})                               # sem config.json: segue com a que tinha
            assert P.latencia_s(W.E.cfg, "som") == 0
            P.CONFIG.write_text(_json.dumps({"latencia_ms": {"som": 18}}), encoding="utf-8")       # o calibrar
            _rodada(req, {"jitter_ms": 5})
            assert P.latencia_s(W.E.cfg, "som") == 0.018, W.E.cfg
            P.CONFIG.write_text("{ pela metade", encoding="utf-8")       # ilegível: não derruba a rodada
            _rodada(req, {"jitter_ms": 5})
            assert P.latencia_s(W.E.cfg, "som") == 0.018, W.E.cfg
        finally:
            P.CONFIG = antiga


@teste
def t_staccato_e_legato_nao_sao_o_mesmo_exercicio():
    """O título da escala não diz a articulação: a memória juntava o legato e o staccato da mesma escala e dizia
    "piorou" (aula 5: "desvio 25.3 → 175 ms, ♩ 60 → 52" — legato de 17/12 × primeira vez em staccato)."""
    import comparar as CP
    import consultas as C
    import memoria as M
    from avaliador import avaliar
    esc = lambda **kw: construir_escala(tom="G", maos="MD", figura="e", **kw)     # noqa: E731
    assert M.nome_exercicio(esc(bpm=60)) == M.nome_exercicio(esc(bpm=48)) == "Escala de Sol maior — mão direita — 1 oitava — em colcheias"
    assert M.nome_exercicio(esc(bpm=60, articulacao="staccato")).endswith("em colcheias — staccato")
    mj = construir_escala(tom="G", maos="MJ", figura="e", bpm=60, art_md="staccato", art_me="legato")
    assert M.nome_exercicio(mj).endswith("— MD staccato, ME legato"), M.nome_exercicio(mj)
    with _raiz_temporaria() as P:
        gravs = []
        for k, (art, bpm, jit) in enumerate([(None, 60, 5), (None, 60, 5), ("staccato", 48, 60), ("staccato", 48, 60)]):
            ex = esc(bpm=bpm, articulacao=art)
            evs, gr = simular(ex, jitter_ms=jit, semente=k)
            dados = {"tipo": "escala", "exercicio": ex, "grade": gr, "eventos": evs, "avaliacao": avaliar(ex, evs, gr)}
            _gravar_em(P, f"2026-12-{17 + k // 2}T10:0{k}:00", "escala", dados)
            gravs.append(dados)
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        st = C.historico(con, exercicio="em colcheias — staccato")
        assert {x["bpm"] for x in st["tentativas"]} == {48}, st                      # só as em staccato
        leg = C.historico(con, exercicio="Escala de Sol maior — mão direita — 1 oitava — em colcheias")
        assert {x["bpm"] for x in leg["tentativas"]} == {60}, leg
        con.close()
    c = CP.comparar(gravs[0], gravs[2])
    assert not c["mesmo_exercicio"] and "staccato" in c["avisos"][0], c["avisos"]
    assert CP.comparar(gravs[0], gravs[1])["mesmo_exercicio"]


@teste
def t_resumo_aula_traz_inteiro_o_que_foi_dito():
    """O histórico quebra as linhas: o resumo gravava só a 1ª ("Fechar #macro", aula 4) e, com muitas métricas, cortava
    as linhas do professor (aula 6: nenhuma "[dito na aula]")."""
    import memoria as M
    import resumo_aula as R
    from avaliador import avaliar
    with _raiz_temporaria() as P:
        for dia in (21, 22):
            for k, tom in enumerate("CGDAEF"):
                ex = construir_escala(tom=tom, maos="MD", figura="q", bpm=60)
                evs, gr = simular(ex, jitter_ms=10, semente=k)
                dados = {"tipo": "escala", "exercicio": ex, "grade": gr, "eventos": evs, "avaliacao": avaliar(ex, evs, gr)}
                _gravar_em(P, f"2026-12-{dia}T10:0{k}:00", "escala", dados)
        (P.RAIZ / "historico").mkdir()
        (P.RAIZ / "historico" / "2026-12-22.md").write_text(
            "## Objetivos\n- **Micro:** RIT-03 passou, mas o\n  D2 não.\n- **Macro:** `0/3 fechados`. Fechar\n  exige D5.\n"
            "## Observações do professor\n- **Prioridade 1: ler antes de tocar.** Três erros foram de\n  piloto automático.\n"
            "  - detalhe à parte\n- Prioridade 2: outra\n", encoding="utf-8")
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        r = R.gerar(con, P.RAIZ, data="2026-12-22")
        con.close()
    for certo in ("micro: RIT-03 passou, mas o D2 não. #micro", "macro: `0/3 fechados`. Fechar exige D5. #macro",
                  "prioridade: ler antes de tocar. Três erros foram de piloto automático. #dificuldade"):
        assert "[dito na aula] " + certo in r["texto"], (certo, r["texto"])
    assert len(r["linhas"]) <= R.MAX_LINHAS, r["linhas"]
    assert sum("vs 2026-12-21" in ln for ln in r["linhas"]) >= 2, r["linhas"]        # as métricas continuam lá


@teste
def t_progresso_hoje_mostra_a_proxima_aula():
    """`progresso hoje` procurava "Dever de casa" (não existe no processo) e não mostrava os testes a frio
    previstos na "Próxima aula" do último histórico — o 1º item da preparação."""
    import io
    import shutil
    import tempfile
    from contextlib import redirect_stdout
    import progresso as PR
    d = Path(tempfile.mkdtemp(prefix="hoje-"))
    velhos = (PR.HIST, PR.ARQ, PR.MD)
    try:
        PR.HIST, PR.ARQ, PR.MD = d, d / "progresso.json", d / "progresso.md"
        shutil.copy2(velhos[0] / "_modelo.md", d / "_modelo.md")
        modelo = (d / "_modelo.md").read_text(encoding="utf-8")
        (d / "2026-12-17.md").write_text(
            modelo.replace("- Testes a frio previstos (o que passou de D4 hoje + \"dominado provisório\"):",
                           "- A frio: LEI-02 (primeiro, antes de qualquer nota)")
            + "\n## Dever de casa\n- escalas todo dia\n", encoding="utf-8")
        (d / "2026-12-20.md").write_text("## Próxima aula\n- A frio: depois da data pedida\n", encoding="utf-8")
        st = PR.carregar()
        buf = io.StringIO()
        with redirect_stdout(buf):
            PR.cmd_hoje(st, type("A", (), {"data": "2026-12-18"})())
        out = buf.getvalue()
        assert "A frio: LEI-02 (primeiro" in out and "2026-12-17.md" in out, out
        assert "Dever de casa" not in out and "escalas todo dia" not in out, out
        assert "Assunto previsto (se o núcleo" not in out, out              # linha do modelo sem preencher
        assert "depois da data pedida" not in out, out                     # histórico depois de --data
        (d / "2026-12-17.md").write_text("## Aula 1\n### Próxima aula\n- A frio: X\n## Aula 2\n"
                                         "### Próxima aula\n- A frio: Y\n", encoding="utf-8")
        assert PR.proxima_aula(d / "2026-12-17.md") == "- A frio: Y"        # 2 aulas no dia: vale a última
    finally:
        PR.HIST, PR.ARQ, PR.MD = velhos
        shutil.rmtree(d, ignore_errors=True)


@teste
def t_parcial_num_degrau_novo_nao_rebaixa():
    """ESC-02 passou o D1 e o teste a frio, tropeçou no D2 (staccato) e voltou para "em estudo, caixa 1". Decisão do
    aluno em 2026-12-22: tropeçar num degrau novo não rebaixa o que já passou."""
    import progresso as PR
    def passa(*regs):
        st = {"aulas": [], "habilidades": {}}
        for dia, res, degrau in regs:
            it = PR.registrar(st, "ESC-02", res, d=f"2026-12-{dia:02d}", degrau=degrau)
        return it["estado"], it["caixa"], it["proxima_revisao"][-2:]
    d1 = [(1, "aprovado", "D1"), (2, "aprovado", "D1")]
    assert passa(*d1) == ("revisao", 2, "04")
    assert passa(*d1, (3, "parcial", "D2")) == ("revisao", 2, "04")                         # fica; volta no dia seguinte
    assert passa(*d1, (3, "parcial", "D2"), (4, "parcial", "D2")) == ("revisao", 2, "05")
    assert passa(*d1, (3, "parcial", "D2"), (4, "aprovado", "D2")) == ("revisao", 3, "08")  # segue de onde estava
    assert passa((1, "aprovado", None), (2, "aprovado", None), (3, "parcial", "D2"))[1] == 2   # registro antigo = D1
    # aqui é regressão (ou não há degrau para saber): continua rebaixando
    assert passa(*d1, (3, "parcial", "D1"))[:2] == ("em_estudo", 1)
    assert passa(*d1, (3, "parcial", None))[:2] == ("em_estudo", 1)
    assert passa(*d1, (3, "parcial", "D5"))[:2] == ("em_estudo", 1)                         # falhou a frio
    assert passa(*d1, (3, "aprovado", "D2"), (4, "parcial", "D2"))[1] == 2                  # o D2 já tinha passado
    assert passa(*d1, (3, "aprovado", "D5"), (4, "parcial", "D2"))[1] == 3                  # D5 não é "passou o D2"
    assert passa(*d1, (3, "reprovado", "D2"))[:2] == ("em_estudo", 1)
    assert passa((1, "parcial", "D1"), (2, "parcial", "D2"))[:2] == ("em_estudo", 1)        # nunca passou nada


@teste
def t_dominado_exige_d4_e_d5_a_frio():
    """O código marcava dominado com 4 aprovações, todas no D1 (RIT-01 estava a uma disso depois da aula 6); o
    processo pede D4 e, noutro dia, D5 a frio."""
    import progresso as PR
    def passa(*regs):
        st = {"aulas": [], "habilidades": {}}
        for dia, degrau, *res in regs:
            it = PR.registrar(st, "RIT-01", res[0] if res else "aprovado", d=f"2026-12-{dia:02d}", degrau=degrau)
        return it
    it = passa((1, None), (2, None), (4, None), (8, None), (15, None))                 # só caixas: não prova o degrau
    assert it["estado"] == "revisao" and it["caixa"] == 5, it
    assert PR.falta_para_dominado(it) == ["D4 aprovado", "D5 (a frio) aprovado num dia depois do D4"], PR.falta_para_dominado(it)
    it = passa((1, "D1"), (2, "D5"), (4, "D2"), (8, "D4"))                             # D5 era do D1, antes do D4
    assert it["estado"] == "revisao" and PR.falta_para_dominado(it) == ["D5 (a frio) aprovado num dia depois do D4"]
    assert passa((1, "D1"), (4, "D2"), (8, "D4"), (8, "D5"))["estado"] == "revisao"    # mesmo dia não é retenção
    assert passa((1, "D1"), (4, "D2"), (8, "D4"), (9, "D5", "reprovado"))["estado"] == "em_estudo"
    it = passa((1, "D1"), (2, "D2"), (3, "D4"), (4, "D5"))                             # 4 dias seguidos: falta a semana
    assert it["estado"] == "revisao" and "uma semana" in PR.falta_para_dominado(it)[0], it
    it = passa((1, "D1"), (4, "D2"), (8, "D4"), (9, "D5"))
    assert it["estado"] == "dominado" and not PR.falta_para_dominado(it), it
    assert it["historico"][-1]["degrau"] == "D5" and it["degraus"]["D4"] == ["2026-12-08"]
    # o histórico só guarda 25 registros: o D4 antigo não se perde com ele
    it = passa((1, "D1"), (4, "D2"), (8, "D4"), (9, "D5"), *[(9, "D5")] * 30)
    assert it["estado"] == "dominado" and len(it["historico"]) == 25


@teste
def t_regressao_volta_para_em_estudo():
    """Aula 2: LEI-02 (dominado provisório) falhou o teste a frio e ficou em "revisão"; o processo manda voltar
    para "em estudo" (processo-aula.md: "Falhou a frio → volta para em estudo"; "Regressão … volta para em estudo")."""
    import progresso as PR
    st = {"habilidades": {}, "aulas": []}
    PR.registrar(st, "LEI-02", "aprovado", d="2026-12-13")
    it = st["habilidades"]["LEI-02"]
    it.update(caixa=max(it["caixa"], 4), forcado="dominado")              # = progresso estado LEI-02 dominado
    PR._recalcular_estado(it)
    assert it["estado"] == "dominado"
    PR.registrar(st, "LEI-02", "reprovado", d="2026-12-17")
    assert it["estado"] == "em_estudo" and it["caixa"] == 1 and it["proxima_revisao"] == "2026-12-18", it
    PR.registrar(st, "LEI-02", "aprovado", d="2026-12-18")                 # e volta a subir pelas aprovações
    assert it["estado"] == "revisao", it


@teste
def t_planos_aceitam_teoria():
    import random
    import planos as PL
    import web as W
    plano = {"titulo": "t", "habilidade": "TEO-01", "etapas": [
        {"titulo": "tom/semitom", "exercicio": {"modo": "teoria", "tipos": "passo", "n": 10}, "ate_aprovar": True,
         "min_aprovadas": 1, "max_rodadas": 3}]}
    d = PL.normalizar(plano)
    assert PL.validar(d, lambda par: W.novo_exercicio(par, random.Random(0))) == []
    c = PL.custo_rodada(d["etapas"][0]["exercicio"])
    assert 30 <= c["total_s"] <= 80, c
    plano["etapas"][0]["andamento"] = {"alvo": 60}
    erros = PL.validar(PL.normalizar(plano), lambda par: W.novo_exercicio(par, random.Random(0)))
    assert any("andamento não vale" in e for e in erros), erros
    plano["etapas"][0].pop("andamento")
    plano["etapas"][0]["exercicio"]["tipos"] = "acorde"
    erros = PL.validar(PL.normalizar(plano), lambda par: W.novo_exercicio(par, random.Random(0)))
    assert any("tipo de pergunta desconhecido" in e for e in erros), erros


# ---------------------------------------------------------------- canal professor → página
@_ctx.contextmanager
def _pagina_com_planos(porta):
    import planos as PL
    with _pagina_simulada(porta) as (P, url, req):
        antigo = (PL.RAIZ, PL.PLANOS, PL.GRAV)
        PL.RAIZ, PL.PLANOS, PL.GRAV = P.RAIZ, P.RAIZ / "planos", P.GRAV
        PL.PLANOS.mkdir()
        try:
            yield P, url, req, PL
        finally:
            PL.RAIZ, PL.PLANOS, PL.GRAV = antigo


def _plano_teoria(PL, ident, rodadas=1, titulo=None, comentario="Responda tocando."):
    (PL.PLANOS / f"{ident}.json").write_text(_json.dumps({
        "titulo": titulo or ident, "comentario": comentario, "habilidade": "TEO-01",
        "etapas": [{"titulo": "Semitom", "rodadas": rodadas, "min_aprovadas": rodadas,
                    "exercicio": {"modo": "teoria", "tipos": "passo", "n": 1, "raizes": "E"}}]},
        ensure_ascii=False), encoding="utf-8")


def _tocar_teoria(req, tentativas=("certa",), s=15):
    """Uma rodada de teoria (1 pergunta) com o roteiro dado; devolve o resultado da rodada."""
    return _rodada(req, {"teoria": [list(tentativas)], "pausa_s": 0.2}, s)


def _aguardar_em_paralelo(url, q):
    import aula as A
    caixa = {}
    th = _th.Thread(target=lambda: caixa.update(A._req(url + "/api/professor/aguardar" + q, timeout=40)), daemon=True)
    th.start()
    return th, caixa


@teste
def t_professor_planos_aparecem_sem_recarregar():
    with _pagina_com_planos(18769) as (P, url, req, PL):
        c0 = req("/api/aula")["planos_carimbo"]
        assert req("/api/planos")["planos"] == [] and req("/api/info")["planos_carimbo"] == c0
        _plano_teoria(PL, "p-novo")
        c1 = req("/api/aula")["planos_carimbo"]
        assert c1 != c0 and [p["id"] for p in req("/api/planos")["planos"]] == ["p-novo"]
        assert req("/api/planos")["carimbo"] == c1
        assert req("/api/aula")["planos_carimbo"] == c1                    # nada mudou: mesmo carimbo
        _plano_teoria(PL, "p-novo", titulo="outro título bem maior")       # alterado
        c2 = req("/api/aula")["planos_carimbo"]
        assert c2 != c1 and req("/api/planos")["planos"][0]["titulo"] == "outro título bem maior"
        (PL.PLANOS / "p-novo.json").unlink()                                 # apagado
        assert req("/api/aula")["planos_carimbo"] not in (c1, c2) and req("/api/planos")["planos"] == []


@teste
def t_professor_abrir_valido_invalido_ocupado():
    import planos as _PL  # noqa: F401
    with _pagina_com_planos(18770) as (P, url, req, PL):
        r = req("/api/professor/abrir", {"plano": "nao-existe"})
        assert r["_http"] == 400 and "não existe" in r["erro"], r
        (PL.PLANOS / "ruim.json").write_text(_json.dumps({"titulo": "ruim", "etapas": [
            {"exercicio": {"modo": "teoria", "tipos": "acorde"}}]}), encoding="utf-8")
        r = req("/api/professor/abrir", {"plano": "ruim"})
        assert r["_http"] == 400 and r["erro"].startswith("plano inválido") and "acorde" in r["erro"], r
        assert req("/api/professor/abrir", {})["_http"] == 400
        pedido0 = req("/api/aula")["professor_pedido"]
        _plano_teoria(PL, "p1", rodadas=2, comentario="Semitom: tecla vizinha.")
        r = req("/api/professor/abrir", {"plano": "p1"})
        assert r["ok"] and r["plano"]["id"] == "p1" and r["exercicio"].startswith("Teoria no piano"), r
        info = req("/api/info")
        assert info["plano"]["comentario"] == "Semitom: tecla vizinha." and info["fase"] == "pronto"
        assert info["ex"]["modo"] == "teoria" and info["professor_pedido"] == pedido0 + 1
        st = req("/api/professor/status")
        assert st["plano"]["id"] == "p1" and st["plano"]["esperando_aluno_comecar"] and st["fase"] == "pronto"
        assert info["plano"]["esperando_aluno"] and info["plano"]["decorrido_s"] == 0
        # plano em andamento: não substitui sem pedir
        _plano_teoria(PL, "p2")
        r = req("/api/professor/abrir", {"plano": "p2"})
        assert r["_http"] == 409 and "já tem o plano 'p1'" in r["erro"] and "--substituir" in r["erro"], r
        # no meio de uma rodada: recusa
        assert req("/api/simular/proxima", {"teoria": [["certa"]], "pausa_s": 2.5})["ok"]
        assert req("/api/tocar", {})["ok"]
        assert not req("/api/professor/status")["plano"]["esperando_aluno_comecar"]     # relógio começou no Espaço
        r = req("/api/professor/abrir", {"plano": "p2", "substituir": True})
        assert r["_http"] == 409 and "meio de uma rodada" in r["erro"], r
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 15)
        # terminal usando o piano: recusa
        t = req("/api/terminal/abrir", {"comando": "escala --tom C"})
        r = req("/api/professor/abrir", {"plano": "p2", "substituir": True})
        assert r["_http"] == 409 and "terminal" in r["erro"] and "escala --tom C" in r["erro"], r
        req("/api/terminal/fechar", {"cliente": t["cliente"]})
        # substituir: o p1 fica salvo como interrompido e o p2 abre
        r = req("/api/professor/abrir", {"plano": "p2", "substituir": True})
        assert r["ok"] and r["plano"]["id"] == "p2", r
        ex = PL.execucoes()
        assert ex["p1"][-1]["status"] == "interrompida" and not ex["p1"][-1]["aprovado"], ex
        # exercício avulso (formato de etapa), sem arquivo em planos/
        req("/api/plano/abandonar", {})
        r = req("/api/professor/abrir", {"etapa": {"titulo": "Tríade de Ré menor", "exercicio":
                                                   {"modo": "teoria", "tipos": "triade", "n": 1, "raizes": "D",
                                                    "qualidades": "m"}}, "comentario": "3 notas juntas."})
        assert r["ok"] and r["plano"]["id"].startswith("avulso-") and r["plano"]["comentario"] == "3 notas juntas."
        assert not any(f.stem.startswith("avulso") for f in PL.PLANOS.glob("*.json"))      # não cria plano
        req("/api/plano/abandonar", {})
        r = req("/api/professor/abrir", {"etapa": {"modo": "teoria", "tipos": "passo", "n": 1}})   # só o exercício
        assert r["ok"] and r["plano"]["etapas"][0]["modo"] == "teoria", r


@teste
def t_professor_aguardar_fim_de_sessao():
    with _pagina_com_planos(18771) as (P, url, req, PL):
        # timeout: devolve o estado atual, sem erro
        r = req("/api/professor/aguardar?ate=fim_sessao&timeout=0.3")
        assert r["evento"] == "timeout" and r["status"]["fase"] in ("ocioso", "pronto") and "_http" not in r, r
        assert req("/api/professor/aguardar?ate=outra&timeout=0")["_http"] == 400
        # aprovada (o professor já está esperando quando o aluno termina)
        _plano_teoria(PL, "ok1")
        assert req("/api/professor/abrir", {"plano": "ok1"})["ok"]
        th, caixa = _aguardar_em_paralelo(url, "?ate=fim_sessao&timeout=30")
        assert _esperar(lambda: req("/api/professor/status") and _ocupados(url) > 0, 3)
        res = _tocar_teoria(req)
        assert res["plano_fim"]["professor_aguardando"] is True                 # a página avisa o aluno
        th.join(20)
        assert caixa["evento"] == "fim_sessao" and caixa["aprovado"] and caixa["plano"] == "ok1", caixa
        assert caixa["status"] == "concluida" and (P.RAIZ / caixa["arquivo"]).is_file()
        # já visto: o próximo aguardar não devolve o mesmo
        assert req("/api/professor/aguardar?ate=fim_sessao&timeout=0.2")["evento"] == "timeout"
        # reprovada, e o professor só pergunta DEPOIS que acabou: não perde
        _plano_teoria(PL, "nao1")
        assert req("/api/professor/abrir", {"plano": "nao1"})["ok"]
        res = _tocar_teoria(req, ([64], "certa"))               # Mi = a nota de partida: nunca é a resposta
        assert res["plano_fim"]["professor_aguardando"] is False
        r = req("/api/professor/aguardar?ate=fim_sessao&timeout=5")
        assert r["evento"] == "fim_sessao" and not r["aprovado"] and r["motivos"], r
        # fim_rodada: cada rodada, na ordem
        _plano_teoria(PL, "duas", rodadas=2)
        assert req("/api/professor/abrir", {"plano": "duas"})["ok"]
        _tocar_teoria(req)
        r = req("/api/professor/aguardar?ate=fim_rodada&timeout=5")
        assert r["evento"] == "fim_rodada" and r["aprovado"] and r["plano"] == "duas" and r["arquivo"], r
        assert req("/api/professor/aguardar?ate=fim_rodada&timeout=0.2")["evento"] == "timeout"
        # abandonada pelo aluno
        th, caixa = _aguardar_em_paralelo(url, "?ate=fim_sessao&timeout=30")
        assert _esperar(lambda: _ocupados(url) > 0, 3)
        assert req("/api/plano/abandonar", {})["plano_fim"]["status"] == "interrompida"
        th.join(20)
        assert caixa["evento"] == "fim_sessao" and caixa["status"] == "interrompida" and not caixa["aprovado"], caixa
        # desde=agora: ignora o que já passou
        assert req("/api/professor/aguardar?ate=fim_rodada&timeout=0.2&desde=0")["evento"] == "fim_rodada"
        assert req("/api/professor/aguardar?ate=fim_rodada&timeout=0.2&desde=agora")["evento"] == "timeout"


def _plano_a_frio(PL, ident):
    (PL.PLANOS / f"{ident}.json").write_text(_json.dumps({
        "titulo": "Testes a frio", "degrau": "D5", "comentario": "Uma tentativa.",
        "etapas": [{"titulo": "Ritmo a frio", "conduta": "a_frio", "rodadas": 1,
                    "exercicio": {"modo": "ritmo", "nivel": 1, "bpm": 200, "compassos": 1}}]}), encoding="utf-8")


@teste
def t_web_aula_plano_abre_ja_com_o_plano():
    """`./piano web --aula --plano <id>`: gravação e plano prontos antes da 1ª requisição — nenhum instante com a
    página "vazia" gravando; o 1º HTML já traz o aviso do teste a frio; plano inválido = a página nem abre."""
    import aula as A
    import planos as PL
    import web as W
    with _raiz_temporaria() as P, _ctx.redirect_stdout(io.StringIO()) as saida:
        antigo = (PL.RAIZ, PL.PLANOS, PL.GRAV)
        PL.RAIZ, PL.PLANOS, PL.GRAV = P.RAIZ, P.RAIZ / "planos", P.GRAV
        PL.PLANOS.mkdir()
        srv = None
        try:
            (PL.PLANOS / "ruim.json").write_text(_json.dumps({"titulo": "ruim", "etapas": [
                {"exercicio": {"modo": "teoria", "tipos": "acorde"}}]}), encoding="utf-8")
            for ruim, trecho in (("ruim", "plano inválido"), ("nao-existe", "não existe")):
                try:
                    W.preparar({"click_padrao": "visual"}, porta=18817, simular=True, aula=True, plano=ruim)
                    raise AssertionError(ruim)
                except SystemExit as e:
                    assert trecho in str(e) and "não foi aberta" in str(e), e
                assert not A.estado_servidor().exists() and A.servidor_url() is None     # nem abriu
            _plano_a_frio(PL, "t-frio")
            srv, url = W.preparar({"click_padrao": "visual", "contagem_padrao": 1}, porta=18817, simular=True,
                                  aula=True, plano="t-frio", comentario="Só uma vez, sem aquecer.")
            assert W.E.hub.aula is not None and W.E.plano and W.E.plano["def"]["id"] == "t-frio"   # antes de servir
            url = url.rstrip("/")
            _th.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
            req = lambda c, d=None: A._req(url + c, d)          # noqa: E731
            info = req("/api/info")                              # a 1ª coisa que a página pede
            assert info["plano"]["id"] == "t-frio" and info["fase"] == "pronto" and info["ex"], info.get("plano")
            assert info["ex"]["explicacao"]["conduta"] == "a_frio" and "🧊" in info["ex"]["explicacao"]["selo"]
            assert info["plano"]["comentario"] == "Só uma vez, sem aquecer."
            assert req("/api/status")["fase"] == "pronto"
            ps = req("/api/professor/status")
            assert ps["plano"]["id"] == "t-frio" and ps["plano"]["esperando_aluno_comecar"], ps
            assert req("/api/aula")["ativa"], req("/api/aula")
            html = urllib.request.urlopen(url + "/", timeout=5).read().decode("utf-8")
            assert 'class="aviso-inicial frio"' in html and "Teste a frio em seguida: não toque" in html
            assert "✓ Plano aberto na página: Testes a frio" in saida.getvalue(), saida.getvalue()
            # depois que o aluno começa, o HTML volta ao normal
            _rodada(req, {"jitter_ms": 5})
            html = urllib.request.urlopen(url + "/", timeout=5).read().decode("utf-8")
            assert '<div id="aviso-inicial" hidden></div>' in html and "não toque" not in html
            # outra conduta: aviso neutro
            W.E.aviso_inicial = None
            (PL.PLANOS / "t-ensino.json").write_text(_json.dumps({"titulo": "Ensino", "etapas": [
                {"exercicio": {"modo": "ritmo", "nivel": 1, "bpm": 200, "compassos": 1}, "rodadas": 1}]}),
                encoding="utf-8")
            assert req("/api/professor/abrir", {"plano": "t-ensino"}).get("ok")
            W.E.aviso_inicial = {"plano": "t-ensino", "conduta": "ensino", "texto": W.AVISO_NEUTRO}
            html = urllib.request.urlopen(url + "/", timeout=5).read().decode("utf-8")
            assert '<div id="aviso-inicial" class="aviso-inicial">Aguarde o professor</div>' in html
        finally:
            if srv:
                srv.shutdown()
                W.encerrar_servidor(srv)
            PL.RAIZ, PL.PLANOS, PL.GRAV = antigo


@teste
def t_web_aula_plano_com_pagina_ja_aberta():
    """Com outra página viva: liga a gravação nela e abre o plano (código 0); ocupada = recusa como o professor
    abrir (código 1) e não liga a gravação."""
    import web as W
    with _pagina_com_planos(18818) as (P, url, req, PL):
        _plano_a_frio(PL, "t-frio")
        _plano_teoria(PL, "p1", rodadas=1)
        with _ctx.redirect_stdout(io.StringIO()) as out:
            assert W.usar_pagina_aberta(url, aula=False, abrir=False, plano="p1") == 0
        assert "✓ Plano aberto na página" in out.getvalue() and not req("/api/aula")["ativa"]
        assert req("/api/simular/proxima", {"teoria": [["certa"]], "pausa_s": 2.5})["ok"]
        assert req("/api/tocar", {})["ok"]                          # no meio de uma rodada do plano
        with _ctx.redirect_stdout(io.StringIO()) as out:
            assert W.usar_pagina_aberta(url, aula=True, abrir=False, plano="t-frio") == 1
        assert "não foi aberto" in out.getvalue() and "meio de uma rodada" in out.getvalue(), out.getvalue()
        assert not req("/api/aula")["ativa"]                    # recusado: nada mudou
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 15)
        with _ctx.redirect_stdout(io.StringIO()) as out:
            assert W.usar_pagina_aberta(url, aula=True, abrir=False, plano="t-frio", comentario="Agora.") == 0
        txt = out.getvalue()
        assert "✓ Plano aberto na página: Testes a frio" in txt and "Gravando a aula na página existente" in txt, txt
        assert f"Endereço: {url}/" in txt
        info = req("/api/info")
        assert info["plano"]["id"] == "t-frio" and info["plano"]["comentario"] == "Agora." and req("/api/aula")["ativa"]
        # CLI: --plano sem --aula é recusado antes de tudo
        args = P.construir_parser().parse_args(["web", "--plano", "t-frio", "--sem-abrir"])
        try:
            args.func(args, {})
            raise AssertionError("--plano sem --aula deveria ser recusado")
        except SystemExit as e:
            assert "--plano vai com --aula" in str(e)


@teste
def t_professor_dizer_entrada_so_uma_vez():
    """Aula 5: `dizer - --detalhe -` perdia o detalhe em silêncio. Agora: erro claro, nada enviado; entrada vazia
    também é erro; um `-` só (texto ou detalhe) funciona."""
    import aula as A
    with _pagina_com_planos(18819) as (P, url, req, PL):
        antigo, entrada = A.servidor_url, sys.stdin
        A.servidor_url = lambda: url
        try:
            def cli(stdin, *argv):
                sys.stdin = io.StringIO(stdin)
                args = P.construir_parser().parse_args(["professor", "dizer", *argv])
                with _ctx.redirect_stdout(io.StringIO()) as buf:
                    try:
                        args.func(args, {})
                    except SystemExit as e:
                        return f"SAIU: {e}"
                return buf.getvalue()
            n0 = req("/api/professor/status")["conversa"]["mensagens"]
            out = cli("Texto\n", "-", "--detalhe", "-")
            assert out.startswith("SAIU: ✗ use `-` em só um dos dois") and "Nada foi enviado" in out, out
            assert cli("   \n", "-").startswith("SAIU: ✗ o texto veio vazio"), "texto vazio"
            assert cli("", "Oi", "--detalhe", "-").startswith("SAIU: ✗ o detalhe veio vazio"), "detalhe vazio"
            assert req("/api/professor/status")["conversa"]["mensagens"] == n0          # nada chegou à página
            assert "✓ Na página" in cli("Linha 1\nLinha 2\n", "-", "--detalhe", "Ver c.7")
            assert "✓ Na página" in cli("Detalhe do heredoc\n", "Feedback do bloco", "--detalhe", "-",
                                        "--tipo", "feedback")
            ms = A._req(url + "/api/conversa?desde=0")["mensagens"]
            assert [(m["texto"].strip(), (m.get("detalhe") or "").strip()) for m in ms[-2:]] == [
                ("Linha 1\nLinha 2", "Ver c.7"), ("Feedback do bloco", "Detalhe do heredoc")], ms[-2:]
        finally:
            A.servidor_url, sys.stdin = antigo, entrada


def _ocupados(url):
    import web as W
    return W.E.prof["aguardando"]


@teste
def t_professor_na_cli():
    import aula as A
    with _pagina_com_planos(18772) as (P, url, req, PL):
        antigo = A.servidor_url
        A.servidor_url = lambda: url
        try:
            def cli(*argv):
                args = P.construir_parser().parse_args(["professor", *argv])
                buf = io.StringIO()
                with _ctx.redirect_stdout(buf):
                    try:
                        args.func(args, {})
                    except SystemExit as e:
                        return f"SAIU: {e}"
                return buf.getvalue()
            assert "Nenhum plano em andamento" in cli("status") and "Aula: não está gravando" in cli("status")
            assert cli("abrir", "nada").startswith("SAIU: ✗ plano 'nada' não existe")
            _plano_teoria(PL, "cli1", titulo="Semitom na CLI")
            out = cli("abrir", "cli1")
            assert "✓ Aberto na página: Semitom na CLI" in out and "Espaço" in out, out
            out = cli("status")
            assert "Plano 'cli1'" in out and "etapa 1/1" in out and "esperando o aluno começar" in out, out
            out = cli("aguardar", "--timeout", "0.3")
            assert "ainda não houve fim de sessao" in out and "Plano 'cli1'" in out, out
            _tocar_teoria(req)
            out = cli("aguardar", "--timeout", "5")
            assert "Sessão 'Semitom na CLI' terminou: APROVADA ✓" in out, out
            assert "Sessão do professor 'Semitom na CLI'" in out                # o mesmo texto de ./piano ultimo
            j = _json.loads(cli("aguardar", "--ate", "fim_rodada", "--desde", "0", "--json", "--timeout", "2"))
            assert j["evento"] == "fim_rodada" and j["plano"] == "cli1"
        finally:
            A.servidor_url = antigo
        A.servidor_url = lambda: None
        try:
            args = P.construir_parser().parse_args(["professor", "status"])
            try:
                args.func(args, {})
                raise AssertionError("devia sair")
            except SystemExit as e:
                assert "./piano web --aula" in str(e)
        finally:
            A.servidor_url = antigo


# ---------------------------------------------------------------- captura livre sem gabarito (item 3a)
def _acelerar(evs, t0, B, de, ate):
    """Deforma o tempo: o ♩ vai de `de` a `ate` ao longo de B tempos (gravação feita a ♩=60)."""
    import math
    k = (ate - de) / B
    for e in evs:
        e["t"] = t0 + 60 / k * math.log((de + k * (e["t"] - t0)) / de)
    return evs


@teste
def t_livre_sem_falso_positivo():
    from avaliador import analise_livre
    for nome in ("ode-alegria-md", "ode-alegria-mj", "minueto-sol-petzold-md"):
        ex = carregar_peca(nome)
        for sem in range(1, 13):
            a = analise_livre(simular(ex, jitter_ms=30, semente=sem)[0])
            assert not a["hesitacoes"] and not a["recomecos"], (nome, sem, a["hesitacoes"], a["recomecos"])
            assert a["andamento"]["tendencia"] == "estável", (nome, sem, a["andamento"])


@teste
def t_livre_hesitacao_recomeco_andamento_volume():
    import copy
    from avaliador import analise_livre, texto_analise_livre
    ex = carregar_peca("ode-alegria-md")
    ns = sorted(ex["notas"], key=lambda n: (n["b"], n["p"]))
    i3 = next(i for i, n in enumerate(ns) if n["b"] >= 8)                       # 1ª nota do c. 3
    evs, gr = simular(ex, jitter_ms=20, hesitacao=(i3, 1.2), semente=3)
    a = analise_livre(evs, dict(gr, bpc=4))
    assert len(a["hesitacoes"]) == 1 and a["hesitacoes"][0]["compasso"] == 3, a["hesitacoes"]
    assert a["hesitacoes"][0]["nota_n"] == i3 + 1 and not a["recomecos"]
    # recomeço: toca até o c. 2, para e volta ao começo do c. 2
    ex2 = copy.deepcopy(ex)
    c2 = [n for n in ns if 4 <= n["b"] < 8]
    ate = [n for n in ns if n["b"] < 8]
    volta = [dict(n, b=n["b"] + 4) for n in ns if n["b"] >= 4]
    ex2["notas"] = ate + volta
    k = len(ate)
    evs, _ = simular(ex2, jitter_ms=20, hesitacao=(k, 1.0), semente=4)
    a = analise_livre(evs)
    assert len(a["recomecos"]) == 1 and a["recomecos"][0]["nota_n"] == k + 1, a["recomecos"]
    assert a["recomecos"][0]["voltou_n"] == len(c2), a["recomecos"]
    assert len(a["hesitacoes"]) == 1
    # acelerou 60 → 70 e atrasou 70 → 60
    ex60 = dict(ex, bpm=60)
    B = max(n["b"] + n["d"] for n in ex["notas"])
    evs, gr = simular(ex60, jitter_ms=15, semente=2)
    an = analise_livre(_acelerar(evs, gr["t0"], B, 60, 70))["andamento"]
    assert an["tendencia"] == "acelerou" and 10 <= an["variacao_pct"] <= 20, an
    evs, gr = simular(ex60, jitter_ms=15, semente=2)
    an = analise_livre(_acelerar(evs, gr["t0"], B, 70, 60))["andamento"]
    assert an["tendencia"] == "atrasou" and -20 <= an["variacao_pct"] <= -10, an
    # volume: uniforme × irregular
    sem_din = dict(ex, dinamicas=[], notas=[{k: v for k, v in n.items() if k != "din"} for n in ex["notas"]])
    assert analise_livre(simular(sem_din, vel=(70, 3), semente=1)[0])["vel_cv_pct"] < 8
    assert analise_livre(simular(sem_din, vel=(70, 22), semente=1)[0])["vel_cv_pct"] > 20
    # mãos pelo registro (estimativa), com quem atrasa
    exmj = carregar_peca("ode-alegria-mj")
    m = analise_livre(simular(exmj, jitter_ms=5, assinc_me_ms=-50, semente=1)[0])["maos_estimadas"]
    assert m["quem_atrasa"] == "ME" and 35 <= m["assincronia_media_ms"] <= 65 and "registro" in m["estimativa"], m
    txt = texto_analise_livre(analise_livre(evs))
    assert "Hesitações: 0" in txt and "estimativa sem partitura" in txt and "Recomeços: 0" in txt, txt


@teste
def t_livre_no_avaliar_e_no_ultimo():
    with _raiz_temporaria() as P:
        ex = carregar_peca("ode-alegria-md")
        ns = sorted(ex["notas"], key=lambda n: (n["b"], n["p"]))
        evs, _ = simular(ex, jitter_ms=20, hesitacao=(9, 1.2), semente=3)
        arq = P.salvar_gravacao({"tipo": "livre", "nome": "recital", "eventos": evs, "grade": None,
                                 "analise": {"tocadas": len(ns)}}, "recital")       # captura antiga, sem as medidas
        args = P.construir_parser().parse_args(["avaliar", str(arq)])
        with _ctx.redirect_stdout(io.StringIO()) as out:
            args.func(args, {})
        txt = out.getvalue()
        assert "Hesitações: 1" in txt and "sem partitura de referência" in txt, txt
        d = _json.loads(arq.read_text(encoding="utf-8"))
        assert "Hesitações: 1" in P._texto_registro(d)
        assert d["analise"] == {"tocadas": len(ns)}                                  # não reescreve a gravação


# ---------------------------------------------------------------- transcrever (item 3b)
def _peca_tmp(pasta, nome, maos, compasso="4/4", anacruse=0, bpm=60):
    f = Path(pasta) / f"{nome}.json"
    f.write_text(_json.dumps({"titulo": nome, "compasso": compasso, "bpm": bpm, "anacruse": anacruse, "maos": maos}),
                 encoding="utf-8")
    return carregar_peca(str(f))


def _notas_dsl(peca):
    from teoria import parse_linha
    out = []
    for m, linha in peca["maos"].items():
        ns, _, av, _ = parse_linha(linha, m, peca["compasso"], peca.get("anacruse", 0))
        assert not av, (av, linha)                                       # compassos fecham
        out += [(m, round(n["b"], 3), round(n["d"], 3), n["p"]) for n in ns]
    return sorted(out)


def _orig(ex):
    return sorted((n["mao"], round(n["b"], 3), round(n["d"], 3), n["p"]) for n in ex["notas"])


@teste
def t_transcrever_ida_e_volta():
    import transcrever as TR
    for nome in ("ode-alegria-mj", "minueto-sol-petzold-md"):
        ex = carregar_peca(nome)
        for sem in (1, 2):
            evs, gr = simular(ex, jitter_ms=30, semente=sem)
            p = TR.transcrever({"eventos": evs, "grade": gr}, compasso=ex["compasso"], nome="t")
            assert _notas_dsl(p) == _orig(ex), (nome, sem, TR.texto_resumo(p))
            assert p["origem"] == TR.ORIGEM and not p["ambiguidades"]
    p = TR.transcrever({"eventos": simular(carregar_peca("minueto-sol-petzold-md"), jitter_ms=10)[0],
                        "grade": simular(carregar_peca("minueto-sol-petzold-md"))[1]}, compasso="3/4")
    assert "F#5/e" in p["maos"]["MD"] and p["armadura_estimada"] == "G"             # grafia pela armadura


@teste
def t_transcrever_casos_de_borda():
    import tempfile
    import transcrever as TR
    with tempfile.TemporaryDirectory() as d:
        casos = [
            ("pausa", {"MD": "C4/q r/q E4/q G4/q | C5/h r/h |"}, "4/4", 0),
            ("ligada", {"MD": "C4/h. D4/q~ | D4/h E4/h |"}, "4/4", 0),
            ("anacruse", {"MD": "G4/q | C5/q C5/q D5/q E5/q | C5/h. |"}, "4/4", 1),
            ("acorde-me", {"MD": "E4/q F4/q G4/q E4/q | D4/w |", "ME": "[C3,E3,G3]/h [C3,F3,A3]/h | [B2,F3,G3]/w |"},
             "4/4", 0),
            ("ternario", {"MD": "C4/q D4/e E4/e F4/q | G4/h. |", "ME": "C3/h. | G2/h. |"}, "3/4", 0),
        ]
        for nome, maos, comp, anac in casos:
            ex = _peca_tmp(d, nome, maos, comp, anac)
            evs, gr = simular(ex, jitter_ms=20, semente=1)
            p = TR.transcrever({"eventos": evs, "grade": gr}, compasso=comp, anacruse=anac, nome=nome)
            assert _notas_dsl(p) == _orig(ex), (nome, TR.texto_resumo(p))
        assert "r/q" in TR.transcrever({"eventos": simular(_peca_tmp(d, "p2", casos[0][1]), jitter_ms=10)[0],
                                        "grade": simular(_peca_tmp(d, "p2", casos[0][1]))[1]})["maos"]["MD"]
        # staccato não vira pausa
        ex = _peca_tmp(d, "stacc", {"MD": "C4/q' D4/q' E4/q' F4/q' | G4/w |"})
        evs, gr = simular(ex, jitter_ms=15, staccato=0.35, semente=2)
        p = TR.transcrever({"eventos": evs, "grade": gr}, nome="stacc")
        assert "r/" not in p["maos"]["MD"] and _notas_dsl(p) == _orig(ex), TR.texto_resumo(p)
        # jitter de 90 ms numa grade de colcheia: marca as notas ambíguas (não finge certeza)
        ex = carregar_peca("minueto-sol-petzold-md")
        evs, gr = simular(ex, jitter_ms=90, semente=5)
        p = TR.transcrever({"eventos": evs, "grade": gr}, compasso="3/4")
        assert p["ambiguidades"] and all(a.startswith("c. ") for a in p["ambiguidades"]), p["ambiguidades"]
        # sem clique: recusa com mensagem clara
        try:
            TR.transcrever({"eventos": evs, "grade": None})
            raise AssertionError("devia recusar")
        except TR.SemClique as e:
            assert "capturar --bpm" in str(e)


@teste
def t_transcrever_na_cli():
    with _raiz_temporaria() as P:
        (P.RAIZ / "exercicios" / "pecas").mkdir(parents=True)
        ex = carregar_peca("ode-alegria-md")
        evs, gr = simular(ex, jitter_ms=20, semente=1)
        arq = P.salvar_gravacao({"tipo": "livre", "eventos": evs, "grade": gr, "bpm": 80}, "ode-livro")
        def cli(*argv):
            args = P.construir_parser().parse_args(["transcrever", str(arq), *argv])
            with _ctx.redirect_stdout(io.StringIO()) as out:
                try:
                    args.func(args, {})
                except SystemExit as e:
                    return f"SAIU: {e}"
            return out.getvalue()
        out = cli("--nome", "minha-ode")
        assert "✓ salvo: exercicios/pecas/minha-ode.json" in out and "./piano ver minha-ode" in out, out
        d = _json.loads((P.RAIZ / "exercicios/pecas/minha-ode.json").read_text(encoding="utf-8"))
        assert d["origem"].startswith("transcrito do aluno") and d["bpm"] == 80
        assert cli("--nome", "minha-ode").startswith("SAIU: ✗") and "--forcar" in cli("--nome", "minha-ode")
        assert "✓ salvo" in cli("--nome", "minha-ode", "--forcar")
        assert "salvo" not in cli("--nome", "outra", "--so-mostrar")
        assert not (P.RAIZ / "exercicios/pecas/outra.json").exists()
        arq2 = P.salvar_gravacao({"tipo": "livre", "eventos": evs, "grade": None}, "sem-clique")
        args = P.construir_parser().parse_args(["transcrever", str(arq2), "--nome", "x"])
        try:
            args.func(args, {})
            raise AssertionError("devia sair")
        except SystemExit as e:
            assert "não tem clique" in str(e)


# ---------------------------------------------------------------- ouvir a gravação (item 4a)
@teste
@serial
def t_agenda_pontual():
    """Defeito (I1 da auditoria de 2026-12-17): no WSL o sleep às vezes acorda 5–16 ms atrasado; a Agenda
    (metrônomo, Ouvir a gravação) dormia até 2 ms antes de cada ação e chegava a sair 13 ms fora — e o teste de
    reprodução (±5 ms) falhava em ~metade das vezes. A Agenda promete ~1 ms em qualquer sistema."""
    from midi_io import Agenda
    t0 = _time.perf_counter() + 0.05
    ag = Agenda([(t0 + k * 0.25, lambda: None) for k in range(12)])     # semínimas a ♩=240: o sleep longo é o
    ag.start()                                                           # que acorda atrasado (antes: 6–9 ms)
    ag.join(6)
    atrasos = [(e - a[0]) * 1000 for e, a in zip(ag.executadas, ag.acoes)]
    assert len(atrasos) == 12 and min(atrasos) >= 0, atrasos
    assert max(atrasos) <= 2, f"pior atraso {max(atrasos):.2f} ms (margem {Agenda.MARGEM_S * 1000:.0f} ms)"


@teste
@serial
def t_ouvir_gravacao_ordem_tempos_e_parar():
    with _pagina_simulada(18775) as (P, url, req):
        ex = construir_escala(tom="C", tipo="pentacorde", maos="MD", figura="e", bpm=120)
        evs, gr = simular(ex, jitter_ms=10, semente=1)
        evs += [{"t": 2.1, "tipo": "cc", "cc": 64, "valor": 100, "canal": 0},
                {"t": 3.0, "tipo": "cc", "cc": 64, "valor": 0, "canal": 0},
                {"t": 2.5, "tipo": "on", "nota": 33, "vel": 90, "canal": 9}]          # clique do metrônomo: fica de fora
        arq = P.salvar_gravacao({"tipo": "escala", "exercicio": ex, "grade": gr, "eventos": evs,
                                 "avaliacao": {"aprovado": True}}, "pentacorde")
        rel = arq.relative_to(P.RAIZ).as_posix()
        antes = sorted(p.name for p in P.GRAV.rglob("*"))
        r = req("/api/ouvir_gravacao", {"arquivo": rel, "click": "som"})
        assert r["ok"] and r["spb"] == gr["spb"] and abs(r["b0"]) < 0.1, r
        assert r["clique"] and r["contagem"] == 4, r                                     # 1 compasso de 4/4 antes
        assert req("/api/ouvir_gravacao", {"arquivo": rel})["_http"] == 409             # um de cada vez
        assert _esperar(lambda: req("/api/status")["fase"] != "ouvindo", 15)
        msgs = req("/api/simular/saida", {})["mensagens"]
        esperado = sorted((e for e in evs if e.get("canal") != 9), key=lambda e: e["t"])
        tocou = [m for m in msgs if m[1][0] & 0x0F != 9][:len(esperado)]              # sem o clique (canal 10)
        tipo = {"on": 0x90, "off": 0x80, "cc": 0xB0}
        assert [m[1][0] for m in tocou] == [tipo[e["tipo"]] for e in esperado], "ordem"
        assert [m[1][1] for m in tocou] == [e.get("nota", e.get("cc")) for e in esperado], "notas"
        t1, m1 = esperado[0]["t"], tocou[0][0]
        desvios = [abs((m[0] - m1) - (e["t"] - t1)) * 1000 for m, e in zip(tocou, esperado)]
        assert max(desvios) <= 5, max(desvios)                                          # mesmos tempos (±5 ms)
        # metrônomo: contagem 1-2-3-4 (forte no 1), depois o clique segue no ♩ da rodada, no lugar onde soou
        cl = [m for m in msgs if m[1][0] == 0x99]
        assert [m[1][1] for m in cl[:5]] == [76, 77, 77, 77, 76], [m[1][1] for m in cl[:5]]
        assert max(abs((b[0] - a[0]) - gr["spb"]) for a, b in zip(cl, cl[1:])) * 1000 <= 5
        assert len(cl) >= 4 + int(ex["duracao_b"])
        assert abs((m1 - cl[0][0]) - (4 + r["b0"]) * gr["spb"]) * 1000 <= 5             # 1ª nota onde ela caiu
        assert msgs[-1][1] == [0xB0, 123, 0] and [0xB0, 64, 0] in [m[1] for m in msgs[-3:]]
        assert sorted(p.name for p in P.GRAV.rglob("*")) == antes                       # não grava nada
        assert req("/api/info")["sessao"]["rodadas"] == []                              # nem conta rodada
        # parar no meio: solta todas as notas e o pedal
        longo = [{"t": 1.0, "tipo": "on", "nota": 60, "vel": 70, "canal": 0},
                 {"t": 1.0, "tipo": "on", "nota": 64, "vel": 70, "canal": 0},
                 {"t": 1.05, "tipo": "cc", "cc": 64, "valor": 127, "canal": 0},
                 {"t": 9.0, "tipo": "off", "nota": 60, "vel": 0, "canal": 0},
                 {"t": 9.0, "tipo": "off", "nota": 64, "vel": 0, "canal": 0}]
        arq2 = P.salvar_gravacao({"tipo": "livre", "eventos": longo}, "longo")
        r2 = req("/api/ouvir_gravacao", {"arquivo": arq2.relative_to(P.RAIZ).as_posix()})
        assert r2["ok"] and not r2["clique"] and r2["contagem"] == 0 and r2["pre_s"] == 0     # sem grade: sem clique
        _time.sleep(0.8)
        t_parar = _time.perf_counter()
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] != "ouvindo", 2)
        assert _time.perf_counter() - t_parar < 1.0
        fimm = [m[1] for m in req("/api/simular/saida", {})["mensagens"]]
        assert [0x80, 60, 0] in fimm and [0x80, 64, 0] in fimm and [0xB0, 64, 0] in fimm and fimm[-1] == [0xB0, 123, 0]
        # erros claros
        assert "fora de gravacoes" in req("/api/ouvir_gravacao", {"arquivo": "../config.json"})["erro"]
        vazio = P.salvar_gravacao({"tipo": "livre", "eventos": []}, "vazio")
        r = req("/api/ouvir_gravacao", {"arquivo": vazio.relative_to(P.RAIZ).as_posix()})
        assert r["_http"] == 400 and "não tem notas" in r["erro"]


# ---------------------------------------------------------------- comparar (item 4b)
@teste
def t_comparar_setas_avisos_e_livre():
    import comparar as CP
    from avaliador import avaliar
    ex = construir_escala(tom="C", maos="MJ", figura="e", bpm=60)
    def grav(**k):
        evs, gr = simular(ex, semente=3, **k)
        return {"tipo": "escala", "exercicio": ex, "eventos": evs, "grade": gr, "avaliacao": avaliar(ex, evs, gr),
                "quando": "2026-12-13T10:00:00"}
    ruim, bom = grav(jitter_ms=70, erradas={3: 66, 9: 71}, assinc_me_ms=60), grav(jitter_ms=12)
    c = CP.comparar(ruim, bom)
    L = {l["medida"]: l for l in c["linhas"]}
    assert c["familia"] == "avaliado" and c["mesmo_exercicio"] and not c["avisos"]
    assert L["desvio médio do pulso"]["seta"] == "↓" and L["desvio médio do pulso"]["melhor"] == "B"
    assert L["notas erradas"]["melhor"] == "B" and L["assincronia das mãos"]["melhor"] == "B"
    assert L["♩ real"]["melhor"] is None                                     # neutro: nem melhor nem pior
    # os números são os do avaliador gravado (nada recalculado)
    assert L["desvio médio do pulso"]["a"] == ruim["avaliacao"]["tempo"]["desvio_medio_ms"]
    inv = CP.comparar(bom, ruim)
    assert {l["medida"] for l in inv["linhas"] if l["melhor"] == "A"} == set(c["melhorou"])
    igual = CP.comparar(bom, bom)
    assert not igual["melhorou"] and not igual["piorou"] and all(l["seta"] == "=" for l in igual["linhas"])
    # exercícios diferentes: compara, com aviso
    ex2 = construir_escala(tom="G", maos="MD", figura="q", bpm=60)
    evs, gr = simular(ex2, semente=1)
    outro = {"tipo": "escala", "exercicio": ex2, "eventos": evs, "grade": gr, "avaliacao": avaliar(ex2, evs, gr)}
    c = CP.comparar(bom, outro)
    assert not c["mesmo_exercicio"] and "exercícios diferentes" in c["avisos"][0]
    # livre × livre: medidas do 3a
    pe = carregar_peca("ode-alegria-mj")
    l1, l2 = simular(pe, jitter_ms=15, semente=1), simular(pe, jitter_ms=15, semente=1, hesitacao=(10, 1.2))
    c = CP.comparar({"tipo": "livre", "eventos": l2[0], "grade": l2[1]}, {"tipo": "livre", "eventos": l1[0], "grade": l1[1]})
    L = {l["medida"]: l for l in c["linhas"]}
    assert c["familia"] == "livre" and L["hesitações"]["a"] == 1 and L["hesitações"]["b"] == 0 and L["hesitações"]["melhor"] == "B"
    assert "sem gabarito" in c["avisos"][0]
    # avaliado × livre: base comum = medidas sem gabarito
    c = CP.comparar(bom, {"tipo": "livre", "eventos": bom["eventos"], "grade": bom["grade"]})
    assert c["familia"] == "livre" and "tipos diferentes" in c["avisos"][0]
    assert "Melhorou:" in CP.texto(c) and "Piorou:" in CP.texto(c)


@teste
def t_comparar_cli_e_api():
    with _pagina_simulada(18776) as (P, url, req):
        from avaliador import avaliar
        ex = construir_escala(tom="C", tipo="pentacorde", maos="MD", figura="q", bpm=60)
        arqs = []
        for j in (60, 10):
            evs, gr = simular(ex, jitter_ms=j, semente=2)
            arqs.append(P.salvar_gravacao({"tipo": "escala", "exercicio": ex, "eventos": evs, "grade": gr,
                                           "avaliacao": avaliar(ex, evs, gr)}, f"pentacorde-{j}"))
        rel = [a.relative_to(P.RAIZ).as_posix() for a in arqs]
        c = req(f"/api/comparar?a={rel[0]}&b={rel[1]}")
        assert c["familia"] == "avaliado" and "desvio médio do pulso" in c["melhorou"], c
        assert req("/api/comparar?a=../config.json&b=" + rel[1])["_http"] == 400
        args = P.construir_parser().parse_args(["comparar", str(arqs[0]), str(arqs[1])])
        with _ctx.redirect_stdout(io.StringIO()) as out:
            args.func(args, {})
        assert "desvio médio do pulso" in out.getvalue() and "↓ melhor" in out.getvalue(), out.getvalue()
        args = P.construir_parser().parse_args(["comparar", str(arqs[0]), str(arqs[1]), "--json"])
        with _ctx.redirect_stdout(io.StringIO()) as out:
            args.func(args, {})
        assert _json.loads(out.getvalue())["melhorou"]


# ---------------------------------------------------------------- memória estruturada (memória+RAG, passo a)
FIXTURES_REAIS = Path(__file__).resolve().parent.parent / "gravacoes" / "_testes"


def _hashes(pasta):
    import hashlib
    return {p.relative_to(pasta).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in sorted(Path(pasta).rglob("*")) if p.is_file()}


@_ctx.contextmanager
def _raiz_com_gravacoes(porta):
    """Raiz temporária com gravações de todos os tipos, salvas pelos caminhos reais (página simulada + terminal):
    uma aula gravada com rodadas de técnica/peça/leitura/ritmo/teoria e um plano com degrau; + as gravações
    reais de _testes/ (notas-web etc.), uma captura livre, um JSON quebrado, uma rodada sem notas."""
    import shutil
    from avaliador import avaliar
    with _pagina_com_planos(porta) as (P, url, req, PL):
        (PL.PLANOS / "t-degrau.json").write_text(_json.dumps({
            "titulo": "Degraus", "degrau": "D3", "comentario": "teste",
            "etapas": [{"titulo": "Escala", "degrau": "D2", "rodadas": 2, "min_aprovadas": 1,
                        "exercicio": {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 240",
                                      "habilidade": "ESC-01"}},
                       {"titulo": "Ode", "rodadas": 1, "min_aprovadas": 1,
                        "exercicio": {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-2", "bpm": 240}}]},
            ensure_ascii=False), encoding="utf-8")
        assert req("/api/aula/iniciar", {})["ok"]
        req("/api/novo", {"modo": "tecnica", "comando": "escala --tom C --maos MJ --figura e --bpm 240"})
        _rodada(req, {"jitter_ms": 5})
        _rodada(req, {"jitter_ms": 25, "erradas": {"3": 1}, "assinc_me_ms": 50})
        req("/api/novo", {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-2", "bpm": 240})
        _rodada(req, {"jitter_ms": 8})
        req("/api/novo", {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 2, "bpm": 200, "compassos": 1})
        _rodada(req, {"jitter_ms": 10})
        req("/api/novo", {"modo": "ritmo", "nivel": 1, "bpm": 200, "compassos": 1})
        _rodada(req, {"jitter_ms": 90})
        req("/api/novo", {"modo": "teoria", "tipos": "passo", "n": 1, "raizes": "E"})
        _tocar_teoria(req, ([64], "certa"))
        req("/api/sessao/fim", {})
        assert req("/api/plano/iniciar", {"id": "t-degrau"})["plano"]
        for _ in range(3):
            req("/api/novo", {})
            _rodada(req, {"jitter_ms": 6})
        assert req("/api/aula/encerrar", {"forcar": True, "motivo": "teste"}).get("ok")
        # terminal (mesmo formato de ./piano escala)
        ex = construir_escala(tom="G", maos="MD", figura="q", bpm=80)
        evs, gr = simular(ex, jitter_ms=15, semente=2, faltando={4})
        P.salvar_gravacao({"tipo": ex.get("tipo"), "exercicio": ex, "grade": gr, "eventos": evs,
                           "avaliacao": avaliar(ex, evs, gr)}, ex["titulo"])
        P.salvar_gravacao({"tipo": ex.get("tipo"), "exercicio": ex, "grade": gr, "eventos": [],
                           "avaliacao": avaliar(ex, [], gr)}, "vazia")
        P.salvar_gravacao({"tipo": "livre", "eventos": evs, "grade": gr}, "livre")
        quebrado = P.GRAV / "2026-12-01"
        quebrado.mkdir()
        (quebrado / "120000_quebrado.json").write_text('{"tipo": "escala", "avaliacao": {', encoding="utf-8")
        shutil.copytree(FIXTURES_REAIS / "2026-12-12", P.GRAV / "2026-12-12")      # formato real (página, 12/12)
        shutil.copytree(FIXTURES_REAIS, P.GRAV / "_testes")                         # e a pasta de testes (ignorada)
        yield P, url, req


@teste
def t_memoria_backfill_regressao_idempotente_reconstruir():
    import memoria as M
    with _raiz_com_gravacoes(18777) as (P, url, req):
        antes = _hashes(P.GRAV)
        con = M.conectar(P.RAIZ / "memoria.db")
        st = M.sincronizar(con, P.RAIZ)
        # regressão: o avaliador atual reproduz tudo o que foi gravado hoje; a única divergência conhecida é a
        # gravação real de 12/12 (avaliador anterior ao git: tocou a oitava inteira no lugar do pentacorde e o
        # trecho a mais contou como hesitação). Vale o gravado; fica no relatório.
        divs = [tuple(x) for x in con.execute("SELECT e.arquivo, d.campo FROM divergencia d JOIN execucao e "
                                               "ON e.id=d.execucao_id")]
        # (com o avaliador de 13/12 — clique como régua — ela diverge em mais campos; continua sendo a única)
        assert all(a.endswith("173939_pentacorde-5-dedos-de-do-maior-mao-direita-72-em.json") for a, c in divs), divs
        assert "vale o gravado" in M.relatorio_sincronizacao(con, st)
        assert st["novas"] > 15 and st["removidas"] == 0, st
        rows = {r["arquivo"]: r for r in con.execute("SELECT * FROM execucao")}
        assert not any("_testes" in a for a in rows)                                # pasta de teste ignorada
        # inválidas com motivo (fora das estatísticas)
        mot = {a.split("_", 1)[1]: r["motivo_invalida"] for a, r in rows.items() if not r["valida"]}
        assert "JSON corrompido" in mot["quebrado.json"]
        assert "não adivinho" in mot["livre.json"] and "nenhuma nota" in mot["vazia.json"]
        assert "nenhuma nota" in mot["ritmo-web.json"]                              # gravação real sem eventos
        # métricas = exatamente o que o avaliador gravou
        n_ok = 0
        for a, r in rows.items():
            if not r["valida"]:
                continue
            d = _json.loads((P.RAIZ / a).read_text(encoding="utf-8"))
            av = d["avaliacao"]
            assert r["aprovado"] == int(av["aprovado"]), a
            if isinstance(av.get("notas"), dict):
                assert (r["corretas"], r["erradas"], r["faltando"], r["extras"]) == tuple(
                    av["notas"][k] for k in ("corretas", "erradas", "faltando", "extras")), a
                assert r["desvio_medio_ms"] == av["tempo"]["desvio_medio_ms"] and r["bpm_real"] == av["tempo"]["bpm_real"]
                assert r["vel_cv_pct"] == av["dinamica"]["cv_pct"]
                n_err = con.execute("SELECT COUNT(*) FROM erro WHERE execucao_id=? AND tipo IN ('errada','faltou')",
                                    (r["id"],)).fetchone()[0]
                assert n_err == av["notas"]["erradas"] + av["notas"]["faltando"], a
                assert con.execute("SELECT COUNT(*) FROM nota WHERE execucao_id=?", (r["id"],)).fetchone()[0] == \
                    av["notas"]["esperadas"]
                n_ok += 1
            else:
                assert r["acerto_pct"] == av["acerto_pct"]
        assert n_ok >= 8, n_ok
        # tipos cobertos
        tipos = {r["tipo"] for r in rows.values() if r["valida"]}
        assert {"escala", "peca", "leitura", "teoria", "leitura-notas"} <= tipos, tipos
        # ligações: plano/etapa/degrau (etapa herda o do plano) e aula
        plano = con.execute("SELECT etapa, degrau, habilidade FROM execucao WHERE plano='t-degrau' ORDER BY quando, arquivo").fetchall()
        assert [tuple(x) for x in plano] == [(1, "D2", "ESC-01"), (1, "D2", "ESC-01"), (2, "D3", "REP-02")], [tuple(x) for x in plano]
        assert "Ode" in con.execute("SELECT exercicio FROM execucao WHERE plano='t-degrau' AND etapa=2").fetchone()[0]
        sem = con.execute("SELECT COUNT(*) FROM execucao WHERE degrau IS NULL AND valida=1").fetchone()[0]
        assert sem > 0                                                                # sem degrau = não informado
        assert con.execute("SELECT COUNT(*) FROM aula").fetchone()[0] == 1
        na_aula = con.execute("SELECT COUNT(*) FROM execucao WHERE aula_id IS NOT NULL").fetchone()[0]
        assert na_aula == 9, na_aula                                                  # 6 avulsas + 3 do plano
        erros_mj = con.execute("SELECT e.tipo, e.mao FROM erro e JOIN execucao x ON x.id=e.execucao_id "
                               "WHERE x.exercicio LIKE 'Escala de Dó maior — mãos juntas%'").fetchall()
        assert ("errada", "MD") in [tuple(x) for x in erros_mj] or ("errada", "ME") in [tuple(x) for x in erros_mj]
        # idempotente
        foto = M.instantaneo(con)
        st2 = M.sincronizar(con, P.RAIZ)
        assert st2["novas"] == 0 and st2["iguais"] == st["novas"] and M.instantaneo(con) == foto, st2
        con.close()
        # reconstruir: mesmo resultado, com backup
        st3 = M.reconstruir(P.RAIZ)
        assert st3["backup"] and (P.RAIZ / st3["backup"]).exists()
        con = M.conectar(P.RAIZ / "memoria.db")
        assert M.instantaneo(con) == foto
        con.close()
        assert _hashes(P.GRAV) == antes                                               # gravacoes/ intocada


@teste
def t_memoria_divergencia_e_migracao():
    import sqlite3
    import memoria as M
    from avaliador import avaliar
    with _raiz_temporaria() as P:
        ex = construir_escala(tom="C", maos="MD", figura="q", bpm=80)
        evs, gr = simular(ex, jitter_ms=15, semente=1)
        av = avaliar(ex, evs, gr)
        av["tempo"]["desvio_medio_ms"] = 99.0                     # veredito gravado ≠ avaliador atual
        arq = P.salvar_gravacao({"tipo": "escala", "exercicio": ex, "grade": gr, "eventos": evs, "avaliacao": av}, "x")
        con = M.conectar(P.RAIZ / "memoria.db")
        st = M.sincronizar(con, P.RAIZ)
        assert st["divergencias"] == 1
        r = con.execute("SELECT desvio_medio_ms FROM execucao").fetchone()
        assert r[0] == 99.0                                       # vale o gravado
        txt = M.relatorio_sincronizacao(con, st)
        assert "desvio_medio_ms gravado 99.0" in txt and "nada foi corrigido" in txt, txt
        # arquivo apagado pelo aluno → some do banco (derivado)
        con.close()
        arq.unlink()
        con = M.conectar(P.RAIZ / "memoria.db")
        assert M.sincronizar(con, P.RAIZ)["removidas"] == 1
        assert con.execute("SELECT COUNT(*) FROM divergencia").fetchone()[0] == 0    # cascata
        con.close()
        # migração nova → backup com carimbo antes de mexer no schema
        mig = M.MIGRACOES + [(99, "CREATE TABLE teste_mig (x INTEGER);")]
        antigo = M.BACKUPS
        M.BACKUPS = P.RAIZ / "backups"
        try:
            con = M.conectar(P.RAIZ / "memoria.db", mig)
            assert M.versao_schema(con) == 99
            con.close()
            v = max(n for n, _ in M.MIGRACOES)
            bk = list((P.RAIZ / "backups").glob(f"memoria-*-antes-migracao-{v}-para-99.db"))
            assert len(bk) == 1, list((P.RAIZ / "backups").iterdir())
            con = sqlite3.connect(bk[0])
            assert M.versao_schema(con) == v                      # o backup é o banco de antes (não migrado)
            con.close()
        finally:
            M.BACKUPS = antigo
        assert M.chave_exercicio("Escala de Dó maior — mãos juntas — 1 oitava — ♩=60 em colcheias") == \
            "Escala de Dó maior — mãos juntas — 1 oitava — em colcheias"
        assert M.chave_exercicio("Leitura rítmica — nível 4 — 4/4 — ♩=60") == "Leitura rítmica — nível 4 — 4/4"


def _gravar_em(P, quando, rotulo, dados):
    """Gravação no formato real, com data/hora escolhidas (para histórico de vários dias)."""
    pasta = P.GRAV / quando[:10]
    pasta.mkdir(parents=True, exist_ok=True)
    f = pasta / f"{quando[11:19].replace(':', '')}_{rotulo}.json"
    f.write_text(_json.dumps(dict(versao=1, quando=quando, **dados), ensure_ascii=False), encoding="utf-8")
    return f


def _dias_de_treino(P, dias=5):
    from avaliador import avaliar
    mj = construir_escala(tom="C", maos="MJ", figura="q", bpm=60)
    for k in range(dias):
        for j in range(2):
            ex = dict(mj, bpm=60 + 4 * k)
            ex["titulo"] = mj["titulo"].replace("♩=60", f"♩={60 + 4 * k}")
            evs, gr = simular(ex, jitter_ms=55 - 10 * k, assinc_me_ms=-50, semente=10 * k + j)   # −50 = ME atrasada
            _gravar_em(P, f"2026-12-{10 + k:02d}T10:0{j}:00", "escala-mj",
                       {"tipo": "escala", "exercicio": ex, "grade": gr, "eventos": evs, "avaliacao": avaliar(ex, evs, gr)})
    sol = construir_escala(tom="G", maos="MD", figura="q", bpm=60)
    for j in range(2):
        evs, gr = simular(sol, jitter_ms=20, semente=j)
        _gravar_em(P, f"2026-12-{10 + dias - 1:02d}T11:0{j}:00", "escala-sol",
                   {"tipo": "escala", "exercicio": sol, "grade": gr, "eventos": evs, "avaliacao": avaliar(sol, evs, gr)})


@teste
def t_memoria_consultas():
    import consultas as C
    import memoria as M
    with _raiz_temporaria() as P:
        _dias_de_treino(P, 5)
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        h = C.historico(con, exercicio="mãos juntas")
        assert h["n"] == 10 and h["suficiente"], h
        tend = {t["campo"]: t for t in h["tendencias"]}
        assert tend["desvio_medio_ms"]["status"] == "melhorou" and tend["bpm_alvo"]["status"] == "melhorou", tend
        txt = C.texto_historico(h)
        assert "10 tentativa(s)" in txt and "desvio médio" in txt and "melhorou" in txt, txt
        # mesmo exercício em ♩ diferentes = o mesmo exercício
        assert len({t["exercicio"] for t in h["tentativas"]}) == 1
        # poucas amostras: não vira tendência
        h = C.historico(con, exercicio="Sol maior")
        assert h["n"] == 2 and not h["suficiente"]
        assert all(t["status"] == "dados insuficientes" for t in h["tendencias"])
        assert "dados insuficientes" in C.texto_historico(h) and "→" not in C.texto_historico(h)
        assert "ambiguo" in C.historico(con, exercicio="Escala")
        assert "nenhuma" in C.historico(con, exercicio="Minueto")["erro"]
        # perfil: mãos juntas desencontradas, ME atrasa, em todas as aulas
        p = C.perfil_erros(con, 6)
        textos = [a["texto"] for a in p["achados"]]
        assert any("mãos juntas desencontradas" in t and "ME atrasa" in t and "em 5 das últimas 5 aulas" in t
                   for t in textos), textos
        assert any(t.startswith("ME atrasa ~") for t in textos), textos
        assert not any(t.startswith("MD atrasa") for t in textos), textos
        # com 2 aulas: tudo "dados insuficientes"
        p2 = C.perfil_erros(con, 2)
        assert not p2["achados"] and p2["insuficientes"] and "dados insuficientes" in C.texto_perfil(p2)
        a = C.aulas(con, 3)
        assert [x["data"] for x in a] == ["2026-12-14", "2026-12-13", "2026-12-12"] and a[0]["execucoes"] == 4
        con.close()
        # CLI
        def cli(*argv, cfg=None):
            args = P.construir_parser().parse_args(list(argv))
            with _ctx.redirect_stdout(io.StringIO()) as out:
                try:
                    args.func(args, cfg or {})
                except SystemExit as e:
                    return f"SAIU: {e}"
            return out.getvalue()
        assert "mãos juntas desencontradas" in cli("perfil-erros")
        assert "10 tentativa(s)" in cli("historico", "--exercicio", "mãos juntas")
        assert _json.loads(cli("historico", "--exercicio", "mãos juntas", "--json"))["n"] == 10
        assert "2026-12-14: 4 execuções" in cli("aulas")
        assert "Memória: 12 execuções" in cli("memoria")
        assert "desligada" in cli("perfil-erros", cfg={"memoria": False})


def _rodada_sint(P, quando, ex, rotulo, **kw):
    from avaliador import avaliar
    evs, gr = simular(ex, **kw)
    return _gravar_em(P, quando, rotulo, {"tipo": ex.get("tipo"), "exercicio": ex, "grade": gr, "eventos": evs,
                                          "avaliacao": avaliar(ex, evs, gr)})


def _aulas_com_padroes(P, dias=("10", "11", "12", "13"), blocos=3, primeira_ruim=True, aquecimento=True):
    """Cada dia: `blocos` exercícios com 3 rodadas (a 1ª adiantada e solta se `primeira_ruim`); a partir do 2º dia,
    um pentacorde em mínimas com a nota 3 segurada demais e a 4 faltando; nos 2 últimos dias, a escala de Sol ME com
    3 notas erradas; no último, um aquecimento (sessão com conduta) com a 1ª rodada ruim."""
    exs = [construir_escala(tom=t, maos="MD", figura="q", bpm=60) for t in ("C", "G", "D")][:blocos]
    minimas = construir_escala(tom="C", tipo="pentacorde", maos="MD", figura="h", bpm=60)   # sem legato: mede "longa"
    sol_me = construir_escala(tom="G", maos="ME", figura="q", bpm=60)
    for n, dia in enumerate(dias):
        for b, ex in enumerate(exs):
            for r in range(3):
                ruim = primeira_ruim and r == 0
                _rodada_sint(P, f"2026-12-{dia}T10:{b}{r}:00", ex, f"bloco{b}", atraso_ms=-90 if ruim else 0,
                             jitter_ms=45 if ruim else 6, semente=100 * n + 10 * b + r)
        if n >= 1:
            _rodada_sint(P, f"2026-12-{dia}T11:00:00", minimas, "minimas", jitter_ms=6, duracoes={2: 2.9},
                         faltando={3}, semente=n)
        if n >= len(dias) - 2:
            _rodada_sint(P, f"2026-12-{dia}T11:10:00", sol_me, "sol-me", jitter_ms=6,
                         erradas={1: 56, 2: 58, 3: 61}, semente=n)
    if aquecimento:
        dia = dias[-1]
        f_ex = construir_escala(tom="F", maos="MD", figura="q", bpm=60)
        arqs = [_rodada_sint(P, f"2026-12-{dia}T09:0{r}:00", f_ex, "aquec", atraso_ms=-90 if r == 0 else 0,
                             jitter_ms=120 if r == 0 else 6, semente=r) for r in range(2)]
        _gravar_em(P, f"2026-12-{dia}T09:05:00", "plano-sessao-aquec",
                   {"tipo": "plano-sessao", "plano": "t-aquec", "titulo": "aquecimento", "status": "concluida",
                    "etapas": [{"conduta": {"tipo": "aquecimento", "respeitada": True},
                                "rodadas": [{"arquivo": a.relative_to(P.RAIZ).as_posix()} for a in arqs]}]})


@teste
def t_perfil_padroes_de_comportamento():
    import consultas as C
    import memoria as M
    with _raiz_temporaria() as P:
        _aulas_com_padroes(P)
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        p = C.perfil_erros(con, 6)
        pad = {x["item"]: x for x in p["padroes"]}
        # 1) 1ª rodada pior: os 3 blocos da última aula (o aquecimento fica fora), em todas as 4 aulas
        pr = pad["1ª rodada pior"]
        assert (pr["piores"], pr["blocos"], pr["dias"], pr["de"]) == (3, 3, 4, 4), pr
        assert pr["desvio_primeira_ms"] > pr["desvio_seguintes_ms"] + 30, pr
        assert "em 3 de 3 blocos na última aula" in pr["texto"] and "em 4 das últimas 4 aulas" in pr["texto"], pr
        assert all("Escala de Fá" not in (b["exercicio"] or "") for b in pr["blocos_detalhe"])
        # 2) entra adiantado só na 1ª rodada (o aquecimento conta, marcado)
        ad = pad["entra adiantado"]
        assert ad["quando"] == "só na 1ª rodada" and ad["aquecimento"] == 1 and ad["seguintes_adiantadas"] == 0, ad
        assert ad["adiantadas"] == 4 and ad["primeiras"] == 6, ad          # 3 blocos + aquecimento de 6 primeiras
        assert "(1 de aquecimento)" in ad["texto"] and "1ºs ataques -" in ad["texto"], ad["texto"]
        # 3) mínima segurada demais e a seguinte faltando, em 3 das 4 aulas
        lg = pad["nota longa engole a seguinte"]
        assert (lg["vezes"], lg["dias"], lg["de"]) == (3, 3, 4), lg
        assert lg["exemplo"]["valor_b"] == 2 and lg["exemplo"]["segurou_b"] > 2.5 and lg["exemplo"]["compasso"] == 2
        assert "segurou 2,9 t de 2 t" in lg["texto"] or "segurou 2,8" in lg["texto"], lg["texto"]
        # 4) as 3 notas erradas da escala de Sol ME viram uma linha só
        textos = [a["texto"] for a in p["achados"]]
        assert any(t.startswith("Escala de Sol maior — mão esquerda") and "3 notas diferentes" in t
                   and "em 2 das últimas 4 aulas" in t for t in textos), textos
        assert not any(t.startswith("erra ") and "(ME)" in t for t in textos), textos
        # texto curto: padrões primeiro
        txt = C.texto_perfil(p)
        assert txt.splitlines()[1].startswith("  ▸ 1ª rodada pior") and len(txt.splitlines()) <= 10, txt
        con.close()
        # --json traz os padrões
        args = P.construir_parser().parse_args(["perfil-erros", "--json"])
        with _ctx.redirect_stdout(io.StringIO()) as out:
            args.func(args, {})
        assert {x["item"] for x in _json.loads(out.getvalue())["padroes"]} >= {"1ª rodada pior", "entra adiantado"}


@teste
def t_perfil_padroes_insuficientes_e_sem_falso_positivo():
    import consultas as C
    import memoria as M
    with _raiz_temporaria() as P:                   # 2 aulas, 2 blocos: nada vira tendência
        _aulas_com_padroes(P, dias=("10", "11"), blocos=2, aquecimento=False)
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        p = C.perfil_erros(con, 6)
        itens = {x["item"]: x for x in p["padroes"]}
        assert not itens.keys() & {"1ª rodada pior", "nota longa engole a seguinte"}, itens.keys()
        ins = " | ".join(p["insuficientes"])
        assert "1ª rodada × seguintes (2 bloco(s) na última aula)" in ins, ins
        assert "nota longa engolindo a seguinte (2 aula(s) com duração medida)" in ins, ins
        # a contagem da última aula (4 primeiras rodadas) pode sair, mas nunca como tendência entre aulas
        if "entra adiantado" in itens:
            assert "dados insuficientes nas outras aulas (2 aula(s) com dado)" in itens["entra adiantado"]["texto"]
            assert "das últimas" not in itens["entra adiantado"]["texto"]
        con.close()
    with _raiz_temporaria() as P:                   # 1 aula com 2 primeiras rodadas com clique: insuficiente
        _aulas_com_padroes(P, dias=("10",), blocos=2, aquecimento=False)
        os.remove(next((P.GRAV / "2026-12-10").glob("*sol-me.json")))
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        p = C.perfil_erros(con, 6)
        assert p["padroes"] == [] and "entra adiantado (2 bloco(s) com clique na última aula)" in p["insuficientes"]
        con.close()
    with _raiz_temporaria() as P:                   # 1ª rodada tão boa quanto as outras: nada a dizer
        _aulas_com_padroes(P, primeira_ruim=False, aquecimento=False)
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        itens = {x["item"] for x in C.perfil_erros(con, 6)["padroes"]}
        assert not itens & {"1ª rodada pior", "entra adiantado"}, itens
        con.close()


@teste
def t_memoria_migracao_5_rele_as_gravacoes():
    """Banco antigo (schema 4): a migração 5 acrescenta ♩ do início e duração da nota e a próxima sincronização
    relê as gravações para preenchê-las (backup antes, como toda migração)."""
    import memoria as M
    with _raiz_temporaria() as P:
        antigo = M.BACKUPS
        M.BACKUPS = P.RAIZ / "backups"
        try:
            _aulas_com_padroes(P, dias=("10",), blocos=1, aquecimento=False)
            db = P.RAIZ / "memoria.db"
            con = M.conectar(db)
            M.sincronizar(con, P.RAIZ)
            with con:                               # volta o banco ao schema 4 (como estava antes da aula 5)
                for t, c in (("execucao", "bpm_inicio"), ("nota", "duracao"), ("nota", "valor_b"),
                             ("nota", "dur_tocada_b")):
                    con.execute(f"ALTER TABLE {t} DROP COLUMN {c}")
                con.execute("UPDATE meta SET valor='4' WHERE chave='schema_versao'")
            con.close()
            con = M.conectar(db)
            assert M.versao_schema(con) == max(n for n, _ in M.MIGRACOES)
            n = con.execute("SELECT COUNT(*) FROM execucao").fetchone()[0]
            st = M.sincronizar(con, P.RAIZ)
            assert st["atualizadas"] == n and st["novas"] == 0, st
            assert con.execute("SELECT COUNT(*) FROM execucao WHERE bpm_inicio IS NULL").fetchone()[0] == 0
            assert con.execute("SELECT COUNT(*) FROM nota WHERE duracao IS NOT NULL").fetchone()[0] > 0
            assert M.sincronizar(con, P.RAIZ)["iguais"] == n
            con.close()
            assert list(M.BACKUPS.glob("memoria-*antes-migracao-4-para-*.db")), list(M.BACKUPS.iterdir())
        finally:
            M.BACKUPS = antigo


# ---------------------------------------------------------------- resumo da aula + pós-aula (passo c)
HIST_PREENCHIDO = """# Aula de {data} — semana 1 da ementa

- Duração: 55 min · Situação: concluída

## Objetivos
- **Micro** (habilidades): ESC-01 em D3 (passou a 108), TEC-01 em D2.
- **Macro** (semana): Semana 1 · 2/4 objetivos centrais fechados — falta leitura e ritmo.
- Ritmo na ementa: no ritmo

## Observações do professor
- Pontos fortes (com número): desvio 18 ms na escala.
- Prioridade 1: polegar atrasa na passagem da descida.
- Decisões (ex.: manter a semana, subir ♩, trocar peça): a escala de Dó saturou em D3; amanhã D4 com variação.
"""


@teste
def t_resumo_da_aula_e_pos_aula():
    import pos_aula as PA
    import resumo_aula as R
    with _raiz_com_gravacoes(18778) as (P, url, req):
        raiz = P.RAIZ
        (raiz / "config.json").write_text(_json.dumps({"memoria": True, "resumo_aula": True, "busca": False}),
                                          encoding="utf-8")
        hoje = next(p.name for p in P.GRAV.iterdir() if any(p.glob("aula-*.json")))
        # sem histórico escrito: só métricas, sem #saturou/#avancou
        o = PA.rodar(raiz)
        assert not o["erros"] and o["resumo"].startswith("historico/resumos/" + hoje), o
        txt = (raiz / o["resumo"]).read_text(encoding="utf-8")
        assert "histórico da aula ainda não escrito" in txt and "#saturou" not in txt and "#avancou" not in txt, txt
        corpo = [ln for ln in txt.splitlines() if ln.startswith("-") or ln.startswith("  -")]
        assert 3 <= len(corpo) <= 15, corpo
        assert all(re.match(r"^ *- (\[métrica\]|\[dito na aula\]|\(inferência\)|macro: não registrado|histórico|dados)", ln)
                   for ln in corpo), corpo
        assert "#micro" in txt and "ESC-01 · D2" in txt                              # habilidade e degrau do plano
        # com o histórico preenchido: o que foi dito entra com a fonte; saturou porque foi dito
        (raiz / "historico").mkdir(exist_ok=True)
        (raiz / "historico" / f"{hoje}.md").write_text(HIST_PREENCHIDO.format(data=hoje), encoding="utf-8")
        o = PA.rodar(raiz)
        txt = (raiz / o["resumo"]).read_text(encoding="utf-8")
        for t in ("#micro", "#macro", "#dificuldade", "#saturou"):
            assert t in txt, (t, txt)
        assert "#avancou" not in txt                                                  # ninguém disse que avançou
        assert "[dito na aula] macro: Semana 1 · 2/4" in txt and "[dito na aula] prioridade: polegar" in txt
        assert len([ln for ln in txt.splitlines() if ln.startswith("-") or ln.startswith("  -")]) <= 15
        # tabela espelha os .md (derivada)
        import memoria as M
        con = M.conectar(raiz / "memoria.db")
        assert con.execute("SELECT COUNT(*) FROM resumo_aula").fetchone()[0] == 1   # mesmo nome: sobrescreveu
        con.close()
        # falha no resumo não impede o resto; vai para o log
        orig = R.gerar
        R.gerar = lambda *a, **k: 1 / 0
        try:
            o = PA.rodar(raiz)
        finally:
            R.gerar = orig
        assert o["erros"] == ["resumo"] and o["memoria"], o
        log = (raiz / "logs" / "pos-aula.log").read_text(encoding="utf-8")
        assert "ZeroDivisionError" in log
        # flags desligam cada parte
        (raiz / "config.json").write_text(_json.dumps({"memoria": False, "resumo_aula": False, "busca": False}),
                                          encoding="utf-8")
        o = PA.rodar(raiz)
        assert "desligad" in o["memoria"] and o["resumo"] is None or "desligad" in (o["resumo"] or ""), o
        assert o["indice"].startswith("desligado")


@teste
def t_atalho_encerrar_chama_pos_aula_depois():
    """O ./piano de verdade numa pasta temporária, com um 'Python do Windows' falso."""
    import shutil
    import subprocess
    tutor = Path(__file__).resolve().parent.parent
    with _tmp.TemporaryDirectory() as d:
        d = Path(d)
        shutil.copy2(tutor / "piano", d / "piano")
        (d / "scripts").symlink_to(tutor / "scripts")
        (d / "gravacoes").mkdir()
        falso = d / "pywin.sh"
        def config(rc):
            falso.write_text(f"#!/bin/bash\necho \"[windows] $@\"\necho fim-windows > {d}/ordem.txt\nexit {rc}\n")
            falso.chmod(0o755)
            win = subprocess.run(["wslpath", "-w", str(falso)], capture_output=True, text=True).stdout.strip()
            (d / "config.json").write_text(_json.dumps({"python_windows": win, "busca": False}), encoding="utf-8")
        config(0)
        r = subprocess.run([str(d / "piano"), "aula", "encerrar"], capture_output=True, text=True, timeout=120,
                           stdin=subprocess.DEVNULL)
        assert r.returncode == 0, r
        assert "[windows]" in r.stdout and "aula encerrar" in r.stdout
        assert r.stdout.index("[windows]") < r.stdout.index("Pós-aula:"), r.stdout    # depois do encerramento
        assert (d / "logs" / "pos-aula.log").exists() and (d / "memoria.db").exists()
        assert not (tutor / "logs" / "pos-aula.log").exists() or \
            "pywin" not in (tutor / "logs" / "pos-aula.log").read_text(encoding="utf-8")
        # encerramento falhou no Windows: devolve o mesmo código e não roda o pós-aula
        (d / "logs" / "pos-aula.log").unlink()
        config(3)
        r = subprocess.run([str(d / "piano"), "aula", "encerrar"], capture_output=True, text=True, timeout=60,
                           stdin=subprocess.DEVNULL)
        assert r.returncode == 3 and "Pós-aula" not in r.stdout and not (d / "logs" / "pos-aula.log").exists()
        # outros comandos de aula: sem pós-aula
        config(0)
        r = subprocess.run([str(d / "piano"), "aula", "status"], capture_output=True, text=True, timeout=60,
                           stdin=subprocess.DEVNULL)
        assert r.returncode == 0 and "Pós-aula" not in r.stdout


@teste
def t_aula_so_encerra_depois_de_45_min():
    """Pedido do aluno (2026-12-20, aula 4 encerrada com 38 min): `aula encerrar` só a partir de 45 min;
    antes, só com forcar + motivo (gravado na aula). A página fechando continua virando 'interrompida'."""
    import web as W
    with _pagina_simulada(18814) as (P, url, req):
        assert req("/api/aula/iniciar", {})["ok"]
        r = req("/api/aula/encerrar", {})
        assert r.get("_http") == 409 and r["trava"] and "45 min" in r["erro"] and "--forcar" in r["erro"], r
        assert 44.9 * 60 < r["faltam_s"] <= 45 * 60, r
        st_ = req("/api/aula")["aula"]
        assert st_["minimo_s"] == 2700 and st_["faltam_s"] > 0 and W.E.hub.aula.estado == "gravando"
        r = req("/api/aula/encerrar", {"forcar": True, "motivo": "  "})
        assert r.get("_http") == 400 and "--motivo" in r["erro"], r
        W.E.hub.aula.perf0 -= 46 * 60                       # 46 min depois: liberado, sem forcar
        assert req("/api/aula")["aula"]["faltam_s"] == 0
        r = req("/api/aula/encerrar", {})
        assert r["ok"] and r["estado"] == "encerrada" and not r["motivo"], r
        # antes do mínimo, a pedido do aluno: encerra e grava o motivo
        assert req("/api/aula/iniciar", {})["ok"]
        r = req("/api/aula/encerrar", {"forcar": True, "motivo": "aluno precisou sair"})
        assert r["ok"] and r["estado"] == "encerrada" and "aluno precisou sair" in r["motivo"], r
        d = _json.loads((P.RAIZ / r["arquivo"]).read_text(encoding="utf-8"))
        assert "antes do mínimo" in d["motivo"] and "aluno precisou sair" in d["motivo"]
    with _pagina_simulada(18815, {"aula_min_min": 0}) as (P, url, req):  # config desliga a trava
        assert req("/api/aula/iniciar", {})["ok"]
        assert not req("/api/aula")["aula"]["faltam_s"]
        assert req("/api/aula/encerrar", {})["ok"]


@teste
def t_plano_habilidade_do_plano_vale_na_validacao_e_etapa_certa():
    """Defeitos achados na memória: (1) a validação montava a etapa sem a habilidade do plano (a página monta com
    ela) → plano 'válido' quebrava no meio; (2) com a etapa sem partitura, Tocar repetia a partitura anterior e a
    rodada contava para a etapa errada."""
    with _pagina_com_planos(18784) as (P, url, req, PL):
        ruim = {"titulo": "x", "habilidade": "ESC-01", "etapas": [
            {"titulo": "Escala", "rodadas": 1, "exercicio": {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --articulacao legato"}},
            {"titulo": "Ode", "rodadas": 1, "exercicio": {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-2"}}]}
        (PL.PLANOS / "ruim.json").write_text(_json.dumps(ruim), encoding="utf-8")
        r = req("/api/plano/iniciar", {"id": "ruim"})
        assert r.get("_http") == 400 and "etapa 2" in r["erro"] and "legato" in r["erro"], r
        bom = {"titulo": "y", "etapas": [
            {"titulo": "Escala", "rodadas": 1, "exercicio": {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura e --bpm 240"}},
            {"titulo": "Ode", "rodadas": 1, "exercicio": {"modo": "peca", "nome": "ode-alegria-mj", "compassos": "1-2", "bpm": 240}}]}
        (PL.PLANOS / "bom.json").write_text(_json.dumps(bom), encoding="utf-8")
        assert req("/api/plano/iniciar", {"id": "bom"})["plano"]
        req("/api/novo", {})
        _rodada(req, {"jitter_ms": 5})                       # etapa 1 feita → plano na etapa 2
        r = req("/api/tocar", {"contagem": 1})               # sem gerar a partitura da etapa 2
        assert r.get("_http") == 409 and "etapa atual" in r["erro"], r
        assert "Ode" in req("/api/novo", {})["ex"]["titulo"]
        res = _rodada(req, {"jitter_ms": 5})
        d = _json.loads((P.RAIZ / res["arquivo"]).read_text(encoding="utf-8"))
        assert d["exercicio"]["_plano_etapa"] == ["bom", 1]


# ---------------------------------------------------------------- busca local (passo d): roda na .venv-busca
@teste
def t_busca_offline_na_venv():
    import subprocess
    py = Path(__file__).resolve().parent.parent / ".venv-busca" / "bin" / "python"
    if not py.exists():
        print("    (pulado: .venv-busca não instalada)")
        return
    r = subprocess.run([str(py), str(Path(__file__).resolve().parent / "testes_busca.py")], capture_output=True,
                       text=True, timeout=900, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert "testes da busca passaram" in r.stdout


# ---------------------------------------------------------------- avaliador: mãos que dividem notas
@teste
def t_maos_juntas_dividindo_nota_me_atrasada_nao_vira_nota_errada():
    """Defeito (achado em 2026-12-13, correção aprovada pelo aluno): escala de Dó MJ em colcheias (as duas mãos
    tocam o Dó4) com a ME atrasada ≥ 30 ms → o alinhamento escorregava e marcava notas certas como erradas.
    Agora as mãos são separadas antes de alinhar; o atraso aparece como assincronia, não como nota errada."""
    for tom in ("C", "G"):
        ex = construir_escala(tom=tom, maos="MJ", figura="e", bpm=60)
        for atraso in (30, 50, 80):
            for sem in range(6):
                av = avaliar(ex, *simular(ex, jitter_ms=10, assinc_me_ms=-atraso, semente=sem))
                n = av["notas"]
                assert n["erradas"] == n["faltando"] == n["extras"] == 0, (tom, atraso, sem, av["observacoes"][:2])
                assert av["maos"]["md_menos_me_ms"] < 0                       # quem atrasa é a ME
        av = avaliar(ex, *simular(ex, jitter_ms=10, assinc_me_ms=-50, semente=1))
        assert av["maos"]["assincronia_media_ms"] > 40 and not av["aprovado"]   # o atraso continua cobrado
    # sem clique (pulso próprio): idem
    ex = construir_escala(tom="C", maos="MJ", figura="e", bpm=60)
    av = avaliar(ex, simular(ex, jitter_ms=10, assinc_me_ms=-50, semente=2)[0])
    assert av["notas"]["erradas"] == av["notas"]["faltando"] == 0, av["observacoes"][:2]
    # erros de verdade continuam aparecendo, no lugar e na mão certos
    i_md = next(i for i, x in enumerate(ex["notas"]) if x["mao"] == "MD" and x["p"] == 62)       # Ré4 da MD
    i_me = next(i for i, x in enumerate(ex["notas"]) if x["mao"] == "ME" and x["p"] == 55)       # Sol3 da ME
    i_f = next(i for i, x in enumerate(ex["notas"]) if x["mao"] == "ME" and x["p"] == 52)        # Mi3 da ME
    for atraso in (0, 50):
        av = avaliar(ex, *simular(ex, jitter_ms=10, assinc_me_ms=-atraso, semente=3,
                                  erradas={i_md: 66, i_me: 57}, faltando={i_f}))
        errs = {(d["mao"], d["esperada"], d.get("tocada")) for d in av["detalhe"] if d["status"] == "errada"}
        falt = {(d["mao"], d["esperada"]) for d in av["detalhe"] if d["status"] == "faltou"}
        assert errs == {("MD", "Ré4", "Fá#4"), ("ME", "Sol3", "Lá3")}, (atraso, errs)
        assert falt == {("ME", "Mi3")}, (atraso, falt)
    # Dó4 tocado pela "outra mão" na hora da ME: conta para a ME (a altura comum vai para quem a espera ali)
    evs, gr = simular(ex, jitter_ms=5, semente=4)
    assert avaliar(ex, evs, gr)["notas"]["corretas"] == len(ex["notas"])


# ---------------------------------------------------------------- sessões ligadas à aula (prompts/sessoes-ligadas-a-aula.md)
def _sessoes(P, prefixo):
    return [_json.loads(f.read_text(encoding="utf-8")) for f in sorted(P.GRAV.glob(f"*/*_{prefixo}*.json"))]


def _avulso_teoria(req, **extra):
    corpo = {"etapa": dict({"titulo": "Semitom", "rodadas": 1, "min_aprovadas": 1,
                            "exercicio": {"modo": "teoria", "tipos": "passo", "n": 1, "raizes": "E"}},
                           **extra.pop("etapa_extra", {}))}
    corpo.update(extra)
    return req("/api/professor/abrir", corpo)


@teste
def t_aula_avulso_com_aula_gravando_liga_tudo():
    """(a) avulso, sessão livre, --substituir e terminal pela página, com aula gravando → "aula" = data da aula."""
    import aula as A
    hoje = f"aula 1 - {_date.today():%Y%m%d}"                       # id da 1ª aula (nenhuma antes no teste)
    with _pagina_com_planos(18790) as (P, url, req, PL):
        assert req("/api/aula/iniciar", {})["ok"]
        r = _avulso_teoria(req)
        assert r["ok"] and r["aula"] == hoje and r["avisos"] == [], r
        assert req("/api/professor/status")["plano"] and req("/api/info")["plano"]["aula"] == hoje
        _tocar_teoria(req)
        s = _sessoes(P, "plano-sessao-avulso")
        assert len(s) == 1 and s[0]["aula"] == hoje, s
        assert all(d.get("aula") == hoje for d in _sessoes(P, "teoria") if d["tipo"] == "teoria")   # rodada também
        # --substituir: o interrompido também vai para a aula
        assert _avulso_teoria(req, etapa_extra={"rodadas": 3})["ok"]
        _tocar_teoria(req)
        r = _avulso_teoria(req, substituir=True)
        assert r["ok"], r
        req("/api/plano/abandonar", {})
        s = _sessoes(P, "plano-sessao-avulso")
        assert [d["aula"] for d in s] == [hoje] * 2 and {d["status"] for d in s} == {"concluida", "interrompida"}, s
        # sessão que o aluno começa sozinho (livre)
        req("/api/novo", {"modo": "teoria", "tipos": "passo", "n": 1, "raizes": "E"})
        _tocar_teoria(req)
        assert req("/api/sessao/fim", {})["arquivo"]
        assert _sessoes(P, "teoria-sessao-web")[-1]["aula"] == hoje
        # comando de terminal pela página
        rem = A.EntradaRemota(url, "escala --tom C")
        try:
            assert rem.aula_data == hoje
            P.salvar_gravacao({"tipo": "escala", "eventos": [], "avaliacao": {"aprovado": False}}, "escala-terminal")
        finally:
            rem.fechar()
        assert _sessoes(P, "escala-terminal")[-1]["aula"] == hoje
        st = A._req(url + "/api/aula")
        assert st["data_aula"] == hoje and "ficam na aula " + hoje in A._formatar_status(st)


@teste
def t_aula_sem_gravacao_fica_null():
    """(b) sem aula gravando: como antes (aula null, a não ser a do seletor)."""
    with _pagina_com_planos(18791) as (P, url, req, PL):
        r = _avulso_teoria(req)
        assert r["ok"] and r["aula"] is None, r
        _tocar_teoria(req)
        s = _sessoes(P, "plano-sessao-avulso")
        assert len(s) == 1 and s[0]["aula"] is None, s
        assert all("aula" not in d for d in _sessoes(P, "teoria") if d["tipo"] == "teoria")
        req("/api/aula", {"aula": "aula 3 - 20261210"})                       # seletor da página: continua valendo
        _avulso_teoria(req)
        _tocar_teoria(req)
        assert sorted(str(d["aula"]) for d in _sessoes(P, "plano-sessao-avulso")) == ["None", "aula 3 - 20261210"]


@teste
def t_aula_plano_com_outra_data_vale_a_do_plano():
    """(c) plano com data diferente da aula gravando → vale a do plano, com aviso no professor abrir."""
    with _pagina_com_planos(18792) as (P, url, req, PL):
        _plano_teoria(PL, "p-antigo")
        d = _json.loads((PL.PLANOS / "p-antigo.json").read_text(encoding="utf-8"))
        d["aula"] = "aula 1 - 20261201"
        (PL.PLANOS / "p-antigo.json").write_text(_json.dumps(d), encoding="utf-8")
        assert req("/api/aula/iniciar", {})["ok"]
        r = req("/api/professor/abrir", {"plano": "p-antigo"})
        assert r["ok"] and r["aula"] == "aula 1 - 20261201", r
        assert len(r["avisos"]) == 1 and "aula 1 - 20261201" in r["avisos"][0] and "vale a do plano" in r["avisos"][0]
        _tocar_teoria(req)
        assert _sessoes(P, "plano-sessao-p-antigo")[-1]["aula"] == "aula 1 - 20261201"
        _plano_teoria(PL, "p-sem-data")                                   # plano sem data: a da aula gravando
        r = req("/api/professor/abrir", {"plano": "p-sem-data"})
        assert r["ok"] and r["avisos"] == [] and r["aula"] == f"aula 1 - {_date.today():%Y%m%d}"


@teste
def t_id_da_aula_numera_so_as_que_contam():
    """id "aula N - AAAAMMDD": N conta só as aulas que valem (vazia/descartada não); antigas sem id pela ordem."""
    import tempfile
    import planos as PL
    with tempfile.TemporaryDirectory() as d:
        raiz = Path(d); grav = raiz / "gravacoes"

        def aula(dia, hhmm, **x):
            (grav / dia).mkdir(parents=True, exist_ok=True)
            corpo = dict({"tipo": "aula", "estado": "encerrada", "inicio": f"{dia}T{hhmm[:2]}:{hhmm[2:]}:00",
                          "resumo": {"notas": 10}}, **x)
            (grav / dia / f"aula-{hhmm}.json").write_text(_json.dumps(corpo), encoding="utf-8")

        assert PL.proximo_id_aula(_date(2026, 12, 13), grav, raiz) == "aula 1 - 20261213"
        aula("2026-12-13", "1543", estado="interrompida", descartada=True)
        aula("2026-12-13", "1544", estado="interrompida", resumo={"notas": 0})
        aula("2026-12-13", "1547")                                       # antiga, sem id: 1ª que conta
        assert [a["id"] for a in PL.aulas_gravadas(grav, raiz)] == ["aula 1 - 20261213"]
        assert PL.proximo_id_aula(_date(2026, 12, 14), grav, raiz) == "aula 2 - 20261214"
        aula("2026-12-14", "0900", id="aula 2 - 20261214")
        aula("2026-12-14", "1800", id="aula 3 - 20261214")             # 2ª aula no mesmo dia: id diferente
        assert PL.aulas(grav, raiz)[:2] == ["aula 3 - 20261214", "aula 2 - 20261214"] or \
            PL.aulas(grav, raiz)[1:3] == ["aula 3 - 20261214", "aula 2 - 20261214"]
        assert PL.aula_ok("aula 12 - 20261231") and not PL.aula_ok("2026-12-13") and not PL.aula_ok("aula 1 - 20261332")
        assert PL.numero_aula("aula 12 - 20261231") == 12


@teste
def t_avulso_habilidade_e_degrau_no_json():
    """(d) "habilidade"/"degrau" dentro do JSON do --exercicio chegam à sessão; flag diferente → recusa."""
    with _pagina_com_planos(18793) as (P, url, req, PL):
        r = _avulso_teoria(req, etapa_extra={"habilidade": "TEO-01", "degrau": "D2"})
        assert r["ok"] and r["habilidade"] == "TEO-01" and r["degrau"] == "D2", r
        _tocar_teoria(req)
        s = _sessoes(P, "plano-sessao-avulso")[-1]
        assert s["habilidade"] == "TEO-01" and s["degrau"] == "D2" and s["etapas"][0]["degrau"] == "D2", s
        r = _avulso_teoria(req, etapa_extra={"habilidade": "TEO-01"}, habilidade="TEO-02")
        assert r["_http"] == 400 and "habilidade diferente" in r["erro"], r
        r = _avulso_teoria(req, etapa_extra={"habilidade": "TEO-01"}, habilidade="TEO-01")      # iguais: ok
        assert r["ok"] and r["habilidade"] == "TEO-01", r
        req("/api/plano/abandonar", {})
        r = req("/api/professor/abrir", {"etapa": {"modo": "teoria", "tipos": "passo", "n": 1,
                                                   "habilidade": "TEO-01"}})                  # só o exercício
        assert r["ok"] and r["habilidade"] == "TEO-01", r


@teste
def t_web_com_pagina_viva_nao_abre_outra():
    """(e) 2º ./piano web --aula com página viva: não abre porta nem piano; liga a gravação na existente."""
    import socket
    import aula as A
    import web as W
    with _pagina_simulada(18794) as (P, url, req):
        E1 = W.E
        assert not req("/api/aula")["ativa"]
        saida = io.StringIO()
        with _ctx.redirect_stdout(saida):
            assert W.servir({}, porta=18795, abrir=False, simular=True, aula=True) == 0
        assert W.E is E1                                                   # o estado da 1ª não foi trocado
        assert req("/api/aula")["ativa"] and "Gravando a aula na página existente" in saida.getvalue()
        assert url in saida.getvalue()
        with socket.socket() as so:
            assert so.connect_ex(("127.0.0.1", 18795)) != 0                # não abriu porta nova
        saida = io.StringIO()
        with _ctx.redirect_stdout(saida):
            assert W.servir({}, porta=18795, abrir=False, simular=True, aula=True) == 0
        assert "já estava gravando" in saida.getvalue()
        assert len(list(P.GRAV.glob("*/aula-*.json"))) == 1                  # uma aula só
        try:
            W.criar_servidor({}, porta=18795, simular=True)
            raise AssertionError("criou a 2ª página")
        except W.PaginaJaAberta as e:
            assert e.url == url
    # estado apontando para processo morto: limpa e segue normal
    with _raiz_temporaria() as P, _ctx.redirect_stdout(io.StringIO()):
        A.estado_servidor().write_text(_json.dumps({"porta": 18797, "pid": 999999}), encoding="utf-8")
        srv, url = W.criar_servidor({}, porta=18796, simular=True)
        try:
            assert _json.loads(A.estado_servidor().read_text(encoding="utf-8"))["pid"] == os.getpid()
        finally:
            W.encerrar_servidor(srv)


@teste
def t_piano_sem_sinal_no_status():
    """Página aberta sem nenhuma nota recebida → status diz "piano: sem sinal desde HH:MM"."""
    import aula as A
    import piano as P_
    with _pagina_simulada(18798) as (P, url, req):
        sp = req("/api/aula")["piano_sinal"]
        assert not sp["ok"] and sp["texto"].startswith("piano: sem sinal desde "), sp
        assert "⚠ piano: sem sinal desde" in A._formatar_status(req("/api/aula"))
        assert "⚠ piano: sem sinal desde" in P_._texto_status(req("/api/professor/status"))
        req("/api/simular/tocar", {"eventos": [{"dt": 0.0, "tipo": "on", "nota": 60}]})
        assert _esperar(lambda: req("/api/aula")["piano_sinal"]["ok"], 5)
        assert "última nota" in req("/api/aula")["piano_sinal"]["texto"]


@teste
def t_aula_vazia_fora_de_aulas_e_memoria():
    """(f) aula interrompida com 0 notas: arquivo fica ("vazia": true), mas não conta como aula."""
    import aula as A
    import memoria as M
    import web as W
    with _pagina_simulada(18799) as (P, url, req):
        assert req("/api/aula/iniciar", {})["ok"]
        W.E.hub.encerrar_aula("interrompida", "teste")
        vazia = next(P.GRAV.glob("*/aula-*.json"))
        assert _json.loads(vazia.read_text(encoding="utf-8"))["vazia"] is True
        assert A.ultima_aula() is None and req("/api/aula")["ultima"] is None
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        assert con.execute("SELECT COUNT(*) FROM aula").fetchone()[0] == 0
        # gravação antiga (sem o campo) que já estava no banco: sai na próxima sincronização
        d = _json.loads(vazia.read_text(encoding="utf-8"))
        d.pop("vazia")
        vazia.write_text(_json.dumps(d), encoding="utf-8")
        con.execute("INSERT INTO aula (arquivo, hash, estado, notas) VALUES (?, ?, 'interrompida', 0)",
                    (vazia.relative_to(P.RAIZ).as_posix(), M._hash(vazia.read_bytes())))
        M.sincronizar(con, P.RAIZ)
        assert con.execute("SELECT COUNT(*) FROM aula").fetchone()[0] == 0
        # aula com notas conta normalmente (mesmo interrompida)
        assert req("/api/aula/iniciar", {})["ok"]
        req("/api/simular/tocar", {"eventos": [{"dt": 0.0, "tipo": "on", "nota": 60}]})
        assert _esperar(lambda: req("/api/aula")["aula"]["notas"] == 1, 5)
        W.E.hub.encerrar_aula("interrompida", "teste")
        M.sincronizar(con, P.RAIZ)
        assert con.execute("SELECT COUNT(*) FROM aula").fetchone()[0] == 1
        assert A.ultima_aula() is not None and A.ultima_aula() != vazia
        con.close()


@teste
def t_explicacao_do_exercicio():
    """Explicação + instruções (ensaiar antes de valer) em cada modo; o professor pode trocar e marcar prova."""
    with _pagina_com_planos(18800) as (P, url, req, PL):
        for par in ({"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 1, "bpm": 60},
                    {"modo": "notas", "de": "C4", "ate": "G4", "n": 4}, {"modo": "ritmo", "nivel": 1, "bpm": 60},
                    {"modo": "tecnica", "comando": "escala --tom C --maos MD --figura q --bpm 60"},
                    {"modo": "teoria", "tipos": "passo", "n": 1}):
            e = req("/api/novo", par)["ex"]["explicacao"]
            assert e["o_que"] and len(e["passos"]) >= 3, (par, e)
            if par["modo"] in ("leitura", "tecnica"):
                assert any("antes de apertar Espaço não conta" in p for p in e["passos"]), e
        req("/api/sessao/fim", {})
        r = req("/api/professor/abrir", {"etapa": {
            "titulo": "Prova", "primeira_vista": True, "rodadas": 1,
            "exercicio": {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 1, "bpm": 60}}})
        assert r["ok"], r
        e = req("/api/info")["ex"]["explicacao"]
        assert e["conduta"] == "primeira_vista" and any("Não toque nada" in p for p in e["passos"])   # guia de conduta
        assert any("Sem Ouvir" in p for p in e["passos"]) and not any("🔊" in p for p in e["passos"])
        req("/api/plano/abandonar", {})
        r = req("/api/professor/abrir", {"etapa": {
            "titulo": "Meu texto", "explicacao": "Só a mão direita.", "instrucoes": ["Um", "Dois"], "rodadas": 1,
            "exercicio": {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 1, "bpm": 60}}})
        e = req("/api/info")["ex"]["explicacao"]
        assert (e["o_que"], e["passos"], e["conduta"]) == ("Só a mão direita.", ["Um", "Dois"], "ensino"), e


# ---------------------------------------------------------------- conduta do exercício (conduta-exercicios.md)
LEIT_RAPIDA = {"modo": "leitura", "de": "C4", "ate": "G4", "nivel": 1, "bpm": 200, "compassos": 1}


def _abrir_conduta(req, conduta=None, **extra):
    et = {"titulo": "Teste conduta", "rodadas": 1, "min_aprovadas": 1, "exercicio": dict(LEIT_RAPIDA)}
    if conduta:
        et["conduta"] = conduta
    et.update(extra.pop("etapa", {}))
    return req("/api/professor/abrir", dict({"etapa": et}, **extra))


def _notas_antes(req, n):
    import web as W
    s0 = W.E.hub.seq
    req("/api/simular/tocar", {"eventos": [{"dt": 0.05 * i, "tipo": "on", "nota": 60 + i} for i in range(n)]})
    assert _esperar(lambda: W.E.hub.seq >= s0 + n, 5)


@teste
def t_conduta_validacao():
    """(a) a_frio com 2 rodadas → erro; primeira_vista fora de leitura/notas/ritmo, com semente ou trecho fixo
    repetido → erro; D5 sem a_frio → aviso; (e) "primeira_vista": true antigo vira conduta primeira_vista."""
    import planos as PL
    import web as W
    construir = lambda q: W.novo_exercicio(q, __import__("random").Random(0))      # noqa: E731

    def erros(etapa, **topo):
        return PL.validar(PL.normalizar(dict({"titulo": "t", "etapas": [etapa]}, **topo), "t"), construir)
    e = erros({"conduta": "a_frio", "rodadas": 2, "exercicio": dict(LEIT_RAPIDA)})
    assert any("a_frio é UMA tentativa" in x for x in e), e
    assert erros({"conduta": "a_frio", "exercicio": dict(LEIT_RAPIDA)}) == []                 # padrão: 1 rodada
    assert any("a_frio" in x for x in erros({"conduta": "a_frio", "ate_aprovar": True, "exercicio": dict(LEIT_RAPIDA)}))
    assert any("a_frio" in x for x in erros({"conduta": "a_frio", "rodadas": 1, "andamento": {"alvo": 60},
                                             "exercicio": dict(LEIT_RAPIDA)}))
    e = erros({"conduta": "primeira_vista", "exercicio": {"modo": "tecnica", "comando": "escala --tom C --maos MD"}})
    assert any("primeira_vista só em" in x for x in e), e
    assert any("semente" in x for x in erros({"conduta": "primeira_vista", "exercicio": dict(LEIT_RAPIDA, semente=3)}))
    e = erros({"conduta": "primeira_vista", "rodadas": 3, "exercicio": dict(LEIT_RAPIDA, partitura="C4/q D4/q E4/q F4/q")})
    assert any("trecho fixo" in x for x in e), e
    assert erros({"conduta": "primeira_vista", "rodadas": 3, "exercicio": dict(LEIT_RAPIDA)}) == []
    assert any("conduta 'xis' inválida" in x for x in erros({"conduta": "xis", "exercicio": dict(LEIT_RAPIDA)}))
    d = PL.normalizar({"titulo": "t", "degrau": "D5", "etapas": [{"exercicio": dict(LEIT_RAPIDA)}]}, "t")
    assert len(PL.avisos(d)) == 1 and "D5 sem conduta a_frio" in PL.avisos(d)[0]
    d = PL.normalizar({"titulo": "t", "etapas": [{"degrau": "D5", "conduta": "a_frio", "exercicio": dict(LEIT_RAPIDA)}]}, "t")
    assert PL.avisos(d) == []
    # (e) sinônimo antigo
    d = PL.normalizar({"titulo": "t", "etapas": [{"primeira_vista": True, "exercicio": dict(LEIT_RAPIDA)},
                                                 {"exercicio": dict(LEIT_RAPIDA, primeira_vista=True)},
                                                 {"exercicio": dict(LEIT_RAPIDA)}]}, "t")
    assert [e["conduta"] for e in d["etapas"]] == ["primeira_vista", "primeira_vista", "ensino"]


@teste
def t_conduta_ouvir_bloqueado_e_selo():
    """(b) Ouvir recusado em primeira_vista e a_frio (liberado em ensino); selo e passos do guia; (e) na página."""
    import web as W
    with _pagina_com_planos(18801) as (P, url, req, PL):
        for c, selo in (("primeira_vista", "👁 Primeira vista"), ("a_frio", "🧊 A frio")):
            assert _abrir_conduta(req, c, substituir=True)["ok"]
            e = req("/api/info")["ex"]["explicacao"]
            assert e["conduta"] == c and e["selo"].startswith(selo) and e["ouvir_bloqueado"], e
            assert any("Não toque nada" in p for p in e["passos"]), e
            r = req("/api/ouvir", {})
            assert r["_http"] == 409 and "sem Ouvir" in r["erro"], r
        assert _abrir_conduta(req, None, substituir=True)["ok"]
        e = req("/api/info")["ex"]["explicacao"]
        assert e["conduta"] == "ensino" and not e["ouvir_bloqueado"] and e["selo"] is None
        assert req("/api/ouvir", {}).get("ok")
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] != "ouvindo", 10)
        assert _abrir_conduta(req, None, substituir=True, etapa={"primeira_vista": True})["ok"]     # (e) antigo
        assert req("/api/info")["ex"]["explicacao"]["conduta"] == "primeira_vista"
        assert req("/api/ouvir", {})["_http"] == 409
        assert W.E.ex["conduta"] == "primeira_vista"


@teste
def t_conduta_tocou_antes_registrado_veredito_igual():
    """(c) notas antes do Espaço → tocou_antes gravado; veredito do avaliador inalterado; a frio sem "de novo"."""
    with _pagina_com_planos(18802) as (P, url, req, PL):
        assert _abrir_conduta(req, "a_frio", etapa={"degrau": "D5"}, habilidade="LEI-01")["ok"]
        _notas_antes(req, 3)
        res = _rodada(req, {"jitter_ms": 4})
        c = res["conduta"]
        assert c["tipo"] == "a_frio" and not c["respeitada"], c
        v = c["violacoes"][0]
        assert v["tipo"] == "tocou_antes" and v["notas"] == 3 and v["primeiras"][:2] == ["Dó4", "Dó#4"], v
        assert "a frio ✗: tocou 3 nota(s) antes" in res["conduta_texto"]
        assert res["aprovado"] is True                          # o veredito é o do avaliador, não muda
        s = _sessoes(P, "plano-sessao-avulso")[-1]
        assert s["conduta"]["tipo"] == "a_frio" and s["conduta"]["respeitada"] is False
        assert s["etapas"][0]["conduta"]["violacoes"][0]["tipo"] == "tocou_antes"
        assert s["veredito"]["aprovado"] is True
        r = req("/api/tocar", {})                               # a frio: não há "de novo"
        assert r["_http"] == 409 and "uma tentativa só" in r["erro"], r
        import piano as P_
        txt = P_._texto_registro(s)
        assert "APROVADA (a frio ✗: tocou 3 nota(s) antes)" in txt, txt
        # mesma coisa sem tocar antes: respeitada
        assert _abrir_conduta(req, "primeira_vista")["ok"]
        res = _rodada(req, {"jitter_ms": 4})
        assert res["conduta"] == {"tipo": "primeira_vista", "respeitada": True, "violacoes": []}, res["conduta"]
        assert res["conduta_texto"] == "primeira vista ✓"
        # ensino: tocar antes é livre
        assert _abrir_conduta(req, None)["ok"]
        _notas_antes(req, 2)
        res = _rodada(req, {"jitter_ms": 4})
        assert res["conduta"]["respeitada"] and res.get("conduta_texto") is None


@teste
def t_conduta_a_frio_aquecido_antes():
    """(d) a frio com notas tocadas antes na aula → aquecido_antes (não bloqueia); sem aula → não conferido."""
    with _pagina_com_planos(18803) as (P, url, req, PL):
        assert _abrir_conduta(req, "a_frio")["ok"]
        res = _rodada(req, {"jitter_ms": 4})
        assert res["conduta"]["respeitada"] and res["conduta"]["nao_verificado"], res["conduta"]
        assert req("/api/aula/iniciar", {})["ok"]
        _notas_antes(req, 5)
        _time.sleep(0.2)
        assert _abrir_conduta(req, "a_frio")["ok"]
        res = _rodada(req, {"jitter_ms": 4})
        vs = res["conduta"]["violacoes"]
        assert [v["tipo"] for v in vs] == ["aquecido_antes"] and vs[0]["notas"] >= 5, vs
        assert "aqueceu antes" in res["conduta_texto"]


@teste
def t_conduta_memoria_nao_conta_d5_violado():
    """(f) memória: a frio com a conduta violada não conta como D5 ("dados insuficientes para retenção")."""
    import consultas as C
    import memoria as M
    with _pagina_com_planos(18804) as (P, url, req, PL):
        assert _abrir_conduta(req, "a_frio", etapa={"degrau": "D5"}, habilidade="LEI-01")["ok"]
        _notas_antes(req, 4)
        _rodada(req, {"jitter_ms": 4})
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        s = con.execute("SELECT conduta, conduta_ok, conduta_motivo FROM sessao").fetchone()
        assert (s["conduta"], s["conduta_ok"]) == ("a_frio", 0) and "tocou 4 nota(s) antes" in s["conduta_motivo"]
        h = C.historico(con, habilidade="LEI-01")
        rt = h["retencao"]
        assert rt["status"] == "dados insuficientes para retenção" and rt["validas"] == 0 and len(rt["fora"]) == 1, rt
        txt = C.texto_historico(h)
        assert "dados insuficientes para retenção" in txt and "não conta como D5" in txt, txt
        # outro a frio, agora respeitado → conta
        assert _abrir_conduta(req, "a_frio", etapa={"degrau": "D5"}, habilidade="LEI-01")["ok"]
        _rodada(req, {"jitter_ms": 4})
        M.sincronizar(con, P.RAIZ)
        rt = C.historico(con, habilidade="LEI-01")["retencao"]
        assert rt["status"] == "ok" and rt["validas"] == 1 and len(rt["fora"]) == 1, rt
        con.close()


def _tocar_ex(ex, spb, ajustes=None, t0=1.0, dur=0.95):
    """Toca o exercício 'perfeito' no ♩ do spb; ajustes[i] = {'dt': s, 'dur': fração, 'p': altura, 'skip': True}."""
    ev = []
    for i, n in enumerate(ex["notas"]):
        a = (ajustes or {}).get(i, {})
        if a.get("skip") or n["p"] is None:
            continue
        t = t0 + n["b"] * spb + a.get("dt", 0.0)
        p = a.get("p", n["p"])
        ev += [{"t": t, "tipo": "on", "nota": p, "vel": 70, "canal": 0},
               {"t": t + n["d"] * spb * a.get("dur", dur), "tipo": "off", "nota": p, "vel": 0, "canal": 0}]
    return sorted(ev, key=lambda e: e["t"])


@teste
def t_avaliador_tempo_manda_no_lugar():
    """Revisão de 13/12: com clique, o lugar no tempo manda; nota certa fora do lugar = erro."""
    from exercicios import construir_leitura
    # gravação real (12/13 16:22): leu uma linha acima (Mi Fá Lá … Mi) com o ritmo certo
    ex = construir_leitura("r/h D4/q E4/q | G4/h r/q E4/q", "4/4", 60)
    ev = [{"t": 1.9844, "tipo": "on", "nota": 64, "vel": 49, "canal": 0}, {"t": 2.9085, "tipo": "on", "nota": 65, "vel": 59, "canal": 0},
          {"t": 2.9255, "tipo": "off", "nota": 64, "vel": 0, "canal": 0}, {"t": 3.9791, "tipo": "off", "nota": 65, "vel": 0, "canal": 0},
          {"t": 4.0031, "tipo": "on", "nota": 69, "vel": 71, "canal": 0}, {"t": 5.8339, "tipo": "off", "nota": 69, "vel": 0, "canal": 0},
          {"t": 7.0861, "tipo": "on", "nota": 64, "vel": 61, "canal": 0}, {"t": 7.8683, "tipo": "off", "nota": 64, "vel": 0, "canal": 0}]
    av = avaliar(ex, ev, {"t0": 0.0, "spb": 1.0, "latencia_s": 0.0, "clique": "som"})
    n = av["notas"]
    assert (n["corretas"], n["erradas"], n["faltando"], n["extras"]) == (1, 3, 0, 0), n
    assert [d["tocada"] for d in av["detalhe"][:3]] == ["Mi4", "Fá4", "Lá4"]
    assert av["ritmo"]["pct_bom"] >= 50                  # o ritmo das erradas no lugar conta como ritmo

    L = construir_leitura("C4/q D4/q E4/h | F4/q E4/q D4/q C4/q | E4/h G4/h | C4/w", "4/4", 60)
    gr = {"t0": 1.0, "spb": 1.0, "latencia_s": 0.0, "clique": "som"}
    assert avaliar(L, _tocar_ex(L, 1.0), gr)["aprovado"]
    av = avaliar(L, _tocar_ex(L, 1.0, {3: {"dt": 0.9}}), gr)          # Fá entra 0,9 tempo depois
    f = av["detalhe"][3]
    assert f["status"] == "faltou" and f["fora_do_lugar"]["desloc_b"] == 0.9 and av["notas"]["fora_do_lugar"] == 1
    assert not av["aprovado"] and av["notas"]["extras"] == 0
    assert any("FORA DO LUGAR" in o and "Fá4 entrou 0,9 tempo depois" in o for o in av["observacoes"]), av["observacoes"]
    assert "fora do lugar 1" in relatorio_texto(av)
    av = avaliar(L, _tocar_ex(L, 1.0, {9: {"dt": 1.5}}), gr)          # semibreve final 1,5 tempo atrasada
    assert not av["aprovado"] and av["notas"]["fora_do_lugar"] == 1
    # sem clique (pulso próprio) a mesma nota não vira "fora do lugar"
    assert avaliar(L, _tocar_ex(L, 1.0, {3: {"dt": 0.9}}), None)["notas"].get("fora_do_lugar") == 0
    # a página recebe o deslocamento
    import web as W
    m, _ = W.marcas_de(avaliar(L, _tocar_ex(L, 1.0, {3: {"dt": 0.9}}), gr), L)
    assert m[3]["fora_do_lugar"] == 0.9


@teste
def t_avaliador_clique_e_a_regua_em_peca_e_escala():
    pc = carregar_peca("ode-alegria-md")
    spb = 60 / pc["bpm"]
    gr = {"t0": 1.0, "spb": spb, "latencia_s": 0.0, "clique": "som"}
    atras = _tocar_ex(pc, spb, {i: {"dt": 0.15} for i in range(len(pc["notas"]))})
    av = avaliar(pc, atras, gr)                                   # 150 ms atrás do clique, regular
    assert not av["aprovado"] and av["tempo"]["referencia"] == "metronomo" and av["tempo"]["desvio_medio_ms"] == 150
    av = avaliar(pc, atras, dict(gr, so_contagem=True))           # clique só na contagem: a grade continua a régua
    assert not av["aprovado"] and av["tempo"]["referencia"] == "metronomo"
    av = avaliar(pc, atras, None)                                 # sem grade (metrônomo do celular): não há régua
    assert av["aprovado"] and av["tempo"]["referencia"] == "pulso_proprio" and "SEM clique" in relatorio_texto(av)
    ex = construir_escala("C", maos="MD", figura="q", bpm=60)
    av = avaliar(ex, _tocar_ex(ex, 1.0, {i: {"dt": 0.09} for i in range(30)}), {"t0": 1.0, "spb": 1.0, "latencia_s": 0.0})
    assert not av["aprovado"] and "desvio_medio_max_ms" in [k for k, c in av["criterios"].items() if not c["ok"]]


@teste
def t_avaliador_nota_atrasada_nao_contamina():
    pc = carregar_peca("ode-alegria-md")
    spb = 60 / pc["bpm"]
    av = avaliar(pc, _tocar_ex(pc, spb, {5: {"dt": 0.9 * spb}}), None)      # sem clique: uma nota atrasada só
    devs = {d["i"]: d.get("desvio_ms") for d in av["detalhe"]}
    assert devs[5] > 500 and all(abs(v) < 5 for i, v in devs.items() if i != 5 and v is not None), devs
    assert av["tempo"]["hesitacoes"] == 0


@teste
def t_avaliador_janelas_pelo_andamento():
    from avaliador import classificar_ms, janelas_ms
    from exercicios import construir_leitura
    assert classificar_ms(70, 250) == "fora" and classificar_ms(30, 250) == "bom"      # colcheia a ♩=120
    assert classificar_ms(70, 1000) == "bom" and classificar_ms(70) == "bom"           # semínima a ♩=60 (= antes)
    assert janelas_ms(100)["perfeito"] == 25                                            # piso
    R1 = construir_leitura("C4/e D4/e E4/e F4/e G4/e F4/e E4/e D4/e | C4/h r/h", "4/4", 120)
    av = avaliar(R1, _tocar_ex(R1, 0.5, {i: {"dt": (-0.07, 0.07)[i % 2]} for i in range(9)}),
                 {"t0": 1.0, "spb": 0.5, "latencia_s": 0.0})
    assert not av["aprovado"] and av["ritmo"]["pct_bom"] < 50


@teste
def t_avaliador_contagem_e_depois_do_fim():
    ex = construir_ritmo("x/q x/q x/q x/q | x/w |", "4/4", 60)
    gr = {"t0": 1.0, "spb": 1.0, "latencia_s": 0.0, "clique": "som"}
    ev = _tocar_ex(dict(ex, notas=[dict(n, p=60) for n in ex["notas"]]), 1.0)
    assert avaliar(ex, ev, gr)["aprovado"]
    na_contagem = ev + [{"t": -1.0, "tipo": "on", "nota": 60, "vel": 60, "canal": 0},
                        {"t": -0.6, "tipo": "off", "nota": 60, "vel": 0, "canal": 0}]
    av = avaliar(ex, sorted(na_contagem, key=lambda e: e["t"]), gr)
    assert av["fora_da_musica"]["contagem"] == 1 and av["notas"]["extras"] == 0 and av["aprovado"]
    assert any("durante a contagem" in o for o in av["observacoes"])
    depois = list(ev)
    for k in range(6):
        depois += [{"t": 1.0 + 9 + k, "tipo": "on", "nota": 60, "vel": 60, "canal": 0},
                   {"t": 1.0 + 9.5 + k, "tipo": "off", "nota": 60, "vel": 0, "canal": 0}]
    av = avaliar(ex, sorted(depois, key=lambda e: e["t"]), gr)
    assert av["fora_da_musica"]["depois_do_fim"] == 6 and av["notas"]["nao_parou"] == 1 and av["notas"]["extras"] == 0
    assert not av["aprovado"] and av["criterios"]["extras_max"]["valor"] == 1          # 1 erro, não 6
    assert any("depois do fim" in o for o in av["observacoes"])


@teste
def t_avaliador_duracao_notas_longas():
    from avaliador import julgar_duracao
    # mínima a ♩=60: até 0,35 s de silêncio (antes eram 0,5 s); semibreve: ½ tempo continua o teto
    assert julgar_duracao(2, 1.6, spb=1.0) == "curta" and julgar_duracao(2, 1.7, spb=1.0) == "ok"
    assert julgar_duracao(2, 1.6) == "ok"                                   # sem spb: regra antiga (compatível)
    assert julgar_duracao(4, 3.55, spb=1.0) == "ok" and julgar_duracao(4, 3.45, spb=1.0) == "curta"
    assert julgar_duracao(2, 1.75, spb=1.5) == "ok" and julgar_duracao(2, 1.65, spb=1.5) == "curta"   # ♩=40: 0,3 t = 0,45 s
    assert julgar_duracao(1, 0.62, spb=1.0) == "ok"                         # semínima: igual a antes

@teste
def t_tecla_do_piano_vale_espaco_e_enter():
    """Tecla de comando (padrão Lá0): página → Espaço (/api/tecla); terminal pela página → Enter. Não é nota:
    fora da rodada, da gravação da aula e do "tocou antes"."""
    import aula as A
    import midi_io as MI
    import web as W
    with _pagina_com_planos(18805) as (P, url, req, PL):
        assert req("/api/info")["tecla_comando"] == "Lá0" and MI.COMANDO_E_ENTER is False
        assert req("/api/aula/iniciar", {})["ok"]
        assert _abrir_conduta(req, "a_frio")["ok"]
        s0 = req("/api/tecla?desde=0&espera=0")["seq"]
        caixa = {}
        th = _th.Thread(target=lambda: caixa.update(req(f"/api/tecla?desde={s0}&espera=10")), daemon=True)
        th.start()
        req("/api/simular/tocar", {"eventos": [{"dt": 0.0, "tipo": "on", "nota": 21}, {"dt": 0.1, "tipo": "off", "nota": 21}]})
        th.join(10)
        assert caixa.get("seq") == s0 + 1, caixa                          # a página recebe o "Espaço"
        res = _rodada(req, {"jitter_ms": 4})
        assert res["conduta"]["respeitada"], res["conduta"]                # tecla de comando não é "tocou antes"
        aula = W.E.hub.aula
        assert not any(e.get("nota") == 21 for e in aula.eventos)          # nem entra na gravação da aula
        # terminal pela página: a mesma tecla é Enter (e não é nota do exercício); a página não age
        MI.COMANDO_E_ENTER = True
        try:
            MI.limpar_stdin()
            rem = A.EntradaRemota(url, "escala --tom C")
            try:
                s1 = req("/api/tecla?desde=0&espera=0")["seq"]
                req("/api/simular/tocar", {"eventos": [{"dt": 0.0, "tipo": "on", "nota": 21},
                                                       {"dt": 0.2, "tipo": "on", "nota": 60}]})
                assert _esperar(lambda: rem.n_ataques() == 1, 5)
                assert [e["nota"] for e in rem.copiar_eventos() if e["tipo"] == "on"] == [60]
                assert MI.enter_pressionado()
                assert req("/api/tecla?desde=0&espera=0")["seq"] == s1        # terminal ativo: não é Espaço
            finally:
                rem.fechar()
        finally:
            MI.COMANDO_E_ENTER = False
            MI.limpar_stdin()
    # desligada no config: Lá0 volta a ser nota
    with _raiz_temporaria(), _ctx.redirect_stdout(io.StringIO()):
        srv, url = W.criar_servidor({"tecla_comando": None}, porta=18806, simular=True)
        try:
            assert MI.TECLA_COMANDO is None and not MI.eh_comando({"tipo": "on", "nota": 21, "canal": 0})
        finally:
            W.encerrar_servidor(srv)
            MI.configurar_tecla_comando({})


@teste
def t_conversa_professor_aluno():
    """Conversa pela página: professor diz (pergunta, lembrete, detalhe), aluno responde pela tecla do piano
    (Si♭0/Si0/Dó1: não é nota, não vai à aula nem ao exercício), pelo botão ou digitando; o `aguardar` acorda com
    a resposta; log local em gravacoes/<dia>/conversa-HHMM.jsonl e marca "mensagem" na aula."""
    import conversa as C
    import midi_io as MI
    import web as W
    with _pagina_com_planos(18807) as (P, url, req, PL):
        assert MI.TECLAS_RESPOSTA == {22: "nao_entendi", 23: "de_novo", 24: "pausa"}
        assert req("/api/aula/iniciar", {})["ok"]
        r = req("/api/professor/dizer", {"texto": "Hoje: **ritmo**.\n- conte\n- segure", "tipo": "fala",
                                         "detalhe": "desvio 62 ms", "pergunta": True})
        assert r["ok"] and r["mensagem"]["pergunta"] and r["log"]
        assert req("/api/professor/dizer", {"texto": "x", "tipo": "bobagem"}).get("_http") == 400
        assert req("/api/professor/dizer", {"texto": "  "}).get("_http") == 400
        c = req("/api/conversa?desde=0&espera=0")
        assert c["pendente"] == r["mensagem"]["id"] and len(c["mensagens"]) == 1 and c["teclas_ativas"]
        assert sorted(c["teclas"].values()) == ["de_novo", "nao_entendi", "pausa"], c["teclas"]
        # o aguardar (de fim de sessão) acorda com a resposta do aluno pela tecla Si♭0
        caixa = {}
        th = _th.Thread(target=lambda: caixa.update(req("/api/professor/aguardar?timeout=10")), daemon=True)
        th.start()
        _time.sleep(0.2)
        s0 = W.E.hub.seq
        req("/api/simular/tocar", {"eventos": [{"dt": 0.0, "tipo": "on", "nota": 22}, {"dt": 0.1, "tipo": "off", "nota": 22}]})
        th.join(10)
        assert caixa.get("evento") == "mensagem_aluno", caixa
        m = caixa["mensagem"]
        assert m["resposta"] == "nao_entendi" and m["via"] == "tecla" and m["responde_a"] == r["mensagem"]["id"]
        assert "Não entendi" in C.texto_mensagem(m) and "tecla" in C.texto_mensagem(m)
        assert req("/api/conversa?desde=0&espera=0")["pendente"] is None
        assert W.E.hub.seq == s0                                           # não foi ao buffer (terminal)
        assert not any(e.get("nota") == 22 for e in W.E.hub.aula.eventos)   # nem à gravação da aula
        # botão e texto; 'ate=resposta' espera só mensagem do aluno
        assert req("/api/conversa/responder", {"resposta": "pronto"})["ok"]
        assert req("/api/conversa/responder", {"resposta": "xyz"}).get("_http") == 400
        assert req("/api/conversa/responder", {"texto": "a mínima eu solto antes?", "via": "texto"})["ok"]
        ev = req("/api/professor/aguardar?ate=resposta&timeout=2")
        assert ev["evento"] == "mensagem_aluno" and ev["mensagem"]["resposta"] == "pronto", ev
        ev = req("/api/professor/aguardar?ate=resposta&timeout=2")
        assert ev["mensagem"]["texto"] == "a mínima eu solto antes?", ev
        assert req("/api/professor/aguardar?ate=resposta&timeout=0.3")["evento"] == "timeout"
        # sem-respostas: mensagem do aluno não acorda a espera de rodada
        req("/api/conversa/responder", {"resposta": "pausa"})
        assert req("/api/professor/aguardar?ate=fim_rodada&timeout=0.3&respostas=0")["evento"] == "timeout"
        # lembrete fica fixo até o professor abrir outro exercício; lembretes/teoria da etapa vão ao cartão
        req("/api/professor/dizer", {"texto": "Conte 1 e 2 e", "tipo": "lembrete"})
        assert [x["texto"] for x in req("/api/conversa?desde=0&espera=0")["lembretes"]] == ["Conte 1 e 2 e"]
        assert _abrir_conduta(req, etapa={"lembretes": ["Errou? Não pare"], "teoria": "Mínima = 2 tempos."})["ok"]
        assert req("/api/conversa?desde=0&espera=0")["lembretes"] == []
        e = req("/api/info")["ex"]["explicacao"]
        assert e["lembretes"] == ["Errou? Não pare"] and e["teoria"] == "Mínima = 2 tempos.", e
        # partitura que usa uma tecla de resposta: ela volta a ser nota
        antes = W.E.ex
        W.E.ex = {"notas": [{"p": 23, "b": 0, "d": 1}]}
        try:
            assert MI.resposta_de({"tipo": "on", "nota": 23, "canal": 0}) is None
            assert req("/api/conversa?desde=0&espera=0")["teclas_ativas"] is False
        finally:
            W.E.ex = antes
        assert MI.resposta_de({"tipo": "on", "nota": 23, "canal": 0}) == "de_novo"
        # log local (uma linha por mensagem) e marcas na aula
        st_ = req("/api/professor/status")
        log = P.RAIZ / st_["conversa"]["log"]
        linhas = C.ler_log(log)
        assert log.name.startswith("conversa-") and log.suffix == ".jsonl" and len(linhas) == 6, linhas
        assert [x["de"] for x in linhas[:2]] == ["professor", "aluno"]
        assert sum(1 for mk in W.E.hub.aula.marcas if mk["tipo"] == "mensagem") == 6
        rec = req("/api/aula/recente?s=600")
        import aula as A
        assert "💬 aluno (resposta): ❓ Não entendi" in A.texto_trecho(rec)
    # desligadas no config: Si♭0 volta a ser nota
    with _raiz_temporaria() as P, _ctx.redirect_stdout(io.StringIO()):
        srv, url = W.criar_servidor({"teclas_resposta": None}, porta=18808, simular=True)
        try:
            assert MI.TECLAS_RESPOSTA == {} and MI.resposta_de({"tipo": "on", "nota": 22, "canal": 0}) is None
        finally:
            W.encerrar_servidor(srv)
            MI.configurar_teclas_resposta({})


# ---------------------------------------------------------------- falhas vistas na aula 2 (2026-12-17)
@_ctx.contextmanager
def _piano_de_verdade(portas):
    """Dentro do `with`, a página simulada se comporta como com o piano real: sem notas automáticas e com a lista
    de portas do rtmidi (falso) dada por `portas` = {"in": [...], "out": [...]}, que o teste pode mudar."""
    import midi_io as MI
    import web as W

    class _Porta:
        def __init__(self, lado):
            self.lado = lado

        def get_ports(self):
            return list(portas[self.lado])

    class _RtMidi:
        MidiIn = staticmethod(lambda: _Porta("in"))
        MidiOut = staticmethod(lambda: _Porta("out"))
    antes = MI._rtmidi
    MI._rtmidi = lambda: _RtMidi
    W.E.simular, W.E.ent.nome = False, "Digital Piano 0"
    try:
        yield
    finally:
        MI._rtmidi = antes
        W.E.simular = True


def _tocar_agora(*notas):
    import web as W
    s0 = W.E.hub.seq
    for n in notas:
        W.E.ent.injetar({"tipo": "on", "nota": n, "vel": 60, "canal": 0})
    assert W.E.hub.seq >= s0 + len(notas)


@teste
def t_piano_porta_aberta_nao_e_porta_sumida():
    """Aula 2: com o piano funcionando, o status dizia "a porta sumiu". Três casos: porta aberta sem nota, piano
    tocando, cabo desligado. Nomes de porta = os medidos no Windows (entrada "… 0", saída "… 1")."""
    import aula as A
    portas = {"in": ["Digital Piano 0"], "out": ["Microsoft GS Wavetable Synth 0", "Digital Piano 1"]}
    with _pagina_simulada(18809) as (P, url, req), _piano_de_verdade(portas):
        sp = req("/api/aula")["piano_sinal"]
        assert not sp["ok"] and "porta aberta, nenhuma nota recebida" in sp["texto"] and "sumiu" not in sp["texto"], sp
        _tocar_agora(60)
        sp = req("/api/aula")["piano_sinal"]
        assert sp["ok"] and sp["texto"].startswith("piano: ok · última nota "), sp
        assert "⚠ piano" not in A._formatar_status(req("/api/aula"))
        portas["in"] = []                                  # cabo/piano desligado (a saída não conta como entrada)
        portas["out"] = ["Microsoft GS Wavetable Synth 0", "Digital Piano 0"]
        sp = req("/api/aula")["piano_sinal"]
        assert not sp["ok"] and "a porta 'Digital Piano 0' sumiu" in sp["texto"], sp


def _plano_notas(PL, ident, n=1, **etapa):
    (PL.PLANOS / f"{ident}.json").write_text(_json.dumps({"titulo": ident, "etapas": [dict(
        {"titulo": "Notas", "rodadas": 1, "min_aprovadas": 1,
         "exercicio": {"modo": "notas", "de": "C4", "ate": "G4", "n": n}}, **etapa)]}), encoding="utf-8")


def _terminar_plano_de_notas(req):
    import web as W
    assert req("/api/professor/abrir", {"plano": "p1"})["ok"]
    assert req("/api/tocar", {"via": "tecla"})["ok"]               # com plano aberto, Lá0/Espaço começa normalmente
    assert _esperar(lambda: req("/api/status")["fase"] == "tocando", 5)
    _tocar_agora(next(n["p"] for n in W.E.ex["notas"] if n.get("p") is not None))
    assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 5)
    assert W.E.plano is None and W.E.plano_fim["id"] == "p1"


@teste
def t_habilidade_da_etapa_e_a_regua_da_rodada():
    """Aula 2: etapa LEI-03 (catálogo: 95%) aprovada com 90% — a página ignorava a habilidade da etapa e, em
    notas/leitura/ritmo, nem a do plano aplicava os critérios do catálogo. A sessão também perdia a habilidade."""
    import memoria as M
    import web as W
    with _pagina_com_planos(18813) as (P, url, req, PL):
        _plano_notas(PL, "p1", n=10, habilidade="LEI-03", degrau="D1")
        assert req("/api/professor/abrir", {"plano": "p1"})["ok"]
        assert W.E.ex["habilidade"] == "LEI-03" and W.E.ex["criterios"]["acerto_min_pct"] == 95, W.E.ex["criterios"]
        r = _rodada(req, {"notas": [[[30], "certa"]] + [["certa"]] * 9, "pausa_s": 0.05})
        assert r["acerto_pct"] == 90 and r["aprovado"] is False, r          # 90% passava na régua do modo
        s = _sessoes(P, "plano-sessao-p1")[-1]
        assert s["etapas"][0]["habilidade"] == "LEI-03" and s["etapas"][0]["degrau"] == "D1", s["etapas"][0]
        rod = P.RAIZ / s["etapas"][0]["rodadas"][0]["arquivo"]
        d = _json.loads(rod.read_text(encoding="utf-8"))
        assert d["habilidade"] == "LEI-03" and d["exercicio"]["criterios"]["acerto_min_pct"] == 95
        con = M.conectar(P.RAIZ / "memoria.db")
        M.sincronizar(con, P.RAIZ)
        q = lambda: [tuple(r) for r in con.execute("SELECT habilidade, degrau FROM execucao WHERE plano='p1'")]  # noqa: E731
        assert q() == [("LEI-03", "D1")], q()
        d.pop("habilidade")                     # rodada sem o campo: a memória usa a habilidade da etapa
        d["exercicio"].pop("habilidade")
        rod.write_text(_json.dumps(d), encoding="utf-8")
        M.sincronizar(con, P.RAIZ)
        assert q() == [("LEI-03", "D1")], q()
        con.close()
        # "criterios" da etapa ainda vencem; sem habilidade na etapa, vale a do plano; ritmo/leitura também
        _plano_notas(PL, "p2", habilidade="LEI-03", criterios={"acerto_min_pct": 80})
        assert req("/api/professor/abrir", {"plano": "p2", "substituir": True})["ok"]
        assert W.E.ex["criterios"]["acerto_min_pct"] == 80
        (PL.PLANOS / "p3.json").write_text(_json.dumps({"titulo": "p3", "habilidade": "LEI-01", "etapas": [
            {"titulo": "a", "exercicio": {"modo": "notas", "de": "C4", "ate": "G4", "n": 2}}]}), encoding="utf-8")
        assert req("/api/professor/abrir", {"plano": "p3", "substituir": True})["ok"]
        assert W.E.ex["habilidade"] == "LEI-01" and W.E.ex["criterios"]["acerto_min_pct"] == 95
        modo, ex = W.novo_exercicio({"modo": "ritmo", "nivel": 1, "bpm": 60, "habilidade": "RIT-01"})
        assert ex["habilidade"] == "RIT-01" and ex["criterios"]["faltas_max"] == 0
        modo, ex = W.novo_exercicio({"modo": "leitura", "nivel": 1, "bpm": 60, "habilidade": "LEI-03"})
        assert "acerto_min_pct" not in ex["criterios"]                    # critério de outro modo não entra
        # habilidade inexistente na etapa: plano inválido, com o motivo
        _plano_notas(PL, "p4", habilidade="XYZ-99")
        r = req("/api/professor/abrir", {"plano": "p4", "substituir": True})
        assert not r.get("ok") and "XYZ-99" in r.get("erro", ""), r


_PORTAS_OK = {"in": ["Digital Piano 0"], "out": []}


@teste
def t_tecla_depois_do_plano_nao_inicia_avulsa():
    """Aula 2: Lá0 na tela de resultado do plano terminado recomeçou o exercício fora de plano."""
    with _pagina_com_planos(18810) as (P, url, req, PL), _piano_de_verdade(_PORTAS_OK):
        assert req("/api/aula/iniciar", {})["ok"]
        _plano_notas(PL, "p1")
        _terminar_plano_de_notas(req)
        r = req("/api/tocar", {"via": "tecla"})
        assert r.get("_http") == 409 and r["aguarde"] and "Aguarde o próximo exercício do professor" in r["erro"], r
        assert req("/api/status")["fase"] == "resultado"
        # pelo botão continua possível
        assert req("/api/tocar", {"via": "botao"})["ok"]
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 5)
        # exercício que o próprio aluno gerou: a tecla vale
        assert req("/api/novo", {"modo": "notas", "de": "C4", "ate": "G4", "n": 1}).get("ex")
        assert req("/api/tocar", {"via": "tecla"})["ok"]
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 5)
        # sem aula gravando (treino por conta própria): a tecla repete, como antes
        _terminar_plano_de_notas(req)
        assert req("/api/aula/encerrar", {"forcar": True, "motivo": "teste"})["ok"]
        assert req("/api/tocar", {"via": "tecla"})["ok"]
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 5)


@teste
def t_professor_abrir_substitui_avulsa_sem_notas():
    """Aula 2: rodada avulsa aberta e vazia recusava o `professor abrir` até alguém parar a rodada na mão."""
    with _pagina_com_planos(18811) as (P, url, req, PL), _piano_de_verdade(_PORTAS_OK):
        assert req("/api/aula/iniciar", {})["ok"]
        _plano_notas(PL, "p1")
        _plano_notas(PL, "p2", n=3)
        gravadas = lambda: sorted(f.name for f in P.GRAV.glob("*/*.json") if not f.name.startswith("aula-"))  # noqa: E731
        for par in ({"modo": "notas", "de": "C4", "ate": "G4", "n": 5},
                    {"modo": "ritmo", "nivel": 1, "bpm": 40, "compassos": 2}):           # sem tempo e com clique
            assert req("/api/novo", par).get("ex")
            assert req("/api/tocar", {"via": "botao"})["ok"]
            assert _esperar(lambda: req("/api/status")["fase"] in ("contagem", "tocando"), 5)
            antes = gravadas()
            _tocar_agora(21)                                        # Lá0 é comando, não nota: continua vazia
            r = req("/api/professor/abrir", {"plano": "p2"})
            assert r.get("ok") and r["plano"]["id"] == "p2", r
            assert req("/api/status")["fase"] == "pronto" and gravadas() == antes        # rodada vazia não é gravada
            assert req("/api/plano/abandonar", {})["plano_fim"]["arquivo"] is None
        # com uma nota tocada: protegida
        assert req("/api/novo", {"modo": "notas", "de": "C4", "ate": "G4", "n": 5}).get("ex")
        assert req("/api/tocar", {"via": "botao"})["ok"]
        _tocar_agora(90)
        r = req("/api/professor/abrir", {"plano": "p2"})
        assert r.get("_http") == 409 and "meio de uma rodada" in r["erro"], r
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 5)
        # rodada de plano em andamento, mesmo vazia e com --substituir: protegida
        assert req("/api/professor/abrir", {"plano": "p1"})["ok"] and req("/api/tocar", {"via": "tecla"})["ok"]
        r = req("/api/professor/abrir", {"plano": "p2", "substituir": True})
        assert r.get("_http") == 409 and "meio de uma rodada" in r["erro"], r
        req("/api/parar", {})
        assert _esperar(lambda: req("/api/status")["fase"] == "resultado", 5)


@teste
def t_a_frio_em_serie_nao_aquece_com_o_teste_anterior():
    """Aula 2: no plano com 5 etapas a frio, as notas de um teste contavam como aquecimento do seguinte."""
    frio = {"conduta": "a_frio", "degrau": "D5", "exercicio": dict(LEIT_RAPIDA)}

    def abrir(req, *etapas):
        (PL.PLANOS / "serie.json").write_text(_json.dumps({"titulo": "serie", "etapas": [
            dict({"titulo": f"E{k + 1}", "rodadas": 1, "min_aprovadas": 1}, **e) for k, e in enumerate(etapas)]}),
            encoding="utf-8")
        assert req("/api/professor/abrir", {"plano": "serie", "substituir": True})["ok"]

    def violacoes(req):
        return {v["tipo"]: v["notas"] for v in _rodada(req, {"jitter_ms": 4})["conduta"]["violacoes"]}
    with _pagina_com_planos(18812) as (P, url, req, PL):
        assert req("/api/aula/iniciar", {})["ok"]
        abrir(req, frio, frio, frio, frio)
        assert violacoes(req) == {}
        assert req("/api/novo", {}).get("ex")
        assert violacoes(req) == {}                                 # só o teste 1 tocou antes: vale como a frio
        _notas_antes(req, 3)                                        # entre as etapas, antes de a 3ª aparecer
        assert req("/api/novo", {}).get("ex")
        assert violacoes(req) == {"aquecido_antes": 3}
        assert req("/api/novo", {}).get("ex")
        _notas_antes(req, 2)                                        # com a 4ª já na tela
        assert violacoes(req) == {"tocou_antes": 2, "aquecido_antes": 3}
        # tudo o que foi tocado antes do plano (inclusive testes de outro plano) e em etapa de ensino conta
        abrir(req, frio, {"exercicio": dict(LEIT_RAPIDA)}, frio)
        antes_do_plano = violacoes(req)["aquecido_antes"]
        assert antes_do_plano > 5
        assert req("/api/novo", {}).get("ex")
        _rodada(req, {"jitter_ms": 4})                              # etapa 2: ensino
        assert req("/api/novo", {}).get("ex")
        assert violacoes(req)["aquecido_antes"] > antes_do_plano


@teste
def t_aba_aulas_lista_e_detalhe():
    """Aba Aulas: só as aulas que contam; o detalhe junta sessões da aula, notas por minuto, histórico e resumo."""
    import json as _j
    import aulas_vista as AV
    import web as W
    with _raiz_temporaria() as P:
        dia = P.GRAV / "2026-12-20"
        dia.mkdir()
        (P.GRAV / "_testes").mkdir()

        def aula(nome, pasta=dia, **extra):
            ev = [{"t": 5 + i * 0.5, "tipo": "on", "nota": 60 + i % 5, "vel": 50, "canal": 0} for i in range(10)]
            ev += [{"t": 70.0, "tipo": "on", "nota": 72, "vel": 40, "canal": 0},
                   {"t": 70.3, "tipo": "off", "nota": 72, "vel": 0, "canal": 0}]
            d = {"versao": 1, "tipo": "aula", "estado": "encerrada", "inicio": "2026-12-20T10:00:00.000",
                 "fim": "2026-12-20T10:03:00", "duracao_s": 180.0, "resumo": {"notas": 11}, "eventos": ev,
                 "marcas": [{"t": 0, "hora": "10:00:00.00", "tipo": "aula_inicio"},
                            {"t": 4, "hora": "10:00:04.00", "tipo": "exercicio_inicio", "rotulo": "Escala", "plano": "p1"},
                            {"t": 20, "hora": "10:00:20.00", "tipo": "exercicio_fim",
                             "arquivo": "gravacoes/2026-12-20/100020_escala-web.json", "aprovado": True},
                            {"t": 30, "hora": "10:00:30.00", "tipo": "exercicio_inicio", "rotulo": "Ritmo"},
                            {"t": 50, "hora": "10:00:50.00", "tipo": "exercicio_fim",
                             "arquivo": "gravacoes/2026-12-20/100050_ritmo-web.json", "aprovado": False},
                            {"t": 55, "hora": "10:00:55.00", "tipo": "registro",
                             "arquivo": "gravacoes/2026-12-20/100055_plano-sessao-p1.json", "aprovado": False},
                            {"t": 60, "hora": "10:01:00.00", "tipo": "mensagem", "de": "professor", "rotulo": "fala",
                             "texto": "Bem-vindo"},
                            {"t": 90, "hora": "10:01:30.00", "tipo": "exercicio_inicio", "rotulo": "descartado"},
                            {"t": 180, "hora": "10:03:00.00", "tipo": "aula_fim"}]}
            d.update(extra)
            (pasta / nome).write_text(_j.dumps(d), encoding="utf-8")

        aula("aula-1000.json", id="aula 1 - 20261220")
        aula("aula-0900.json", vazia=True)                       # não conta
        aula("aula-0930.json", descartada=True)                  # não conta
        aula("aula-1000.json", pasta=P.GRAV / "_testes")         # teste do sistema: fora
        ses = {"tipo": "plano-sessao", "quando": "2026-12-20T10:00:55", "titulo": "Bloco 1", "plano": "p1",
               "aula": "aula 1 - 20261220", "status": "concluida", "duracao_s": 50, "veredito": {"aprovado": False},
               "resumo": {}, "etapas": [{"titulo": "e1", "veredito": {"passou": False}, "rodadas": [
                   {"arquivo": "gravacoes/2026-12-20/100020_escala-web.json", "aprovado": True},
                   {"arquivo": "gravacoes/2026-12-20/100050_ritmo-web.json", "aprovado": False}]}]}
        (dia / "100055_plano-sessao-p1.json").write_text(_j.dumps(ses), encoding="utf-8")
        outra = dict(ses, aula="aula 9 - 20261201", titulo="De outra aula")
        (dia / "100056_plano-sessao-p2.json").write_text(_j.dumps(outra), encoding="utf-8")
        (P.RAIZ / "historico" / "resumos").mkdir(parents=True)
        (P.RAIZ / "historico" / "2026-12-20.md").write_text("# Aula de 2026-12-20 — Aula 1\n- ok\n", encoding="utf-8")
        (P.RAIZ / "historico" / "resumos" / "2026-12-20-1000.md").write_text("# Resumo\n", encoding="utf-8")

        sessoes = W.listar_sessoes(limite=10**6)
        lista = AV.listar(sessoes, P.GRAV, P.RAIZ)
        assert [a["arquivo"] for a in lista] == ["gravacoes/2026-12-20/aula-1000.json"], lista
        a = lista[0]
        assert (a["numero"], a["sessoes"], a["sessoes_ok"], a["exercicios"], a["exercicios_ok"]) == (1, 1, 0, 2, 1), a
        assert a["titulo"].startswith("Aula de 2026-12-20") and a["dia_semana"] == "dom"

        d = AV.detalhe(a["arquivo"], sessoes, P.GRAV, P.RAIZ)
        assert [s["titulo"] for s in d["sessoes"]] == ["Bloco 1"]             # só a sessão desta aula
        s = d["sessoes"][0]
        assert (s["t_ini"], s["t_fim"], s["situacao"]) == (4, 55, "reprovada"), s   # 1ª rodada → registro
        assert d["notas_por_minuto"] == [10, 1, 0], d["notas_por_minuto"]          # note-off não conta
        assert [e["aprovado"] for e in d["exercicios"]] == [True, False, None]
        assert d["exercicios"][2]["sem_fim"] and d["numeros"]["exercicios"] == 2
        assert d["numeros"]["notas"] == 11 and d["numeros"]["mensagens"] == 1
        assert d["historico_arquivo"] == "historico/2026-12-20.md" and d["resumo"] == "# Resumo\n"
        assert "eventos" not in d                                             # não manda o MIDI cru
        for ruim in ("../config.json", "gravacoes/2026-12-20/100055_plano-sessao-p1.json",
                     "gravacoes/_testes/aula-1000.json", "gravacoes/2026-12-20/aula-1111.json", ""):
            try:
                AV.detalhe(ruim, sessoes, P.GRAV, P.RAIZ)
            except ValueError:
                continue
            raise AssertionError(f"aceitou {ruim!r}")


# ---------------------------------------------------------------- ganchos da gravação não falham calados
@teste
def t_gancho_que_falha_avisa_e_nao_perde_a_gravacao():
    """Antes, um gancho com erro (marca na aula, aula gravando) era engolido em silêncio: o exercício sumia da
    gravação da aula sem rastro. Agora a gravação continua salva e o erro aparece."""
    def quebra_marca(rel, dados):
        raise RuntimeError("hub sem aula")

    def quebra_aula():
        raise KeyError("estado")
    with _raiz_temporaria() as P:
        P.AO_SALVAR.append(quebra_marca)
        P.AULA_DE.append(quebra_aula)
        err = io.StringIO()
        with _ctx.redirect_stderr(err):
            arq = P.salvar_gravacao({"tipo": "livre", "eventos": []}, "gancho")
        assert arq.exists() and "aula" not in _json.loads(arq.read_text(encoding="utf-8"))
        txt = err.getvalue()
        assert "a marca na gravação da aula falhou — RuntimeError: hub sem aula" in txt, txt
        assert "não consegui saber a aula gravando — KeyError" in txt, txt


# ---------------------------------------------------------------- documentação × CLI
DOCS_VIGENTES = ["CLAUDE.md", "processo-aula.md", "conduta-exercicios.md", "README.md", "catalogo-habilidades.md",
                 "historico/_modelo.md", "prompts/auditoria.md", "prompts/engenharia.md"]


def _cli_do_tutor():
    """{comando: (opções, subcomandos)} de ./piano (piano.py, progresso.py, busca.py); subcomandos = {nome:
    opções só dele} (subparser, como em progresso) ou {nome: set()} (ação posicional, como aula/professor)."""
    import argparse
    import busca
    import piano
    import progresso

    def opcoes(p):
        return {o for a in p._actions for o in a.option_strings}

    def subs(p):
        for a in p._actions:
            if isinstance(a, argparse._SubParsersAction):
                return {n: opcoes(x) for n, x in a.choices.items()}
            if not a.option_strings and isinstance(a.choices, (list, tuple)):
                return {n: set() for n in a.choices}
        return None

    def comandos(ap):
        return next(a for a in ap._actions if isinstance(a, argparse._SubParsersAction)).choices.items()
    cli = {n: (opcoes(p), subs(p)) for n, p in comandos(piano.construir_parser())}
    pr = progresso.construir_parser()
    cli["progresso"] = (opcoes(pr), subs(pr))
    cli.update({n: (opcoes(p), None) for n, p in comandos(busca.construir_parser())})     # buscar, indexar
    return cli


def _citacoes_do_piano(texto):
    """(nº da linha, trecho) de cada trecho de código — bloco ``` (linha a linha) ou `inline` — com ./piano."""
    out = []

    def bloco(m):
        ini = texto.count("\n", 0, m.start()) + 2
        out.extend((ini + k, ln) for k, ln in enumerate(m.group(1).split("\n")) if "./piano" in ln)
        return "\n" * m.group(0).count("\n")                        # mantém a numeração das linhas
    resto = re.sub(r"```[^\n]*\n(.*?)```", bloco, texto, flags=re.S)
    for m in re.finditer(r"`([^`]{1,600})`", resto):
        if "./piano" in m.group(1):
            out.append((resto.count("\n", 0, m.start()) + 1, m.group(1)))
    return out


def conferir_docs_cli(raiz, docs=DOCS_VIGENTES):
    """Lista de problemas 'arquivo:linha: …' — comando, subcomando ou --opção citado que o CLI não tem."""
    cli = _cli_do_tutor()
    problemas = []
    for nome in docs:
        f = Path(raiz) / nome
        if not f.exists():
            continue
        for linha, trecho in _citacoes_do_piano(f.read_text(encoding="utf-8")):
            for parte in re.split(r"(?<![\w/.-])\./piano\b", trecho)[1:]:
                parte = re.split(r";|&&|\bpython3?\b", parte)[0]
                parte = re.sub(r"\"[^\"]*\"|'[^']*'", " ", parte).replace("|", " ")   # argumentos entre aspas
                tokens = parte.split()
                if not tokens or not re.fullmatch(r"[a-z][a-z-]*", tokens[0]):
                    continue                                          # -h, <cmd>, …
                cmd = tokens[0]
                if cmd not in cli:
                    problemas.append(f"{nome}:{linha}: comando inexistente: ./piano {cmd}")
                    continue
                validas, subs = cli[cmd]
                if subs is not None:
                    sub = tokens[1] if len(tokens) > 1 and re.fullmatch(r"[a-z][a-z_-]*", tokens[1]) else None
                    if sub in subs:
                        validas = validas | subs[sub]
                    else:
                        if sub is not None and not any(s.startswith("--") for s in tokens[1:2]):
                            problemas.append(f"{nome}:{linha}: subcomando inexistente: ./piano {cmd} {sub}")
                        validas = validas.union(*subs.values())
                for op in re.findall(r"(?<![\w-])--[\w-]+", parte):
                    if op not in validas:
                        problemas.append(f"{nome}:{linha}: ./piano {cmd}: opção inexistente {op}")
    return sorted(problemas, key=lambda p: (p.split(":")[0], int(p.split(":")[1])))


@teste
def t_docs_citam_comandos_e_opcoes_que_existem():
    """Todo ./piano <comando> [sub] --opção citado nas instruções vigentes (CLAUDE.md, processo, conduta, README,
    catálogo, modelo do histórico, prompts vigentes) existe no CLI. A documentação é o manual de quem conduz a
    aula; a auditoria conferia isso à mão (480 opções em 2026-12-17)."""
    raiz = Path(__file__).resolve().parent.parent
    problemas = conferir_docs_cli(raiz)
    assert not problemas, "\n".join(problemas)
    # o conferidor pega o que deve pegar
    with _tmp.TemporaryDirectory() as d:
        (Path(d) / "CLAUDE.md").write_text("Use `./piano web --aula --voar` e `./piano aula decolar`.\n"
                                           "```bash\n./piano progresso registrar X aprovado --nota 3\n```\n"
                                           "`./piano voar` · `./piano <cmd> --opção` · `./piano ver \"escala --tom G\"`\n",
                                           encoding="utf-8")
        assert conferir_docs_cli(d, ["CLAUDE.md"]) == [
            "CLAUDE.md:1: ./piano web: opção inexistente --voar",
            "CLAUDE.md:1: subcomando inexistente: ./piano aula decolar",
            "CLAUDE.md:3: ./piano progresso: opção inexistente --nota",
            "CLAUDE.md:5: comando inexistente: ./piano voar"], conferir_docs_cli(d, ["CLAUDE.md"])


# ---------------------------------------------------------------- escrita atômica dos arquivos de estado
@teste
def t_gravar_atomico_nao_deixa_arquivo_pela_metade():
    """Se o processo cair no meio da escrita, o arquivo antigo fica inteiro (temporário + os.replace)."""
    import arquivos as ARQ
    with _tmp.TemporaryDirectory() as d:
        f = Path(d) / "progresso.json"
        dados = {"a": "ação ♩", "n": [1, 2]}
        ARQ.gravar_json(f, dados, final="\n")                       # mesmos bytes do write_text de antes
        assert f.read_bytes() == (_json.dumps(dados, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        antes = f.read_bytes()
        orig = ARQ.os.replace

        def queda(*a):
            raise OSError("queda simulada")
        ARQ.os.replace = queda                                      # caiu depois de escrever o temporário
        try:
            ARQ.gravar_json(f, {"a": "novo"})
            raise AssertionError("o erro sumiu")
        except OSError:
            pass
        finally:
            ARQ.os.replace = orig
        assert f.read_bytes() == antes and [p.name for p in Path(d).iterdir()] == ["progresso.json"]
        try:
            ARQ.gravar_json(f, {"x": object()})                     # dado que não vira JSON: nada muda
            raise AssertionError("aceitou")
        except TypeError:
            pass
        assert f.read_bytes() == antes and len(list(Path(d).iterdir())) == 1
        chamadas = []

        def ocupado(a, b):                                          # Windows: destino aberto por um instante
            chamadas.append(1)
            if len(chamadas) < 3:
                raise PermissionError("em uso")
            orig(a, b)
        ARQ.os.replace = ocupado
        try:
            ARQ.gravar_texto(f, "x\n")
        finally:
            ARQ.os.replace = orig
        assert f.read_bytes() == b"x\n" and len(chamadas) == 3


@teste
def t_escritas_persistentes_sao_atomicas():
    """Arquivo que guarda estado (gravação, sessão, progresso, config, plano, catálogo, resumo) se grava por
    arquivos.gravar_texto/gravar_json. write_text/json.dump/open('w') direto deixam o arquivo vazio ou pela
    metade se o processo cair no meio — e a página e o terminal escrevem na mesma pasta."""
    descartaveis = {                               # (arquivo, trecho da linha): por que pode escrever direto
        ("avaliar_busca.py", "(raiz / rel).write_text("): "monta uma raiz temporária para avaliar a busca",
        ("simular.py", 'open(a.saida, "w"'): "ferramenta de teste: grava a captura simulada onde pediram",
        ("simular.py", "json.dump({"): "idem (mesma escrita, linha de baixo)",
        ("midi_io.py", 'wave.open(caminho, "wb")'): "som do clique gerado num arquivo temporário",
    }
    achados = []
    for f in sorted(Path(__file__).resolve().parent.glob("*.py")):
        if f.name.startswith("testes") or f.name == "arquivos.py":
            continue
        for k, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.write_text\(|json\.dump\(|open\([^)]*[\"'][wx]", ln) and \
                    not any(f.name == a and t in ln for a, t in descartaveis):
                achados.append(f"{f.name}:{k}: {ln.strip()}")
    assert not achados, "use arquivos.gravar_json/gravar_texto:\n" + "\n".join(achados)


def _argumentos(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 scripts/testes.py",
                                 description="Testes do tutor (avaliador, página simulada, planos, memória, busca). "
                                             "Sem opções: todos, em ordem — é o que o ./verificar.sh roda.")
    ap.add_argument("-v", action="store_true", help="mostra o relatório do avaliador nos testes que o imprimem")
    ap.add_argument("-k", action="append", default=[], metavar="TEXTO",
                    help="só os testes cujo nome contém TEXTO (repita para somar: -k ouvir -k conduta)")
    ap.add_argument("-x", action="store_true", help="para na primeira falha")
    ap.add_argument("--tempos", action="store_true", help="mostra o tempo de cada teste e, no fim, os 10 mais lentos")
    ap.add_argument("--lista", action="store_true", help="só lista os nomes (com -k, os escolhidos)")
    ap.add_argument("-j", type=int, default=1, metavar="N",
                    help="roda em N processos ao mesmo tempo (cada teste já usa pasta e porta próprias); os marcados "
                         "@serial rodam sozinhos no fim. Padrão 1 (um de cada vez, na ordem)")
    return ap.parse_args(argv)


def _rodar_um(nome, capturar=False):
    """Roda um teste; devolve (nome, traceback ou None, segundos, o que ele imprimiu se capturar)."""
    import contextlib
    import time
    fn = next(f for f in TESTES if f.__name__ == nome)
    buf = io.StringIO()
    t0 = time.perf_counter()
    erro = None
    try:
        with contextlib.redirect_stdout(buf) if capturar else contextlib.nullcontext():
            fn()
    except Exception:
        erro = traceback.format_exc()
    return nome, erro, time.perf_counter() - t0, buf.getvalue()


def _em_paralelo(nomes, j, parar_na_falha):
    """Gera os resultados de _rodar_um à medida que os processos terminam (fork: herdam os módulos já
    carregados; o estado global que um teste mexe fica no processo dele)."""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, as_completed
    ex = ProcessPoolExecutor(j, mp_context=mp.get_context("fork"))
    try:
        futuros = [ex.submit(_rodar_um, n, True) for n in nomes]
        for f in as_completed(futuros):
            r = f.result()
            yield r
            if r[1] is not None and parar_na_falha:
                break
    finally:
        ex.shutdown(wait=True, cancel_futures=True)


def main(argv=None):
    import time
    a = _argumentos(sys.argv[1:] if argv is None else argv)
    escolhidos = [fn for fn in TESTES if not a.k or any(k in fn.__name__ for k in a.k)]
    if not escolhidos:
        sys.exit(f"nenhum teste com {' ou '.join(repr(k) for k in a.k)} no nome (veja --lista)")
    if a.lista:
        print("\n".join(fn.__name__ for fn in escolhidos))
        return
    falhas, rodados, tempos = 0, 0, []
    t_ini = time.perf_counter()
    nomes = [fn.__name__ for fn in escolhidos]
    if a.j > 1:
        resultados = itertools.chain(_em_paralelo([n for n in nomes if n not in SERIAIS], a.j, a.x),
                                     (_rodar_um(n) for n in nomes if n in SERIAIS))
    else:
        resultados = (_rodar_um(n) for n in nomes)
    for nome, erro, dt, saida in resultados:
        rodados += 1
        tempos.append((dt, nome))
        if saida:
            print(saida, end="" if saida.endswith("\n") else "\n")
        quanto = f"  ({dt:.1f} s)" if a.tempos else ""
        if erro is None:
            print(f"ok    {nome}{quanto}", flush=True)
        else:
            falhas += 1
            print(f"FALHA {nome}{quanto}", flush=True)
            sys.stderr.write(erro)
            sys.stderr.flush()
            if a.x:
                break
    if a.tempos:
        print("\nMais lentos:")
        for dt, nome in sorted(tempos, reverse=True)[:10]:
            print(f"  {dt:6.1f} s  {nome}")
        print(f"  soma {sum(dt for dt, _ in tempos):.0f} s · relógio {time.perf_counter() - t_ini:.0f} s")
    if rodados < len(escolhidos):
        print(f"\n(parou na primeira falha; não rodaram: {len(escolhidos) - rodados})")
    print(f"\n{rodados - falhas}/{rodados} testes passaram.")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
