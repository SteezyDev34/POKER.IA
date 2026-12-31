#!/usr/bin/env bash
# Lance la base, l'API et l'interface. Ctrl+C arrête l'API et l'interface, ./arreter.sh arrête tout.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo "Copier d'abord .env.example en .env, puis y choisir un mot de passe (voir le README)." >&2
  exit 1
fi

# OrbStack donne un nom local aux conteneurs ; Docker Desktop ne le fait pas.
adresse=http://localhost:3000
creer_adresse() {
  if [ "$(docker info --format '{{.OperatingSystem}}')" = OrbStack ]; then
    if docker compose up --detach adresse; then
      adresse=http://poker-ia.local
    else
      echo "L'adresse poker-ia.local n'a pas pu être créée." >&2
    fi
  fi
}

# Un second lancement ne doit pas gêner le premier : il rétablit seulement l'adresse.
if curl --silent --max-time 3 http://127.0.0.1:3000/api/health | grep -q '"database"'; then
  creer_adresse
  echo "POKER.IA est déjà lancé : $adresse (pour l'arrêter : ./arreter.sh)"
  exit 0
fi
verrou="$PWD/data/lancer.pid"
if pid=$(cat "$verrou" 2>/dev/null) && ps -p "$pid" -o command= | grep -q lancer.sh; then
  echo "POKER.IA est déjà en cours de lancement."
  exit 0
fi
rm -f "$verrou"
if ! (set -o noclobber; echo $$ > "$verrou") 2>/dev/null; then
  echo "POKER.IA est déjà en cours de lancement."
  exit 0
fi

api=
arreter() {
  if [ -n "$api" ]; then
    kill "$api" 2>/dev/null || true
  fi
  if [ "$adresse" != http://localhost:3000 ]; then
    docker compose stop adresse || true
  fi
  rm -f "$verrou"
}
trap arreter EXIT

# Sur un disque exFAT, macOS range les attributs des fichiers dans des fichiers « ._* ».
# uv n'arrive pas à y installer Python, et Alembic prend ces fichiers pour des migrations.
if [ "$(uname)" = Darwin ]; then
  essai=$(mktemp ./essai.XXXXXX)
  xattr -w pokeria.essai 1 "$essai" 2>/dev/null || true
  if [ -e "./._${essai#./}" ]; then
    export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/Library/Caches/pokeria/venv}"
    rm -f backend/migrations/versions/._*.py
  fi
  rm -f "$essai" "./._${essai#./}"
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
curl --silent --output /dev/null --retry 30 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/health

creer_adresse
echo "POKER.IA est prêt : $adresse"
npm start
