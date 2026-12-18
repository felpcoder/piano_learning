# -*- coding: utf-8 -*-
"""Roda no Python do WINDOWS (o ./verificar.sh chama): os testes rodam no python3 do WSL, mas o piano, a página e
a gravação da aula rodam no Anaconda do Windows — outra versão do Python, com mido/python-rtmidi. Confere que todo
scripts/*.py compila nessa versão e que os módulos usados lá importam. Não abre porta MIDI nem grava nada."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

# o que o atalho ./piano manda para o Windows (portas … professor) e o que a página importa ao longo da aula
NO_WINDOWS = ["piano", "aula", "web", "midi_io", "planos", "conversa", "aulas_vista", "comparar", "teoria_quiz",
              "exercicios", "musicas", "simular", "arquivos"]
DO_WINDOWS = ["mido", "rtmidi", "winsound"]


def main():
    erros = []
    arquivos = sorted(AQUI.glob("*.py"))
    for f in arquivos:
        try:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")
        except SyntaxError as e:
            erros.append(f"{f.name}:{e.lineno}: não compila: {e.msg}")
    for m in NO_WINDOWS + DO_WINDOWS:
        try:
            importlib.import_module(m)
        except Exception as e:
            erros.append(f"import {m}: {type(e).__name__}: {e}")
    v = sys.version.split()[0]
    if erros:
        print(f"✗ Python do Windows {v}:\n  " + "\n  ".join(erros))
        sys.exit(1)
    print(f"Python do Windows {v}: {len(arquivos)} arquivos compilam; {len(NO_WINDOWS)} módulos + "
          f"{', '.join(DO_WINDOWS)} importam")


if __name__ == "__main__":
    main()
