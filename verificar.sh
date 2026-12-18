#!/usr/bin/env bash
# Verificação antes de commitar: testes Python (avaliador, página simulada, planos), desenho (node) e planos.
# Sai com erro na primeira falha.   Uso: ./verificar.sh        (J=1 ./verificar.sh roda um teste de cada vez)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
J="${J:-$(python3 -c 'import os; print(min(6, os.cpu_count() or 1))')}"
echo "== python3 scripts/testes.py -j $J";  python3 scripts/testes.py -j "$J" | tail -n 1
echo "== node web/testes.js";         node web/testes.js | tail -n 1
echo "== ./piano planos --validar";   ./piano planos --validar > /dev/null && echo "planos válidos"
