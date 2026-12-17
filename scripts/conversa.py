"""Conversa professor ↔ aluno pela página (`./piano web`).

O professor escreve com `./piano professor dizer "texto" [--tipo ...]`; a mensagem aparece no painel
"Professor" da página. O aluno responde por 4 teclas graves do piano (padrão: Lá0 = Pronto/Espaço,
Si♭0 = Não entendi, Si0 = Repete/explica de novo, Dó1 = Pausa), pelos botões ou digitando. O professor
recebe as respostas por `./piano professor aguardar` (toda espera também acorda com mensagem do aluno).

Tudo fica num log local, uma linha JSON por mensagem: `gravacoes/AAAA-MM-DD/conversa-HHMM.jsonl`
(HHMM = início da página), e cada mensagem vira uma marca `mensagem` na gravação da aula, se houver.
Tipos do professor: fala · teoria · dica · lembrete (também fica fixo no cartão do exercício) · feedback.
`detalhe` = texto que abre em "ver detalhe"; `pergunta` = espera resposta (Lá0 vira Pronto até responder).
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

TIPOS_PROFESSOR = ("fala", "teoria", "dica", "lembrete", "feedback")
RESPOSTAS = {"pronto": "✅ Pronto", "nao_entendi": "❓ Não entendi", "de_novo": "🔁 Repete / explica de novo",
             "pausa": "⏸ Pausa"}
MAX_TEXTO = 4000
MAX_MSGS = 500


class Conversa:
    def __init__(self, grav, marcar=None, avisar=None):
        """`grav` = pasta gravacoes/ ou função que a devolve (None = não grava log); `marcar(tipo, **info)` = marca na aula;
        `avisar(msg)` = chamado a cada mensagem do aluno (vira evento para o professor)."""
        self.grav = grav
        self.marcar = marcar
        self.avisar = avisar
        self.cond = threading.Condition()
        self.seq = 0
        self.msgs: list[dict] = []
        self.lembretes: list[dict] = []          # lembretes fixos no cartão do exercício (até o próximo abrir)
        self.pendente: int | None = None         # id da última pergunta ainda sem resposta
        self.inicio = datetime.now()
        self.arquivo: Path | None = None

    # ---------------------------------------------------------------- log
    def _log(self, m: dict):
        grav = self.grav() if callable(self.grav) else self.grav
        if grav is None:
            return
        if self.arquivo is None:
            pasta = Path(grav) / self.inicio.strftime("%Y-%m-%d")
            pasta.mkdir(parents=True, exist_ok=True)
            self.arquivo = pasta / f"conversa-{self.inicio:%H%M}.jsonl"
        with open(self.arquivo, "a", encoding="utf-8") as f:
            f.write(json.dumps({k: v for k, v in m.items() if k != "seq"}, ensure_ascii=False) + "\n")

    def _nova(self, m: dict) -> dict:
        with self.cond:
            self.seq += 1
            m = {"id": self.seq, "seq": self.seq, "quando": datetime.now().isoformat(timespec="seconds"), **m}
            self.msgs = (self.msgs + [m])[-MAX_MSGS:]
            self.cond.notify_all()
        try:
            self._log(m)
        except OSError:
            pass
        if self.marcar:
            try:
                self.marcar("mensagem", de=m["de"], rotulo=m["tipo"], texto=m["texto"][:300])
            except Exception:
                pass
        return m

    # ---------------------------------------------------------------- professor
    def professor(self, texto: str, tipo: str = "fala", detalhe: str | None = None, pergunta: bool = False) -> dict:
        texto = str(texto or "").strip()
        if not texto:
            raise ValueError("mensagem vazia")
        if tipo not in TIPOS_PROFESSOR:
            raise ValueError(f"tipo '{tipo}' desconhecido (use {', '.join(TIPOS_PROFESSOR)})")
        m = {"de": "professor", "tipo": tipo, "texto": texto[:MAX_TEXTO]}
        if detalhe:
            m["detalhe"] = str(detalhe)[:MAX_TEXTO * 3]
        if pergunta:
            m["pergunta"] = True
        m = self._nova(m)
        with self.cond:
            if tipo == "lembrete":
                self.lembretes = (self.lembretes + [{"id": m["id"], "texto": m["texto"]}])[-4:]
            if pergunta:
                self.pendente = m["id"]
        return m

    def limpar_lembretes(self):
        with self.cond:
            self.lembretes = []
            self.seq += 1                     # a página vê a mudança no próximo long-poll
            self.cond.notify_all()

    # ---------------------------------------------------------------- aluno
    def aluno(self, resposta: str | None = None, texto: str | None = None, via: str = "botao") -> dict:
        texto = str(texto or "").strip()
        if resposta and resposta not in RESPOSTAS:
            raise ValueError(f"resposta '{resposta}' desconhecida (use {', '.join(RESPOSTAS)})")
        if not resposta and not texto:
            raise ValueError("mensagem vazia")
        if via not in ("tecla", "botao", "texto"):
            via = "botao"
        m = {"de": "aluno", "tipo": "resposta" if resposta else "texto",
             "texto": RESPOSTAS[resposta] if resposta and not texto else texto[:MAX_TEXTO], "via": via}
        if resposta:
            m["resposta"] = resposta
        with self.cond:
            if self.pendente is not None:
                m["responde_a"] = self.pendente
                self.pendente = None
        m = self._nova(m)
        if self.avisar:
            try:
                self.avisar(m)
            except Exception:
                pass
        return m

    # ---------------------------------------------------------------- leitura
    def estado(self, desde: int = 0) -> dict:
        with self.cond:
            return {"seq": self.seq, "mensagens": [m for m in self.msgs if m["seq"] > desde],
                    "lembretes": list(self.lembretes), "pendente": self.pendente,
                    "arquivo": str(self.arquivo) if self.arquivo else None}

    def esperar(self, desde: int, espera: float) -> dict:
        """Long-poll da página: volta quando houver algo depois de `desde` (ou o tempo acabar)."""
        with self.cond:
            self.cond.wait_for(lambda: self.seq > desde, timeout=max(0.0, min(espera, 25.0)))
        return self.estado(desde)


def ler_log(arq: Path) -> list[dict]:
    out = []
    for linha in Path(arq).read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(linha))
        except json.JSONDecodeError:
            continue
    return out


def texto_mensagem(m: dict) -> str:
    """Uma mensagem como linha de terminal (o que o professor lê no `aguardar`)."""
    hora = (m.get("quando") or "")[11:16]
    quem = "Aluno" if m.get("de") == "aluno" else f"Professor ({m.get('tipo')})"
    via = {"tecla": " pela tecla do piano", "botao": " pelo botão", "texto": " digitando"}.get(m.get("via"), "")
    return f"{hora} {quem}{via}: {m.get('texto')}"


def logs_do_dia(grav: Path, dia: str) -> list[Path]:
    return sorted((grav / dia).glob("conversa-*.jsonl")) if (grav / dia).is_dir() else []
