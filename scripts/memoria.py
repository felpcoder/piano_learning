# -*- coding: utf-8 -*-
"""Memória estruturada do desempenho — banco SQLite DERIVADO das gravações (`tutor/memoria.db`).

Regras (pedido do aluno, 2026-12-13):
- As métricas são as do avaliador que gerou a gravação (campo `avaliacao`): aqui só se ORGANIZA, não se julga
  de novo. A regressão (`regressao()`) reavalia `exercicio`+`eventos` com o avaliador atual e, se divergir,
  vale o gravado e a divergência é registrada para o aluno — nada é "corrigido".
- `gravacoes/` é somente leitura: este módulo só abre arquivos para ler.
- Gravação corrompida, vazia ou sem exercício identificável → `valida = 0` com o motivo; fica fora das
  estatísticas. Nunca se adivinha o exercício.
- Banco apagável: `reconstruir()` refaz tudo a partir das gravações (backup antes). Schema versionado com
  migrações; backup com carimbo em `tutor/backups/` antes de migrar.
- Backfill idempotente: chave = caminho do arquivo + hash do conteúdo.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
GRAV = RAIZ / "gravacoes"
DB = RAIZ / "memoria.db"
BACKUPS = RAIZ / "backups"
IGNORAR_PASTAS = {"_testes"}                     # gravações de teste do sistema: não são aula
TIPOS_SESSAO = {"plano-sessao", "leitura-sessao", "ritmo-sessao"}
TIPOS_RESPOSTA = {"leitura-notas", "teoria"}    # avaliados por resposta (não por eventos × partitura)

MIGRACOES = [
    (1, """
    CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);
    CREATE TABLE aula (
        id INTEGER PRIMARY KEY, arquivo TEXT UNIQUE NOT NULL, hash TEXT NOT NULL,
        data TEXT, inicio TEXT, fim TEXT, estado TEXT, duracao_s REAL, notas INTEGER, exercicios INTEGER);
    CREATE TABLE sessao (
        id INTEGER PRIMARY KEY, arquivo TEXT UNIQUE NOT NULL, hash TEXT NOT NULL, tipo TEXT, modo TEXT,
        plano TEXT, titulo TEXT, aula_data TEXT, quando TEXT, status TEXT, aprovado INTEGER,
        habilidade TEXT, degrau TEXT);
    CREATE TABLE execucao (
        id INTEGER PRIMARY KEY, arquivo TEXT UNIQUE NOT NULL, hash TEXT NOT NULL,
        quando TEXT, data TEXT, tipo TEXT, modo TEXT, origem TEXT,
        exercicio TEXT, exercicio_titulo TEXT, exercicio_conteudo TEXT, habilidade TEXT,
        degrau TEXT, plano TEXT, etapa INTEGER, sessao_id INTEGER, aula_id INTEGER,
        valida INTEGER NOT NULL, motivo_invalida TEXT,
        aprovado INTEGER, pontuacao REAL,
        esperadas INTEGER, corretas INTEGER, erradas INTEGER, faltando INTEGER, extras INTEGER, precisao_pct REAL,
        bpm_alvo REAL, bpm_real REAL, bpm_dif_pct REAL,
        desvio_medio_ms REAL, desvio_max_ms REAL, metronomo_desvio_medio_ms REAL, tendencia_ms REAL,
        estabilidade_dp_ms REAL, deriva_pct REAL, hesitacoes INTEGER,
        assincronia_ms REAL, md_menos_me_ms REAL, vel_media REAL, vel_cv_pct REAL,
        acerto_pct REAL, tempo_medio_s REAL);
    CREATE TABLE nota (
        execucao_id INTEGER NOT NULL REFERENCES execucao(id) ON DELETE CASCADE,
        i INTEGER, compasso INTEGER, tempo REAL, mao TEXT, esperada TEXT, status TEXT, tocada TEXT,
        vel INTEGER, desvio_ms REAL, vs_metronomo_ms REAL, contexto TEXT);
    CREATE TABLE erro (
        execucao_id INTEGER NOT NULL REFERENCES execucao(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL, compasso INTEGER, tempo REAL, mao TEXT, esperada TEXT, tocada TEXT,
        valor REAL, contexto TEXT);
    CREATE TABLE divergencia (
        execucao_id INTEGER NOT NULL REFERENCES execucao(id) ON DELETE CASCADE,
        campo TEXT, gravado TEXT, reavaliado TEXT);
    CREATE INDEX ix_exec_ex ON execucao(exercicio);
    CREATE INDEX ix_exec_data ON execucao(data);
    CREATE INDEX ix_erro_exec ON erro(execucao_id);
    CREATE INDEX ix_nota_exec ON nota(execucao_id);
    """),
    (2, """
    CREATE TABLE resumo_aula (
        id INTEGER PRIMARY KEY, data TEXT, arquivo TEXT UNIQUE NOT NULL, tags TEXT, texto TEXT);
    """),
    # 3 = índice da busca (busca.py). Fica nesta lista única: as migrações são aplicadas em ordem de número.
    (3, """
    CREATE TABLE doc (arquivo TEXT PRIMARY KEY, hash TEXT NOT NULL, tipo TEXT, n_trechos INTEGER);
    CREATE TABLE trecho (
        id INTEGER PRIMARY KEY, arquivo TEXT NOT NULL REFERENCES doc(arquivo) ON DELETE CASCADE,
        secao TEXT, tipo TEXT, nivel INTEGER, data TEXT, texto TEXT NOT NULL);
    CREATE VIRTUAL TABLE trecho_fts USING fts5(texto, secao, tokenize = 'unicode61 remove_diacritics 2');
    CREATE TABLE trecho_vec (trecho_id INTEGER PRIMARY KEY REFERENCES trecho(id) ON DELETE CASCADE, vec BLOB);
"""),
    # 4 = conduta do exercício (conduta-exercicios.md): por sessão (gravada) e por execução (ligada pela sessão)
    (4, """
    ALTER TABLE sessao ADD COLUMN conduta TEXT;
    ALTER TABLE sessao ADD COLUMN conduta_ok INTEGER;
    ALTER TABLE sessao ADD COLUMN conduta_motivo TEXT;
    ALTER TABLE execucao ADD COLUMN conduta TEXT;
    ALTER TABLE execucao ADD COLUMN conduta_ok INTEGER;
    ALTER TABLE execucao ADD COLUMN conduta_motivo TEXT;
    """),
    # 5 = padrões de comportamento do perfil-erros: ♩ do início e a duração de cada nota (já gravados pelo
    # avaliador). Hash zerado = a próxima sincronização relê as gravações para preencher as colunas novas.
    (5, """
    ALTER TABLE execucao ADD COLUMN bpm_inicio REAL;
    ALTER TABLE nota ADD COLUMN duracao TEXT;
    ALTER TABLE nota ADD COLUMN valor_b REAL;
    ALTER TABLE nota ADD COLUMN dur_tocada_b REAL;
    UPDATE execucao SET hash = '';
    """),
    # 6 = a articulação entra no nome do exercício (staccato ≠ legato da mesma escala): relê as gravações.
    (6, "UPDATE execucao SET hash = '';"),
]


# ----------------------------------------------------------------- banco
def versao_schema(con) -> int:
    try:
        r = con.execute("SELECT valor FROM meta WHERE chave='schema_versao'").fetchone()
        return int(r[0]) if r else 0
    except sqlite3.OperationalError:
        return 0


def backup(caminho: Path, motivo: str) -> Path | None:
    """Cópia com carimbo em tutor/backups/ (antes de migrar, reconstruir ou mexer em progresso.*)."""
    if not caminho.exists():
        return None
    BACKUPS.mkdir(exist_ok=True)
    destino = BACKUPS / f"{caminho.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}-{motivo}{caminho.suffix}"
    shutil.copy2(caminho, destino)
    return destino


def conectar(caminho: Path | None = None, migracoes=None) -> sqlite3.Connection:
    caminho = Path(caminho or DB)
    migracoes = migracoes or MIGRACOES
    existia = caminho.exists()
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    v = versao_schema(con)
    pendentes = [(n, sql) for n, sql in migracoes if n > v]
    if pendentes and existia and v > 0:
        con.close()
        backup(caminho, f"antes-migracao-{v}-para-{pendentes[-1][0]}")
        con = sqlite3.connect(caminho)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
    for n, sql in pendentes:
        with con:
            con.executescript(sql)
            con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_versao', ?)", (str(n),))
    return con


def _hash(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()


def _pegar(d, caminho, padrao=None):
    for k in caminho.split("."):
        if not isinstance(d, dict) or k not in d:
            return padrao
        d = d[k]
    return d


def chave_exercicio(titulo: str | None) -> str | None:
    """Título sem o ♩ (o mesmo exercício em andamentos diferentes é o mesmo exercício)."""
    if not titulo:
        return None
    t = re.sub(r"\s*♩\s*=\s*\d+(?:[.,]\d+)?", "", titulo)
    t = re.sub(r"(\s—\s*)+(?=\s—|$)", "", t)
    t = re.sub(r"\s+—\s+(?=em\s)", " — ", t)
    return re.sub(r"\s{2,}", " ", t).strip(" —")


def nome_exercicio(ex: dict | None) -> str | None:
    """Nome do exercício na memória: o título sem o ♩ e, se for em staccato, com a articulação (que o título não diz)."""
    from exercicios import articulacao_diferente
    chave = chave_exercicio((ex or {}).get("titulo"))
    art = articulacao_diferente(ex) if chave else None
    return f"{chave} — {art}" if art else chave


def _conteudo(ex) -> str | None:
    ns = (ex or {}).get("notas")
    if not ns:
        return None
    return hashlib.sha1(json.dumps([(n.get("b"), n.get("p"), n.get("mao")) for n in ns]).encode()).hexdigest()[:12]


# ----------------------------------------------------------------- extrator (só organiza o que o avaliador disse)
def _altura(nome):
    if not nome:
        return None
    try:
        from teoria import ler_nota
        return ler_nota(nome).midi
    except Exception:
        return None


def _contextos(av) -> dict:
    """(mão, compasso, tempo) → contexto: passagem do polegar (do avaliador, quando há dedilhado) ou
    'salto ≥ 5ª (heurística)' entre notas esperadas seguidas da mesma mão."""
    ctx = {}
    for p in _pegar(av, "dedilhado.passagens", []) or []:
        ctx[(p.get("mao"), p.get("comp"), p.get("tempo"))] = "passagem do polegar"
    ult = {}
    for d in av.get("detalhe") or []:
        k = (d.get("mao"), d.get("comp"), d.get("tempo"))
        a = _altura(d.get("esperada"))
        ant = ult.get(d.get("mao"))
        if k not in ctx and a is not None and ant is not None and abs(a - ant) >= 7:
            ctx[k] = "salto ≥ 5ª (heurística)"
        if a is not None:
            ult[d.get("mao")] = a
    return ctx


def extrair(dados: dict) -> dict:
    """Gravação de exercício → {execucao, notas, erros}. Não reavalia: lê `avaliacao`."""
    av = dados.get("avaliacao") or {}
    ex = dados.get("exercicio") or {}
    tipo = dados.get("tipo")
    e = {"quando": dados.get("quando"), "data": (dados.get("quando") or "")[:10] or None, "tipo": tipo,
         "modo": dados.get("modo") or av.get("modo"), "origem": dados.get("origem") or "terminal",
         "exercicio": nome_exercicio(ex), "exercicio_titulo": ex.get("titulo"),
         "exercicio_conteudo": _conteudo(ex), "habilidade": dados.get("habilidade") or ex.get("habilidade"),
         "degrau": dados.get("degrau"), "valida": 1, "motivo_invalida": None}
    motivo = None
    if not ex or not ex.get("titulo"):
        motivo = "sem exercício identificável (captura livre ou gravação incompleta) — não adivinho"
    elif not av:
        motivo = "sem avaliação gravada"
    elif tipo in TIPOS_RESPOSTA:
        if not (dados.get("respostas") or []) or not any(m.get("status") != "pendente" for m in dados["respostas"]):
            motivo = "nenhuma resposta"
    elif not any(x.get("tipo") == "on" for x in dados.get("eventos") or []):
        motivo = "nenhuma nota recebida"
    if motivo:
        e.update(valida=0, motivo_invalida=motivo)
    e["aprovado"] = None if av.get("aprovado") is None else int(bool(av.get("aprovado")))
    if tipo in TIPOS_RESPOSTA:
        e.update(acerto_pct=av.get("acerto_pct"), tempo_medio_s=av.get("tempo_medio_s"))
        erros = []
        perguntas = ex.get("perguntas") or ex.get("notas") or []
        for k, m in enumerate(dados.get("respostas") or []):
            if m.get("status") not in ("ok", "pendente") and m.get("parte_de") is None:   # dupla/tripla: 1 erro só
                per = perguntas[k] if k < len(perguntas) else {}
                tent = m.get("tentativas") or []
                t0 = tent[0] if tent else None
                erros.append({"tipo": "resposta", "esperada": m.get("alvo") or per.get("texto") or per.get("nome"),
                              "tocada": (t0.get("motivo") if isinstance(t0, dict) else t0), "valor": m.get("tempo_s")})
        return {"execucao": e, "notas": [], "erros": erros}
    e.update({
        "pontuacao": av.get("pontuacao"),
        "esperadas": _pegar(av, "notas.esperadas"), "corretas": _pegar(av, "notas.corretas"),
        "erradas": _pegar(av, "notas.erradas"), "faltando": _pegar(av, "notas.faltando"),
        "extras": _pegar(av, "notas.extras"), "precisao_pct": _pegar(av, "notas.precisao_pct"),
        "bpm_alvo": _pegar(av, "tempo.bpm_alvo"), "bpm_real": _pegar(av, "tempo.bpm_real"),
        "bpm_dif_pct": _pegar(av, "tempo.bpm_dif_pct"),
        "desvio_medio_ms": _pegar(av, "tempo.desvio_medio_ms"), "desvio_max_ms": _pegar(av, "tempo.desvio_max_ms"),
        "metronomo_desvio_medio_ms": _pegar(av, "tempo.metronomo.medio_abs"),
        "tendencia_ms": _pegar(av, "tempo.tendencia_vs_metronomo_ms"),
        "estabilidade_dp_ms": _pegar(av, "tempo.regularidade_dp_ms"),
        "deriva_pct": _pegar(av, "tempo.deriva.variacao_pct"), "hesitacoes": _pegar(av, "tempo.hesitacoes"),
        "bpm_inicio": _pegar(av, "tempo.deriva.bpm_inicio"),
        "assincronia_ms": _pegar(av, "maos.assincronia_media_ms"), "md_menos_me_ms": _pegar(av, "maos.md_menos_me_ms"),
        "vel_media": _pegar(av, "dinamica.vel_media"), "vel_cv_pct": _pegar(av, "dinamica.cv_pct"),
    })
    ctx = _contextos(av)
    notas, erros = [], []
    for d in av.get("detalhe") or []:
        c = ctx.get((d.get("mao"), d.get("comp"), d.get("tempo")))
        notas.append({"i": d.get("i"), "compasso": d.get("comp"), "tempo": d.get("tempo"), "mao": d.get("mao"),
                      "esperada": d.get("esperada"), "status": d.get("status"), "tocada": d.get("tocada"),
                      "vel": d.get("vel"), "desvio_ms": d.get("desvio_ms"), "vs_metronomo_ms": d.get("vs_metronomo_ms"),
                      "contexto": c, "duracao": d.get("duracao"), "valor_b": d.get("valor_b"),
                      "dur_tocada_b": d.get("dur_tocada_b")})
        if d.get("status") in ("errada", "faltou"):
            erros.append({"tipo": d["status"], "compasso": d.get("comp"), "tempo": d.get("tempo"), "mao": d.get("mao"),
                          "esperada": d.get("esperada"), "tocada": d.get("tocada"), "contexto": c})
        elif d.get("classe") == "fora":               # janela de ritmo do próprio avaliador
            erros.append({"tipo": "tempo_fora", "compasso": d.get("comp"), "tempo": d.get("tempo"), "mao": d.get("mao"),
                          "esperada": d.get("esperada"), "valor": d.get("vs_metronomo_ms", d.get("desvio_ms")),
                          "contexto": c})
    for x in av.get("extras") or []:
        if isinstance(x, dict):
            erros.append({"tipo": "extra", "compasso": x.get("comp"), "tempo": x.get("tempo"), "mao": x.get("mao"),
                          "tocada": x.get("nota") or x.get("tocada")})
    for h in _pegar(av, "tempo.hesitacoes_onde", []) or []:
        erros.append({"tipo": "hesitacao", "compasso": h.get("comp"), "tempo": h.get("tempo"),
                      "valor": h.get("pausa_s")})
    for h in _pegar(av, "tempo.insercoes_onde", []) or []:
        erros.append({"tipo": "insercao", "compasso": h.get("comp"), "tempo": h.get("tempo")})
    for p in _pegar(av, "dedilhado.passagens", []) or []:
        if p.get("suspeita"):
            erros.append({"tipo": "passagem_suspeita", "compasso": p.get("comp"), "tempo": p.get("tempo"),
                          "mao": p.get("mao"), "esperada": p.get("nota"), "valor": p.get("atraso_ms"),
                          "contexto": "passagem do polegar"})
    return {"execucao": e, "notas": notas, "erros": erros}


# ----------------------------------------------------------------- regressão contra o avaliador atual
CAMPOS_REGRESSAO = ["aprovado", "pontuacao", "notas.esperadas", "notas.corretas", "notas.erradas",
                    "notas.faltando", "notas.extras", "tempo.bpm_real", "tempo.desvio_medio_ms",
                    "tempo.desvio_max_ms", "tempo.hesitacoes", "maos.assincronia_media_ms",
                    "dinamica.vel_media", "dinamica.cv_pct"]


def regressao(dados: dict) -> list[tuple[str, object, object]] | None:
    """Reavalia com o avaliador ATUAL e devolve [(campo, gravado, reavaliado)] que divergem.
    None = não reavaliável (respostas, sem exercício/eventos)."""
    if dados.get("tipo") in TIPOS_RESPOSTA or not dados.get("exercicio") or not dados.get("avaliacao"):
        return None
    if not isinstance(dados["avaliacao"].get("notas"), dict):
        return None
    from avaliador import avaliar
    gravados = dados["avaliacao"].get("criterios")
    so = set(gravados) if isinstance(gravados, dict) else None   # critério novo não reprova gravação antiga
    novo = avaliar(dados["exercicio"], dados.get("eventos") or [], dados.get("grade"), so_criterios=so)
    difs = []
    for c in CAMPOS_REGRESSAO:
        a, b = _pegar(dados["avaliacao"], c), _pegar(novo, c)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
            if abs(a - b) > 0.051:
                difs.append((c, a, b))
        elif a != b:
            difs.append((c, a, b))
    return difs


# ----------------------------------------------------------------- backfill / sincronizar
def _arquivos(grav: Path):
    for p in sorted(grav.rglob("*.json")):
        rel = p.relative_to(grav)
        if rel.parts and rel.parts[0] in IGNORAR_PASTAS:
            continue
        yield p


def _inserir(con, tabela, linha: dict):
    cols = ", ".join(linha)
    cur = con.execute(f"INSERT INTO {tabela} ({cols}) VALUES ({', '.join('?' * len(linha))})", list(linha.values()))
    return cur.lastrowid


def _aula_vazia(d: dict) -> bool:
    """Mesma regra de planos.aula_nao_conta / aula.aula_vazia (sem importar aula.py, que puxa o resto do tutor)."""
    if d.get("vazia") or d.get("descartada"):
        return True
    return d.get("estado") == "interrompida" and (d.get("resumo") or {}).get("notas") == 0


def sincronizar(con=None, raiz: Path | None = None, com_regressao=True) -> dict:
    """Backfill incremental e idempotente. Só lê `gravacoes/`."""
    raiz = Path(raiz or RAIZ)
    grav = raiz / "gravacoes"
    fechar = con is None
    con = con or conectar(raiz / "memoria.db")
    rel_de = lambda p: p.relative_to(raiz).as_posix()          # noqa: E731
    vistos = set()
    stats = {"novas": 0, "iguais": 0, "atualizadas": 0, "invalidas": 0, "removidas": 0, "divergencias": 0}
    with con:
        for p in (_arquivos(grav) if grav.exists() else []):
            rel = rel_de(p)
            vistos.add(rel)
            bruto = p.read_bytes()
            h = _hash(bruto)
            ja = None
            for tab in ("execucao", "aula", "sessao"):
                r = con.execute(f"SELECT id, hash FROM {tab} WHERE arquivo=?", (rel,)).fetchone()
                if r:
                    ja = (tab, r["id"], r["hash"])
                    break
            if ja and ja[2] == h:
                stats["iguais"] += 1
                continue
            if ja:
                con.execute(f"DELETE FROM {ja[0]} WHERE id=?", (ja[1],))
                stats["atualizadas"] += 1
            else:
                stats["novas"] += 1
            try:
                dados = json.loads(bruto.decode("utf-8"))
                if not isinstance(dados, dict):
                    raise ValueError("não é um objeto JSON")
            except Exception as x:
                _inserir(con, "execucao", {"arquivo": rel, "hash": h, "valida": 0,
                                           "motivo_invalida": f"JSON corrompido ({type(x).__name__})",
                                           "data": p.parent.name if re.fullmatch(r"\d{4}-\d\d-\d\d", p.parent.name) else None})
                stats["invalidas"] += 1
                continue
            tipo = dados.get("tipo")
            if tipo == "aula" and _aula_vazia(dados):
                # interrompida sem nenhuma nota: o arquivo fica, mas não é aula (nem para ./piano aulas/resumo)
                if ja:                                  # já estava no banco como aula: sai
                    stats["atualizadas"] -= 1
                    stats["removidas"] += 1
                else:
                    stats["novas"] -= 1
                continue
            if tipo == "aula":
                r = dados.get("resumo") or {}
                _inserir(con, "aula", {"arquivo": rel, "hash": h, "data": (dados.get("inicio") or "")[:10] or None,
                                       "inicio": dados.get("inicio"), "fim": dados.get("fim"), "estado": dados.get("estado"),
                                       "duracao_s": dados.get("duracao_s"), "notas": r.get("notas"),
                                       "exercicios": r.get("exercicios")})
                continue
            if tipo in TIPOS_SESSAO:
                v = dados.get("veredito") or dados.get("resumo") or {}
                _inserir(con, "sessao", {"arquivo": rel, "hash": h, "tipo": tipo, "modo": dados.get("modo"),
                                         "plano": dados.get("plano"), "titulo": dados.get("titulo"),
                                         "aula_data": dados.get("aula"), "quando": dados.get("quando"),
                                         "status": dados.get("status"), "aprovado": int(bool(v.get("aprovado"))),
                                         "habilidade": dados.get("habilidade"), "degrau": dados.get("degrau")})
                continue
            x = extrair(dados)
            eid = _inserir(con, "execucao", dict(arquivo=rel, hash=h, **x["execucao"]))
            if not x["execucao"]["valida"]:
                stats["invalidas"] += 1
            for n in x["notas"]:
                _inserir(con, "nota", dict(execucao_id=eid, **n))
            for er in x["erros"]:
                _inserir(con, "erro", dict(execucao_id=eid, **er))
            if com_regressao and x["execucao"]["valida"]:
                try:
                    difs = regressao(dados)
                except Exception as ex_:
                    difs = [("reavaliacao", None, f"erro: {type(ex_).__name__}: {ex_}")]
                for c, a, b in difs or []:
                    _inserir(con, "divergencia", {"execucao_id": eid, "campo": c, "gravado": json.dumps(a),
                                                  "reavaliado": json.dumps(b)})
                    stats["divergencias"] += 1
        # arquivos que sumiram (o aluno apagou): o banco é derivado, acompanha
        for tab in ("execucao", "aula", "sessao"):
            for r in con.execute(f"SELECT id, arquivo FROM {tab}").fetchall():
                if r["arquivo"] not in vistos:
                    con.execute(f"DELETE FROM {tab} WHERE id=?", (r["id"],))
                    stats["removidas"] += 1
        # aulas vazias que entraram no banco antes desta regra (mesmo hash: não passam pelo laço acima)
        stats["removidas"] += con.execute("DELETE FROM aula WHERE estado='interrompida' AND notas=0").rowcount
        _ligar(con, raiz)
    try:
        from resumo_aula import importar_resumos
        importar_resumos(con, raiz)
    except Exception:
        pass                                    # resumos são opcionais; o banco de métricas não depende deles
    stats["total"] = con.execute("SELECT COUNT(*) FROM execucao").fetchone()[0]
    stats["validas"] = con.execute("SELECT COUNT(*) FROM execucao WHERE valida=1").fetchone()[0]
    if fechar:
        con.close()
    return stats


def _ok(c):
    return None if not c else int(bool(c.get("respeitada")))


def motivo_conduta(c) -> str | None:
    """Por que a conduta não foi respeitada (texto curto), ou None."""
    if not c or c.get("respeitada", True):
        return None
    partes = []
    for v in c.get("violacoes") or []:
        if v.get("tipo") == "tocou_antes":
            partes.append(f"tocou {v.get('notas')} nota(s) antes")
        elif v.get("tipo") == "aquecido_antes":
            partes.append(f"aqueceu antes ({v.get('notas')} notas, {v.get('minutos')} min)")
        elif v.get("tipo") == "material_ja_visto":
            partes.append(f"material já visto ({v.get('onde')})")
        else:
            partes.append(str(v.get("tipo")))
    return "; ".join(partes) or "conduta violada"


def _ligar(con, raiz):
    """Execução ↔ plano/etapa/degrau (pela gravação da sessão) e ↔ aula (pelas marcas da aula). Refaz sempre."""
    con.execute("UPDATE execucao SET plano=NULL, etapa=NULL, sessao_id=NULL, aula_id=NULL")
    con.execute("UPDATE execucao SET conduta=NULL, conduta_ok=NULL, conduta_motivo=NULL")
    for s in con.execute("SELECT id, arquivo, plano, habilidade, degrau FROM sessao").fetchall():
        try:
            d = json.loads((raiz / s["arquivo"]).read_text(encoding="utf-8"))
        except Exception:
            continue
        c = d.get("conduta")                         # sem o campo (gravação antiga) = não informado
        con.execute("UPDATE sessao SET conduta=?, conduta_ok=?, conduta_motivo=? WHERE id=?",
                    (c.get("tipo") if c else None, _ok(c), motivo_conduta(c), s["id"]))
        if d.get("etapas"):
            for k, et in enumerate(d["etapas"]):
                for r in et.get("rodadas") or []:
                    if r.get("arquivo"):
                        cr = r.get("conduta") or et.get("conduta")
                        con.execute("UPDATE execucao SET plano=?, etapa=?, sessao_id=?, degrau=COALESCE(?, degrau), "
                                    "habilidade=COALESCE(habilidade, ?), conduta=?, conduta_ok=?, conduta_motivo=? "
                                    "WHERE arquivo=?",
                                    (s["plano"], k + 1, s["id"], et.get("degrau") or s["degrau"],
                                     et.get("habilidade") or s["habilidade"],
                                     cr.get("tipo") if cr else None, _ok(cr), motivo_conduta(cr), r["arquivo"]))
        for r in d.get("rodadas") or []:
            if r.get("arquivo"):
                con.execute("UPDATE execucao SET sessao_id=? WHERE arquivo=? AND sessao_id IS NULL",
                            (s["id"], r["arquivo"]))
    for a in con.execute("SELECT id, arquivo FROM aula").fetchall():
        try:
            d = json.loads((raiz / a["arquivo"]).read_text(encoding="utf-8"))
        except Exception:
            continue
        arqs = {m.get("arquivo") for m in d.get("marcas") or [] if m.get("arquivo")}
        arqs |= set((d.get("resumo") or {}).get("arquivos_exercicios") or [])
        for arq in arqs:
            con.execute("UPDATE execucao SET aula_id=? WHERE arquivo=?", (a["id"], arq))
        # sessões de plano também marcam a aula
        for arq in arqs:
            con.execute("UPDATE execucao SET aula_id=? WHERE aula_id IS NULL AND sessao_id IN "
                        "(SELECT id FROM sessao WHERE arquivo=?)", (a["id"], arq))


def reconstruir(raiz: Path | None = None) -> dict:
    """Apaga o banco (com backup) e refaz tudo das gravações."""
    raiz = Path(raiz or RAIZ)
    db = raiz / "memoria.db"
    b = None
    if db.exists():
        BACKUPS_ = raiz / "backups"
        BACKUPS_.mkdir(exist_ok=True)
        b = BACKUPS_ / f"memoria-{datetime.now():%Y%m%d-%H%M%S-%f}-antes-reconstruir.db"
        shutil.copy2(db, b)
        db.unlink()
    st = sincronizar(raiz=raiz)
    st["backup"] = str(b.relative_to(raiz)) if b else None
    return st


def instantaneo(con) -> dict:
    """Conteúdo do banco sem ids (para comparar reconstruções)."""
    out = {}
    for tab, ordem in (("aula", "arquivo"), ("sessao", "arquivo"), ("execucao", "arquivo")):
        cols = [c[1] for c in con.execute(f"PRAGMA table_info({tab})") if c[1] not in ("id", "sessao_id", "aula_id")]
        out[tab] = [tuple(r) for r in con.execute(f"SELECT {', '.join(cols)} FROM {tab} ORDER BY {ordem}")]
    for tab in ("nota", "erro", "divergencia"):
        cols = [c[1] for c in con.execute(f"PRAGMA table_info({tab})") if c[1] != "execucao_id"]
        out[tab] = sorted(tuple(map(str, r)) for r in con.execute(
            f"SELECT e.arquivo, {', '.join('t.' + c for c in cols)} FROM {tab} t JOIN execucao e ON e.id = t.execucao_id"))
    out["resumo_aula"] = [tuple(r) for r in con.execute("SELECT data, arquivo, tags, texto FROM resumo_aula ORDER BY arquivo")]
    out["ligacoes"] = [tuple(r) for r in con.execute(
        "SELECT e.arquivo, s.arquivo, a.arquivo FROM execucao e LEFT JOIN sessao s ON s.id=e.sessao_id "
        "LEFT JOIN aula a ON a.id=e.aula_id ORDER BY e.arquivo")]
    return out


def relatorio_sincronizacao(con, st: dict) -> str:
    L = [f"Memória: {st['total']} execuções ({st['validas']} válidas) · novas {st['novas']} · "
         f"já estavam {st['iguais']} · atualizadas {st['atualizadas']} · removidas {st['removidas']}"]
    inval = con.execute("SELECT motivo_invalida, COUNT(*) n FROM execucao WHERE valida=0 GROUP BY 1 ORDER BY 2 DESC").fetchall()
    for r in inval:
        L.append(f"  inválidas: {r['n']} — {r['motivo_invalida']}")
    divs = con.execute("SELECT e.arquivo, d.campo, d.gravado, d.reavaliado FROM divergencia d "
                       "JOIN execucao e ON e.id = d.execucao_id ORDER BY e.arquivo").fetchall()
    if divs:
        L.append(f"  ⚠ {len(divs)} divergência(s) entre o veredito gravado e o avaliador atual "
                 "(vale o gravado; nada foi corrigido):")
        L += [f"    {r['arquivo']}: {r['campo']} gravado {r['gravado']} × agora {r['reavaliado']}" for r in divs[:20]]
    else:
        L.append("  Regressão: o avaliador atual reproduz todos os vereditos gravados.")
    return "\n".join(L)
