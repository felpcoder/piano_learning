#!/usr/bin/env bash
# Verificação antes de commitar: testes Python (avaliador, página simulada, planos), desenho (node) e planos.
# Sai com erro na primeira falha.   Uso: ./verificar.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
echo "== python3 scripts/testes.py";  python3 scripts/testes.py | tail -n 1
echo "== node web/testes.js";         node web/testes.js | tail -n 1
echo "== ./piano planos --validar";   ./piano planos --validar > /dev/null && echo "planos válidos"
