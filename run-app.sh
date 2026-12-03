#!/usr/bin/env bash
# Development: Django (http://localhost:8000) + Vite (http://localhost:1212) together. Ctrl+C stops both.
# First run: creates back/.venv, installs dependencies, copies .env.example -> .env, migrates,
# creates the admin from back/.env and loads the demo pages.
#
# Usage: ./run-app.sh            # backend + frontend
#        ./run-app.sh back       # backend only
#        ./run-app.sh front      # frontend only
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACK="$ROOT/back"
FRONT="$ROOT/front"
MODE="${1:-all}"

case "$MODE" in
  all|back|front) ;;
  *) echo "Usage: $0 [all|back|front]" >&2; exit 1 ;;
esac

PYTHON="$(command -v python3 || command -v python || true)"
VENV_PY="$BACK/.venv/bin/python"
[[ -x "$VENV_PY" ]] || VENV_PY="$BACK/.venv/Scripts/python.exe"   # Windows (Git Bash)

setup_back() {
  cd "$BACK"
  if [[ ! -x .venv/bin/python && ! -x .venv/Scripts/python.exe ]]; then
    [[ -n "$PYTHON" ]] || { echo "python3 not found" >&2; exit 1; }
    echo "==> Creating back/.venv"
    "$PYTHON" -m venv .venv
    VENV_PY="$BACK/.venv/bin/python"; [[ -x "$VENV_PY" ]] || VENV_PY="$BACK/.venv/Scripts/python.exe"
  fi
  if [[ ! -f .venv/.installed || requirements.txt -nt .venv/.installed ]]; then
    echo "==> Installing backend dependencies"
    "$VENV_PY" -m pip install -q -r requirements.txt
    touch .venv/.installed
  fi
  if [[ ! -f .env ]]; then
    echo "==> Creating back/.env with a random SECRET_KEY"
    key="$("$VENV_PY" -c 'import secrets; print(secrets.token_urlsafe(50))')"
    sed "s|^SECRET_KEY=.*|SECRET_KEY=$key|" .env.example > .env
  fi
  echo "==> Applying migrations"
  "$VENV_PY" manage.py migrate --noinput
  "$VENV_PY" manage.py create_admin || true
  "$VENV_PY" manage.py seed_demo || true
}

setup_front() {
  cd "$FRONT"
  command -v npm >/dev/null || { echo "npm not found" >&2; exit 1; }
  if [[ ! -f node_modules/.package-lock.json || package-lock.json -nt node_modules/.package-lock.json ]]; then
    echo "==> Installing frontend dependencies"
    npm install
  fi
  [[ -f .env ]] || cp .env.example .env
}

PIDS=()
cleanup() {
  trap - INT TERM EXIT
  echo; echo "==> Stopping..."
  for pid in "${PIDS[@]}"; do kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT
set -m

if [[ "$MODE" == all || "$MODE" == back ]]; then
  setup_back
  echo "==> Backend:  http://localhost:8000  (admin: /admin/)"
  (cd "$BACK" && exec "$VENV_PY" manage.py runserver) &
  PIDS+=($!)
fi

if [[ "$MODE" == all || "$MODE" == front ]]; then
  setup_front
  echo "==> Frontend: http://localhost:1212"
  (cd "$FRONT" && exec npm run dev) &
  PIDS+=($!)
fi

wait -n
