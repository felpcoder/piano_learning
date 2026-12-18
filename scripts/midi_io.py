# -*- coding: utf-8 -*-
"""Entrada/saída MIDI, metrônomo e leitura de teclado (stdin) — roda no Python do WINDOWS.

- Entrada: python-rtmidi (callback com carimbo de tempo time.perf_counter()).
- Metrônomo: 'som' (winsound, alto-falante do PC), 'piano' (nota de percussão enviada ao
  piano pela porta MIDI de saída — útil com fone no piano), 'visual' (só na tela) ou 'nenhum'.
"""
from __future__ import annotations

import math
import os
import queue
import struct
import sys
import tempfile
import threading
import time
import wave

# ----------------------------------------------------------------- stdin (um único leitor)
_fila_stdin: "queue.Queue[str | None]" = queue.Queue()
_leitor = None
_eof = False


def _ler_stdin():
    while True:
        try:
            linha = sys.stdin.readline()
        except Exception:
            linha = ""
        if linha == "":
            _fila_stdin.put(None)
            return
        _fila_stdin.put(linha.rstrip("\r\n"))


def _garantir_leitor():
    global _leitor
    if _leitor is None:
        _leitor = threading.Thread(target=_ler_stdin, daemon=True)
        _leitor.start()


def ler_linha(prompt: str = "", timeout: float | None = None) -> str | None:
    """Lê uma linha do teclado. None = sem teclado (stdin fechado) ou tempo esgotado."""
    global _eof
    _garantir_leitor()
    if prompt:
        print(prompt, end="", flush=True)
    if _eof:
        print()
        return None
    try:
        v = _fila_stdin.get(timeout=timeout)
    except queue.Empty:
        return None
    if v is None:
        _eof = True
        print()
    return v


def enter_pressionado() -> bool:
    """Não bloqueia: True se o usuário apertou Enter desde a última checagem."""
    global _eof
    _garantir_leitor()
    try:
        while True:
            v = _fila_stdin.get_nowait()
            if v is None:
                _eof = True
                return False
            return True
    except queue.Empty:
        return False


# ----------------------------------------------------------------- tecla de comando (uma tecla do piano = Enter/Espaço)
# Padrão: a mais grave do piano (Lá0 = MIDI 21); "tecla_comando" em config.json troca (null desliga).
# Ela não entra no exercício nem na gravação da aula: no terminal vale Enter; na página vale Espaço.
TECLA_COMANDO_PADRAO = 21
TECLA_COMANDO: int | None = TECLA_COMANDO_PADRAO
COMANDO_E_ENTER = True        # processo de terminal: a tecla vira Enter. O servidor da página desliga (lá é Espaço).


def configurar_tecla_comando(cfg: dict | None):
    global TECLA_COMANDO
    v = (cfg or {}).get("tecla_comando", TECLA_COMANDO_PADRAO)
    TECLA_COMANDO = None if v in (None, False, "") else int(v)
    return TECLA_COMANDO


def eh_comando(ev: dict) -> bool:
    if ev.get("comando"):
        return True
    return (TECLA_COMANDO is not None and ev.get("tipo") in ("on", "off") and ev.get("canal") != 9
            and ev.get("nota") == TECLA_COMANDO)


# Teclas de resposta ao professor (só no servidor da página; nos comandos de terminal são notas comuns).
# Padrão: as 3 logo acima do Lá0 — Si♭0 = não entendi, Si0 = repete/explica de novo, Dó1 = pausa.
# "teclas_resposta" em config.json: {"22": "nao_entendi", ...} troca; null desliga. Não entram no exercício
# nem na gravação da aula; o servidor desliga sozinho quando a partitura na tela usa uma delas.
TECLAS_RESPOSTA_PADRAO = {22: "nao_entendi", 23: "de_novo", 24: "pausa"}
TECLAS_RESPOSTA: dict[int, str] = {}
respostas_ativas = lambda: True             # o servidor da página troca (partitura que usa as teclas = desligadas)


def configurar_teclas_resposta(cfg: dict | None) -> dict[int, str]:
    global TECLAS_RESPOSTA
    v = (cfg or {}).get("teclas_resposta", TECLAS_RESPOSTA_PADRAO)
    TECLAS_RESPOSTA = {} if not v else {int(k): str(n) for k, n in v.items()}
    if TECLA_COMANDO is not None:
        TECLAS_RESPOSTA.pop(TECLA_COMANDO, None)
    return TECLAS_RESPOSTA


def resposta_de(ev: dict) -> str | None:
    if "resposta" in ev:
        return ev["resposta"]
    if (not TECLAS_RESPOSTA or ev.get("tipo") not in ("on", "off") or ev.get("canal") == 9
            or ev.get("nota") not in TECLAS_RESPOSTA):
        return None
    try:
        if not respostas_ativas():
            return None
    except Exception:
        pass
    return TECLAS_RESPOSTA[ev["nota"]]


def apertar_enter():
    """A tecla de comando foi tocada: vale um Enter para quem está esperando o teclado."""
    if COMANDO_E_ENTER:
        _fila_stdin.put("")


def limpar_stdin():
    try:
        while True:
            v = _fila_stdin.get_nowait()
            if v is None:
                global _eof
                _eof = True
    except queue.Empty:
        pass


# ----------------------------------------------------------------- portas
def _rtmidi():
    try:
        import rtmidi  # type: ignore
    except ImportError:
        sys.exit("python-rtmidi não está disponível neste Python. Use ./piano (que chama o Python do Anaconda no Windows).")
    return rtmidi


def listar_portas():
    rt = _rtmidi()
    mi, mo = rt.MidiIn(), rt.MidiOut()
    try:
        return mi.get_ports(), mo.get_ports()
    finally:
        del mi, mo


def escolher_porta(nomes: list[str], preferida: str | None) -> int | None:
    if preferida:
        for i, n in enumerate(nomes):
            if preferida.lower() in n.lower():
                return i
    for i, n in enumerate(nomes):
        if "microsoft" not in n.lower() and "wavetable" not in n.lower():
            return i
    return None


class SemPiano(RuntimeError):
    pass


class BaseEntrada:
    """O que toda entrada faz: guarda eventos {t, tipo, nota, vel, canal, cc, valor} (t em s desde self.t0),
    põe as notas numa fila e avisa os `ouvintes` (fn(ev, perf_absoluto)) — é assim que o servidor da página
    alimenta a gravação da aula e os comandos de terminal que usam o piano através dele.
    Subclasses: Entrada (piano de verdade), EntradaSimulada (web.py), EntradaRemota (aula.py)."""

    nome = "?"

    def _iniciar_base(self):
        self.t0 = time.perf_counter()
        self.eventos: list[dict] = []
        self.fila: "queue.Queue[dict]" = queue.Queue()
        self._lock = threading.Lock()
        self.ouvintes: list = []

    def _registrar(self, ev: dict, perf: float | None = None):
        r = resposta_de(ev)
        if r:                                    # tecla de resposta ao professor (página): não é nota
            ev = dict(ev, resposta=r)
        elif eh_comando(ev):                     # tecla de comando: Enter (terminal) / Espaço (página), não é nota
            ev = dict(ev, comando=True)
            if ev["tipo"] == "on":
                apertar_enter()
        else:
            with self._lock:
                self.eventos.append(ev)
            self.fila.put(ev)
        for fn in list(self.ouvintes):
            try:
                fn(ev, self.t0 + ev["t"] if perf is None else perf)
            except Exception:
                pass

    def agora(self) -> float:
        return time.perf_counter() - self.t0

    def zerar(self):
        with self._lock:
            self.eventos = []
        self.limpar_fila()

    def limpar_fila(self):
        try:
            while True:
                self.fila.get_nowait()
        except queue.Empty:
            pass

    def copiar_eventos(self) -> list[dict]:
        with self._lock:
            return [dict(e, t=round(e["t"], 5)) for e in self.eventos]

    def n_ataques(self) -> int:
        with self._lock:
            return sum(1 for e in self.eventos if e["tipo"] == "on" and e.get("canal") != 9)

    def ultimo_ataque(self) -> float | None:
        with self._lock:
            for e in reversed(self.eventos):
                if e["tipo"] == "on" and e.get("canal") != 9:
                    return e["t"]
        return None

    def proxima_nota(self, timeout: float | None = None) -> dict | None:
        fim = None if timeout is None else time.perf_counter() + timeout
        while True:
            resta = None if fim is None else max(0.0, fim - time.perf_counter())
            if resta is not None and resta <= 0:
                return None
            try:
                ev = self.fila.get(timeout=min(0.1, resta) if resta is not None else 0.1)
            except queue.Empty:
                if enter_pressionado():
                    return {"tipo": "enter"}
                continue
            if ev["tipo"] == "on" and ev.get("canal") != 9:
                return ev

    def fechar(self):
        pass


def evento_midi(msg, t: float) -> dict | None:
    """Mensagem MIDI crua → evento do tutor (None se não interessa)."""
    if not msg:
        return None
    st, ch = msg[0] & 0xF0, msg[0] & 0x0F
    if st == 0x90 and len(msg) >= 3 and msg[2] > 0:
        return {"t": t, "tipo": "on", "nota": msg[1], "vel": msg[2], "canal": ch}
    if st == 0x80 or (st == 0x90 and len(msg) >= 3 and msg[2] == 0):
        return {"t": t, "tipo": "off", "nota": msg[1], "vel": 0, "canal": ch}
    if st == 0xB0 and len(msg) >= 3:
        return {"t": t, "tipo": "cc", "cc": msg[1], "valor": msg[2], "canal": ch}
    return None


class Entrada(BaseEntrada):
    """Abre a porta de entrada do piano (no Windows, um processo de cada vez)."""

    def __init__(self, preferida: str | None = None):
        rt = _rtmidi()
        self.mi = rt.MidiIn()
        portas = self.mi.get_ports()
        idx = escolher_porta(portas, preferida)
        if idx is None:
            raise SemPiano("Nenhuma porta MIDI de entrada encontrada. O piano está ligado e conectado pelo USB?")
        self.nome = portas[idx]
        self.mi.ignore_types(sysex=True, timing=True, active_sense=True)
        try:
            self.mi.open_port(idx)
        except Exception as e:  # porta ocupada por outro programa
            raise SemPiano(f"Não consegui abrir '{self.nome}' ({e}). Feche outros programas que usam o piano "
                           "(DAW, apps, ou outra janela de ./piano).")
        self._iniciar_base()
        self.mi.set_callback(self._cb)

    def _cb(self, msg_delta, data=None):
        perf = time.perf_counter()
        msg, _ = msg_delta
        ev = evento_midi(msg, perf - self.t0)
        if ev:
            self._registrar(ev, perf)

    def fechar(self):
        try:
            self.mi.cancel_callback()
            self.mi.close_port()
        except Exception:
            pass


class Saida:
    def __init__(self, preferida: str | None = None):
        rt = _rtmidi()
        self.mo = rt.MidiOut()
        portas = self.mo.get_ports()
        idx = escolher_porta(portas, preferida)
        if idx is None:
            raise SemPiano("Nenhuma porta MIDI de saída (para o piano) encontrada.")
        self.nome = portas[idx]
        self.mo.open_port(idx)

    def nota(self, p: int, vel: int = 90, canal: int = 0):
        self.mo.send_message([0x90 | canal, p, vel])

    def soltar(self, p: int, canal: int = 0):
        self.mo.send_message([0x80 | canal, p, 0])

    def fechar(self):
        try:
            self.mo.close_port()
        except Exception:
            pass


# ----------------------------------------------------------------- sons do PC
def _gerar_wav(caminho: str, freq: float, ms: int = 35, vol: float = 0.8):
    taxa = 44100
    n = int(taxa * ms / 1000)
    with wave.open(caminho, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        quadros = bytearray()
        for i in range(n):
            env = math.exp(-i / (n / 5))
            quadros += struct.pack("<h", int(32767 * vol * env * math.sin(2 * math.pi * freq * i / taxa)))
        w.writeframes(bytes(quadros))


class SomPC:
    def __init__(self):
        import winsound  # noqa: F401  (só existe no Windows)
        self.ws = winsound
        pasta = tempfile.gettempdir()
        self.arquivos = {}
        for nome, f in (("forte", 1760), ("fraco", 1175), ("toc", 660)):
            c = os.path.join(pasta, f"tutor_piano_{nome}.wav")
            if not os.path.exists(c):
                _gerar_wav(c, f)
            self.arquivos[nome] = c

    def tocar(self, nome: str):
        self.ws.PlaySound(self.arquivos[nome], self.ws.SND_FILENAME | self.ws.SND_ASYNC | self.ws.SND_NODEFAULT)


class Clique:
    """Fonte do clique: 'som', 'piano', 'visual' ou 'nenhum'."""

    def __init__(self, modo: str, porta_saida: str | None = None):
        self.modo, self.som, self.saida = modo, None, None
        if modo == "som":
            try:
                self.som = SomPC()
            except Exception as e:
                print(f"(sem som no PC: {e}; usando clique visual)")
                self.modo = "visual"
        elif modo == "piano":
            try:
                self.saida = Saida(porta_saida)
            except Exception as e:
                print(f"(não consegui abrir a saída MIDI do piano: {e}; usando som do PC)")
                self.modo = "som"
                self.som = SomPC()

    def bater(self, forte: bool):
        if self.modo == "som" and self.som:
            self.som.tocar("forte" if forte else "fraco")
        elif self.modo == "piano" and self.saida:
            p = 76 if forte else 77            # GM: wood block agudo/grave (canal 10)
            self.saida.nota(p, 110 if forte else 80, canal=9)
            self.saida.soltar(p, canal=9)

    def toc(self, p: int = 72):
        """Som da 'chamada' no modo eco."""
        if self.saida:
            self.saida.nota(p, 85)
            threading.Timer(0.12, lambda: self.saida.soltar(p)).start()
        elif self.som:
            self.som.tocar("toc")

    def fechar(self):
        if self.saida:
            self.saida.fechar()


# ----------------------------------------------------------------- agenda (metrônomo)
class Agenda(threading.Thread):
    """Executa ações em instantes absolutos de time.perf_counter() com precisão de ~1 ms.

    Dorme até MARGEM_S antes de cada ação e cobre o resto com sleep(0) (sem dormir de verdade). A margem
    depende do sistema porque o sleep acorda atrasado de jeitos diferentes (medido em 2026-12-17):
    - Windows (onde o piano, a página e a aula rodam): o sleep acorda em < 0,1 ms → 2 ms bastam (pior atraso
      0,01 ms); margem maior só gastaria CPU (5 ms já custava ~6%).
    - Linux/WSL (testes e --simular): o sleep às vezes acorda 5–16 ms atrasado → com 2 ms a reprodução saía
      até 13 ms fora (o teste de ±5 ms falhava em ~metade das vezes); com 20 ms, pior atraso 0,4 ms."""

    MARGEM_S = 0.002 if sys.platform == "win32" else 0.020

    def __init__(self, acoes):
        super().__init__(daemon=True)
        self.acoes = sorted(acoes, key=lambda a: a[0])
        self.parar_evt = threading.Event()
        self.executadas: list[float] = []

    def run(self):
        for t, fn in self.acoes:
            while True:
                if self.parar_evt.is_set():
                    return
                falta = t - time.perf_counter()
                if falta <= 0:
                    break
                time.sleep(falta - self.MARGEM_S if falta > 2 * self.MARGEM_S else 0)
            fn()
            self.executadas.append(time.perf_counter())

    def parar(self):
        self.parar_evt.set()


def desenhar_batida(k_no_compasso: int, por_compasso: int, rotulo: str = "") -> str:
    marcas = " ".join("●" if i == k_no_compasso else "○" for i in range(por_compasso))
    return f"\r   {marcas}   {rotulo}          "
