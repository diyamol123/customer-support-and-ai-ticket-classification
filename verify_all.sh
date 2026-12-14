#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== 1. Running Backend Pytest Suite ==="
cd "$ROOT_DIR/backend"
.venv/bin/pytest -v

echo ""
echo "=== 2. Checking Live Verification Scripts Syntax ==="
.venv/bin/python -m py_compile verify_db.py verify_m2_live.py verify_m4_live.py verify_m5_live.py verify_m6_live.py verify_m7_live.py verify_m8_live.py verify_m9_live.py verify_m11_live.py verify_m12_e2e.py

echo ""
echo "=== 3. Running Frontend TypeScript Typecheck ==="
cd "$ROOT_DIR/frontend"
./node_modules/.bin/tsc --noEmit

echo ""
echo "[SUCCESS] All automated offline checks passed!"
