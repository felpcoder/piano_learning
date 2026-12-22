# -*- coding: utf-8 -*-
"""Resumo automático da aula (10–15 linhas, com tags) — gerado no `./piano aula encerrar` (pós-aula, WSL).

Fontes, e só elas: as métricas da memória (gravações da aula) e o `historico/AAAA-MM-DD.md` (o que foi dito
na aula, escrito no fechamento). Cada linha diz de onde veio: [métrica], [dito na aula] ou (inferência).
Tags: #micro #macro #dificuldade #saturou #avancou. O resumo NÃO decide avanço nem saturação: #saturou e
#avancou só aparecem quando o histórico da aula diz isso.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from consultas import MIN_AMOSTRAS, NOME_ERRO
from arquivos import gravar_texto

MAX_LINHAS = 15


def secoes_md(texto: str) -> dict[str, str]:
    """{título da seção: corpo} de um markdown (## e ###)."""
    out, atual, corpo = {}, "_topo", []
    for ln in texto.splitlines():
        m = re.match(r"^#{2,3}\s+(.*)", ln)
        if m:
            out[atual] = "\n".join(corpo).strip()
            atual, corpo = m.group(1).strip(), []
        else:
            corpo.append(ln)
    out[atual] = "\n".join(corpo).strip()
    return out


def linhas_logicas(texto: str) -> list[str]:
    """Um item por linha: o texto quebrado em várias linhas (recuadas) volta para o "- " dele; citações (>) saem."""
    out = []
    for ln in texto.splitlines():
        if ln.lstrip().startswith(">"):
            continue
        if out and re.match(r"^\s+[^\s\-*]", ln) and re.match(r"^\s*[-*]\s", out[-1]):
            out[-1] += " " + ln.strip()
        else:
            out.append(ln)
    return out


def _do_historico(raiz: Path, data: str) -> dict:
    """O que foi dito na aula (historico/AAAA-MM-DD.md), sem interpretar: linhas preenchidas das seções."""
    f = raiz / "historico" / f"{data}.md"
    if not f.exists():
        return {}
    sec = secoes_md(f.read_text(encoding="utf-8"))
    modelo = raiz / "historico" / "_modelo.md"
    if not modelo.exists():
        modelo = Path(__file__).resolve().parent.parent / "historico" / "_modelo.md"
    sec_modelo = secoes_md(modelo.read_text(encoding="utf-8")) if modelo.exists() else {}
    achado = {}

    def valor(secoes, secao, rotulo):
        # "- **Rótulo** (dica, pode ter ':'): valor" · "- **Rótulo:** valor" · "- Rótulo: valor"
        for ln in linhas_logicas(secoes.get(secao) or ""):
            m = re.match(rf"^\s*-\s*\**\s*{re.escape(rotulo)}(?:\([^)]*\)|[^:(])*:\s*(.*)$", ln, re.I)
            if m:
                return m.group(1).replace("**", "").strip()
        return None

    def bullet(secao, rotulo):
        v = valor(sec, secao, rotulo)
        if not v or "..." in v or v == valor(sec_modelo, secao, rotulo):     # vazio ou texto do modelo
            return None
        return v

    achado["micro"] = bullet("Objetivos", "Micro")
    achado["macro"] = bullet("Objetivos", "Macro")
    achado["ritmo"] = bullet("Objetivos", "Ritmo na ementa")
    achado["prioridade"] = bullet("Observações do professor", "Prioridade 1")
    achado["decisoes"] = bullet("Observações do professor", "Decisões")
    todas = [ln.strip(" -*").replace("**", "") for ln in linhas_logicas(f.read_text(encoding="utf-8"))]
    achado["saturou"] = next((ln for ln in todas if re.search(r"\bsatur", ln, re.I)
                              and "escada de saturação" not in ln.lower()), None)
    achado["avancou"] = next((ln for ln in todas if re.search(r"\bavan[cç]", ln, re.I)
                              and "avançar antes do calendário" not in ln.lower()), None)
    achado["arquivo"] = f"historico/{data}.md"
    return achado


def _melhor(rs):
    """A melhor tentativa: aprovadas primeiro; depois ♩ mais alto, menor desvio, maior acerto."""
    ap = [r for r in rs if r["aprovado"]]
    return max(ap or rs, key=lambda r: ((r["bpm_alvo"] or 0),
                                        -(1e9 if r["desvio_medio_ms"] is None else r["desvio_medio_ms"]),
                                        r["acerto_pct"] or 0))


def _melhor_anterior(con, ex, hab, data):
    """Melhor tentativa da última aula antes de `data` com o mesmo exercício e a mesma habilidade (sem = sem)."""
    onde = "valida=1 AND COALESCE(exercicio, exercicio_titulo)=? AND habilidade IS ? AND data < ?"
    ult = con.execute(f"SELECT MAX(data) FROM execucao WHERE {onde}", (ex, hab, data)).fetchone()[0]
    if not ult:
        return None
    return _melhor(con.execute(f"SELECT * FROM execucao WHERE {onde} AND data=?", (ex, hab, data, ult)).fetchall())


def gerar(con, raiz: Path, aula_arquivo: str | None = None, data: str | None = None) -> dict:
    raiz = Path(raiz)
    aula = None
    if aula_arquivo:
        aula = con.execute("SELECT * FROM aula WHERE arquivo=?", (aula_arquivo,)).fetchone()
    elif not data:
        aula = con.execute("SELECT * FROM aula ORDER BY inicio DESC LIMIT 1").fetchone()
    if aula:
        data = aula["data"]
        rows = con.execute("SELECT * FROM execucao WHERE aula_id=? ORDER BY quando", (aula["id"],)).fetchall()
    else:
        if not data:
            raise ValueError("nenhuma aula gravada para resumir")
        rows = con.execute("SELECT * FROM execucao WHERE data=? ORDER BY quando", (data,)).fetchall()
    validas = [r for r in rows if r["valida"]]
    inval = [r for r in rows if not r["valida"]]
    hist = _do_historico(raiz, data)
    L, tags = [], set()

    # 1. cabeçalho
    dur = f"{round(aula['duracao_s'] / 60)} min gravados · " if aula and aula["duracao_s"] else ""
    L.append(f"- [métrica] {dur}{len(validas)} execuções válidas ({sum(1 for r in validas if r['aprovado'])} aprovadas)"
             + (f" · {len(inval)} inválida(s), fora das estatísticas" if inval else ""))
    # 2. por exercício, habilidade e degrau (aula 2: o pulso interno RIT-00 do terminal e o RIT-01 da página têm o
    #    mesmo título; o D5 a frio e o D1 da mesma escala saíam juntos, rotulados "D5")
    por_ex = defaultdict(list)
    for r in validas:
        por_ex[(r["exercicio"] or r["exercicio_titulo"], r["habilidade"], r["degrau"])].append(r)
    blocos = []                                      # linhas de cada exercício, do mais praticado ao menos
    for (ex, hab, deg), rs in sorted(por_ex.items(), key=lambda kv: -len(kv[1]))[:5]:
        ap = [r for r in rs if r["aprovado"]]
        partes = [f"{len(rs)} tentativa(s), {len(ap)} aprovada(s)"]
        melhor = _melhor(rs)
        if melhor["bpm_alvo"]:
            partes.append(f"melhor ♩={melhor['bpm_alvo']:g}")
        if melhor["desvio_medio_ms"] is not None:
            partes.append(f"desvio {melhor['desvio_medio_ms']:g} ms")
        if melhor["acerto_pct"] is not None:
            partes.append(f"acerto {melhor['acerto_pct']:g}%")
        if melhor["assincronia_ms"] is not None:
            partes.append(f"assincronia {melhor['assincronia_ms']:g} ms")
        rot = f" ({hab}{' · ' + deg if deg else ''})" if hab else (f" ({deg})" if deg else "")
        tag = " #micro" if hab else ""
        tags |= {"micro"} if hab else set()
        blocos.append([f"- [métrica] {ex}{rot}: " + ", ".join(partes) + tag])
        # comparação com a aula anterior (fato, não juízo): melhor × melhor, mesmo exercício e mesma habilidade
        ant = _melhor_anterior(con, ex, hab, data)
        if ant and ant["desvio_medio_ms"] is not None and melhor["desvio_medio_ms"] is not None:
            blocos[-1].append(
                f"  - [métrica] vs {ant['data']} (melhor de cada aula): desvio {ant['desvio_medio_ms']:g} → "
                f"{melhor['desvio_medio_ms']:g} ms"
                + (f", ♩ {ant['bpm_alvo']:g} → {melhor['bpm_alvo']:g}" if ant["bpm_alvo"] and melhor["bpm_alvo"] else ""))
    # 2b. conduta (conduta-exercicios.md): a frio / primeira vista respeitados? (selo à parte do veredito)
    medidas = []                                     # conduta e dificuldades
    ids_c = [r["id"] for r in validas]
    try:
        cond = con.execute("SELECT DISTINCT s.titulo, s.plano, s.conduta, s.conduta_ok, s.conduta_motivo FROM sessao s "
                           "JOIN execucao x ON x.sessao_id = s.id WHERE s.conduta IS NOT NULL AND s.conduta != 'ensino' "
                           f"AND x.id IN ({','.join('?' * len(ids_c)) or 'NULL'})", ids_c).fetchall()
    except Exception:
        cond = []
    for c in cond[:3]:
        nome = c["conduta"].replace("_", " ")
        medidas.append(f"- [métrica] conduta {nome} — {c['titulo'] or c['plano']}: "
                 + ("respeitada ✓" if c["conduta_ok"] else f"✗ {c['conduta_motivo']}"
                    + (" → não conta como D5" if c["conduta"] == "a_frio" else "")))
    # 3. dificuldades (onde os erros se repetem nesta aula)
    ids = [r["id"] for r in validas]
    if ids:
        q = ",".join("?" * len(ids))
        cont = Counter()
        exemplos = {}
        for e in con.execute(f"SELECT e.*, x.exercicio FROM erro e JOIN execucao x ON x.id=e.execucao_id "
                             f"WHERE e.execucao_id IN ({q}) AND e.tipo IN ('errada','faltou','hesitacao','tempo_fora',"
                             f"'passagem_suspeita','resposta')", ids):
            k = (e["exercicio"], e["tipo"], e["compasso"], e["mao"])
            cont[k] += 1
            exemplos[k] = e
        for (ex, tipo, comp, mao), n in cont.most_common(3):
            if n < 2:
                break
            lugar = f"c.{comp} " if comp else ""
            medidas.append(f"- [métrica] {NOME_ERRO.get(tipo, tipo)}: {lugar}{mao or ''} em {ex} ({n}×) #dificuldade".replace("  ", " "))
            tags.add("dificuldade")
    # 4. o que foi dito na aula (tem lugar garantido: quem sai quando não cabe são as métricas)
    dito = []
    if hist.get("micro"):
        dito.append(f"- [dito na aula] micro: {hist['micro']} #micro")
        tags.add("micro")
    if hist.get("macro"):
        dito.append(f"- [dito na aula] macro: {hist['macro']} #macro")
        tags.add("macro")
    else:
        dito.append("- macro: não registrado no histórico da aula")
    if hist.get("prioridade"):
        dito.append(f"- [dito na aula] prioridade: {hist['prioridade']} #dificuldade")
        tags.add("dificuldade")
    if hist.get("saturou"):
        dito.append(f"- [dito na aula] {hist['saturou']} #saturou")
        tags.add("saturou")
    if hist.get("avancou"):
        dito.append(f"- [dito na aula] {hist['avancou']} #avancou")
        tags.add("avancou")
    if hist.get("decisoes"):
        dito.append(f"- [dito na aula] decisões: {hist['decisoes']}")
    # 5. inferências (marcadas): plano aprovado em D4 é candidato a teste a frio — quem decide é o professor
    for s in con.execute("SELECT DISTINCT s.plano, s.degrau, s.aprovado, s.habilidade FROM sessao s JOIN execucao x "
                         f"ON x.sessao_id = s.id WHERE x.id IN ({','.join('?' * len(ids)) or 'NULL'})", ids):
        if s["aprovado"] and s["degrau"] == "D4":
            dito.append(f"- (inferência) {s['habilidade'] or s['plano']}: D4 aprovado hoje → candidato a teste a frio (D5) "
                     "na próxima aula; decisão do professor")
    if not hist:
        dito.append("- histórico da aula ainda não escrito: o resumo traz só métricas")
    if len(validas) < MIN_AMOSTRAS:
        dito.append(f"- dados insuficientes para tendência (menos de {MIN_AMOSTRAS} execuções válidas)")
    # cabe em MAX_LINHAS: saem primeiro os exercícios menos praticados, depois as últimas medidas
    while len(blocos) > 2 and len(L) + sum(map(len, blocos)) + len(medidas) + len(dito) > MAX_LINHAS:
        blocos.pop()
    L += [ln for b in blocos for ln in b]
    L += medidas[:max(0, MAX_LINHAS - len(L) - len(dito))] + dito
    hora = (aula["inicio"] or "")[11:16].replace(":", "") if aula else datetime.now().strftime("%H%M")
    cab = [f"# Resumo da aula de {data}" + (f" ({Path(aula['arquivo']).stem})" if aula else ""),
           "",
           "Gerado automaticamente no encerramento. Fontes: [métrica] = gravações (avaliador); "
           f"[dito na aula] = {hist.get('arquivo') or 'historico/' + data + '.md'}; (inferência) = conclusão não medida. "
           "Não decide avanço nem saturação.",
           "",
           "Tags: " + (" ".join(f"#{t}" for t in sorted(tags)) or "—"),
           ""]
    return {"data": data, "aula_arquivo": aula["arquivo"] if aula else None, "hora": hora,
            "linhas": L, "tags": sorted(tags), "texto": "\n".join(cab + L) + "\n"}


def salvar(con, raiz: Path, r: dict) -> Path:
    pasta = Path(raiz) / "historico" / "resumos"
    pasta.mkdir(parents=True, exist_ok=True)
    f = pasta / f"{r['data']}-{r['hora']}.md"
    gravar_texto(f, r["texto"])
    importar_resumos(con, raiz)
    return f


def importar_resumos(con, raiz: Path):
    """Tabela resumo_aula = espelho de historico/resumos/*.md (derivada: reconstruível)."""
    pasta = Path(raiz) / "historico" / "resumos"
    with con:
        con.execute("DELETE FROM resumo_aula")
        for f in sorted(pasta.glob("*.md")) if pasta.exists() else []:
            txt = f.read_text(encoding="utf-8")
            m = re.search(r"^Tags: (.*)$", txt, re.M)
            con.execute("INSERT INTO resumo_aula (data, arquivo, tags, texto) VALUES (?, ?, ?, ?)",
                        (f.stem[:10], f.relative_to(raiz).as_posix(), m.group(1).strip() if m else "", txt))
