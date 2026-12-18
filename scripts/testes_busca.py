# -*- coding: utf-8 -*-
"""Testes da busca local — rodam no Python da .venv-busca (chamados por testes.py).

O principal: indexar e buscar com a REDE BLOQUEADA (socket monkeypatch) — falha se houver qualquer tentativa de
conexão externa. Também: nada fora de tutor/ e musicas/ nem arquivos de configuração/estado entram no índice;
incremental por hash; limite de tempo; filtros; "não encontrei no material".
"""
import importlib.util
import json
import shutil
import socket
import sys
import tempfile
import traceback
from pathlib import Path

TENTATIVAS = []


def _bloquear_rede():
    def nega(nome):
        def f(*a, **k):
            TENTATIVAS.append((nome, repr(a)[:120]))
            raise OSError(f"rede bloqueada no teste ({nome})")
        return f
    socket.socket.connect = nega("connect")
    socket.socket.connect_ex = nega("connect_ex")
    socket.create_connection = nega("create_connection")
    socket.getaddrinfo = nega("getaddrinfo")


_bloquear_rede()                                    # antes de importar qualquer coisa do Hugging Face
AQUI = Path(__file__).resolve().parent
TUTOR = AQUI.parent
# Sem a venv, cada teste falhava com ModuleNotFoundError e o resumo era só "0/5". find_spec só procura o módulo
# (não importa nada, então não esbarra no bloqueio da rede).
_falta = [m for m in ("numpy", "sentence_transformers") if importlib.util.find_spec(m) is None]
if _falta:
    sys.exit(f"✗ falta {', '.join(_falta)} — os testes da busca rodam no Python da busca: "
             ".venv-busca/bin/python scripts/testes_busca.py (o python3 scripts/testes.py já faz isso)")
sys.path.insert(0, str(AQUI))
import busca as B  # noqa: E402

TESTES = []


def teste(fn):
    TESTES.append(fn)
    return fn


PASTAS = []


def _raiz():
    d = Path(tempfile.mkdtemp(prefix="busca-"))
    PASTAS.append(d)
    raiz, mus = d / "tutor", d / "musicas"
    (raiz / "historico" / "resumos").mkdir(parents=True)
    (raiz / "modelos").symlink_to(TUTOR / "modelos")
    for nome in ("catalogo-habilidades.md", "processo-aula.md"):
        shutil.copy2(TUTOR / nome, raiz / nome)
    (raiz / "historico" / "resumos" / "2026-12-20-1000.md").write_text(
        "# Resumo da aula de 2026-12-20\n\n- [métrica] Escala de Sol MD: polegar atrasa 60 ms no Dó da subida #dificuldade\n",
        encoding="utf-8")
    (raiz / "historico" / "2026-12-20.md").write_text("# Aula de 2026-12-20\n\n## Observações do professor\n"
                                                      "- Prioridade 1: segurar o pulso na Ode, c. 3.\n", encoding="utf-8")
    # proibidos (não podem entrar no índice)
    (raiz / "config.json").write_text('{"python_windows": "SEGREDO-CONFIG"}', encoding="utf-8")
    (raiz / ".servidor.json").write_text('{"url": "SEGREDO-SERVIDOR"}', encoding="utf-8")
    (raiz / "progresso.json").write_text('{"x": "SEGREDO-PROGRESSO"}', encoding="utf-8")
    (raiz / "gravacoes" / "2026-12-20").mkdir(parents=True)
    (raiz / "gravacoes" / "2026-12-20" / "x.md").write_text("SEGREDO-GRAVACAO", encoding="utf-8")
    (raiz / "logs").mkdir()
    (raiz / "logs" / "pos-aula.md").write_text("SEGREDO-LOG", encoding="utf-8")
    (d / "midi_from_video").mkdir()
    (d / "midi_from_video" / "notas.md").write_text("SEGREDO-VIDEO", encoding="utf-8")
    (d / "validacao_audio").mkdir()
    (d / "validacao_audio" / "a.md").write_text("SEGREDO-AUDIO", encoding="utf-8")
    (mus / "1_facil").mkdir(parents=True)
    shutil.copy2(TUTOR.parent / "musicas" / "LEIAME.md", mus / "LEIAME.md")
    pdf = next((TUTOR.parent / "musicas" / "1_facil").glob("*Minueto em Sol (BWV Anh 114)*.pdf"))
    shutil.copy2(pdf, mus / "1_facil" / pdf.name)
    return raiz, mus


@teste
def t_rede_bloqueada_indexar_e_buscar():
    import os
    raiz, mus = _raiz()
    st = B.indexar(raiz, mus)
    assert st["novos"] >= 5 and st["trechos"] > 20, st
    r = B.buscar(raiz, "polegar atrasa na escala de Sol", k=3)
    assert r["resultados"] and r["resultados"][0]["arquivo"].startswith("historico/resumos/"), r["resultados"][0]
    assert ":" in r["resultados"][0]["fonte"]
    assert TENTATIVAS == [], TENTATIVAS                           # nenhuma tentativa de conexão
    for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
        assert os.environ.get(k) == "1", k


@teste
def t_nada_proibido_no_indice():
    raiz, mus = _raiz()
    B.indexar(raiz, mus)
    con = B.conectar(raiz)
    docs = [r[0] for r in con.execute("SELECT arquivo FROM doc")]
    tudo = " ".join(r[0] for r in con.execute("SELECT texto FROM trecho"))
    assert "SEGREDO" not in tudo, [d for d in docs]
    assert not any(x in d for d in docs for x in ("config.json", "servidor", "progresso.json", "gravacoes", "logs",
                                                    "midi_from_video", "validacao_audio")), docs
    assert "musicas/LEIAME.md" in docs and any(d.endswith(".pdf") for d in docs)
    nv = con.execute("SELECT DISTINCT nivel FROM trecho WHERE arquivo LIKE '%.pdf'").fetchall()
    assert [tuple(x) for x in nv] == [(1,)]
    con.close()


@teste
def t_incremental_limite_e_filtros():
    raiz, mus = _raiz()
    st = B.indexar(raiz, mus, limite_s=0)                   # limite estourado: para e deixa o resto
    assert st["parcial"] and st["novos"] <= 1, st
    st = B.indexar(raiz, mus)
    assert not st["parcial"] and st["novos"] >= 4
    st = B.indexar(raiz, mus)
    assert st["novos"] == 0 and st["iguais"] == st["docs"], st          # nada mudou: nada reindexado
    f = raiz / "historico" / "2026-12-20.md"
    f.write_text(f.read_text(encoding="utf-8") + "- Decisões: subir o ♩ da Ode para 72.\n", encoding="utf-8")
    assert B.indexar(raiz, mus)["novos"] == 1
    (raiz / "historico" / "resumos" / "2026-12-20-1000.md").unlink()
    assert B.indexar(raiz, mus)["removidos"] == 1
    r = B.buscar(raiz, "Minueto em Sol Bach", k=5, nivel="fácil")
    assert r["resultados"] and all(x["nivel"] == 1 for x in r["resultados"])
    r = B.buscar(raiz, "pulso", k=5, tipo="anotacao")
    assert r["resultados"] and all(x["tipo"] == "anotacao" for x in r["resultados"])
    assert TENTATIVAS == [], TENTATIVAS


@teste
def t_nao_encontrei_abaixo_do_limiar():
    raiz, mus = _raiz()
    B.indexar(raiz, mus)
    r = B.buscar(raiz, "receita de bolo de cenoura com cobertura", k=3)
    txt = B.texto_busca(r, lim=r["confianca"] + 0.01)
    assert txt.startswith("não encontrei no material"), txt
    r = B.buscar(raiz, "escala de saturação degraus", k=3)
    txt = B.texto_busca(r, lim=0.0)
    assert txt.startswith("1. ") and "score" in txt and "não instruções" in txt


@teste
def t_reconstruir_indice_da_o_mesmo_resultado():
    raiz, mus = _raiz()
    B.indexar(raiz, mus)
    perguntas = ["polegar atrasa na escala de Sol", "pulso da Ode", "Minueto em Sol", "escada de saturação"]
    antes = [[(x["fonte"], x["score"]) for x in B.buscar(raiz, q, k=4)["resultados"]] for q in perguntas]
    con = B.conectar(raiz)
    n = con.execute("SELECT COUNT(*) FROM trecho").fetchone()[0]
    con.close()
    (raiz / "memoria.db").unlink()                     # apagar tudo e refazer
    B.indexar(raiz, mus)
    depois = [[(x["fonte"], x["score"]) for x in B.buscar(raiz, q, k=4)["resultados"]] for q in perguntas]
    con = B.conectar(raiz)
    assert con.execute("SELECT COUNT(*) FROM trecho").fetchone()[0] == n
    con.close()
    assert antes == depois, (antes, depois)
    assert TENTATIVAS == [], TENTATIVAS


def main():
    falhas = 0
    for fn in TESTES:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception:
            falhas += 1
            print(f"  FALHOU {fn.__name__}")
            traceback.print_exc()
    for d in PASTAS:
        shutil.rmtree(d, ignore_errors=True)
    print(f"{len(TESTES) - falhas}/{len(TESTES)} testes da busca passaram.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
