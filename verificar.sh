#!/usr/bin/env bash
# Verificação antes de commitar: código no Python do Windows (compila/importa), testes Python (avaliador, página
# simulada, planos), desenho (node) e planos.
# Sai com erro na primeira falha.   Uso: ./verificar.sh        (J=1 ./verificar.sh roda um teste de cada vez)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
J="${J:-$(python3 -c 'import os; print(min(6, os.cpu_count() or 1))')}"
# os testes rodam no python3 do WSL; a aula roda no Python do Windows (outra versão): compila e importa lá também
PYWIN="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("python_windows", ""))' config.json)"
PYEXE="$(wslpath -u "$PYWIN" 2>/dev/null || true)"
if [ -n "$PYEXE" ] && [ -x "$PYEXE" ]; then
  echo "== Python do Windows";       "$PYEXE" -X utf8 "$(wslpath -w scripts/conferir_windows.py)"
else
  echo "== Python do Windows: não encontrado em '$PYWIN' (config.json python_windows) — conferência pulada"
fi
echo "== python3 scripts/testes.py -j $J";  python3 scripts/testes.py -j "$J" | tail -n 1
echo "== node web/testes.js";         node web/testes.js | tail -n 1
echo "== ./piano planos --validar";   ./piano planos --validar > /dev/null && echo "planos válidos"
