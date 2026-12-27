#!/usr/bin/env bash
# Lance la base, l'API et l'interface. Ctrl+C arrête l'API et l'interface.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo "Copier d'abord .env.example en .env, puis y choisir un mot de passe (voir le README)." >&2
  exit 1
fi

docker compose up --detach --wait db
(cd backend && uv run alembic upgrade head)

cd frontend
if [ ! node_modules/.package-lock.json -nt package-lock.json ]; then
  npm ci
fi
npm run build

(cd ../backend && exec uv run uvicorn app.main:app) &
api=$!
trap 'kill "$api" 2>/dev/null || true' EXIT
curl --silent --output /dev/null --retry 30 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/health

echo "POKER.IA est prêt : http://localhost:3000"
npm start
