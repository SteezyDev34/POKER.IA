#!/usr/bin/env bash
# Arrête l'interface, l'API et la base, d'où qu'elles aient été lancées. Les données sont conservées.
set -euo pipefail
cd "$(dirname "$0")"
dossier=$(pwd -P)

# Processus à arrêter : ceux du lancement en cours, et ceux de ce dossier qui occupent les ports.
# Un autre programme sur les mêmes ports n'est pas touché.
processus() {
  local pid ici
  if pid=$(cat data/lancer.pid 2>/dev/null) && ps -p "$pid" -o command= | grep -q lancer.sh; then
    # lancer.sh s'arrête de lui-même quand ce qu'il a lancé s'arrête.
    pgrep -P "$pid" || echo "$pid"
  fi
  for pid in $(lsof -t -nP -iTCP:3000 -iTCP:8000 -sTCP:LISTEN 2>/dev/null); do
    ici=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')
    case "$ici" in
      "$dossier/frontend" | "$dossier/backend") echo "$pid" ;;
    esac
  done
}

for _ in 1 2 3 4 5; do
  a_arreter=$(processus | sort -u)
  [ -n "$a_arreter" ] || break
  kill $a_arreter 2>/dev/null || true
  sleep 2
done

docker compose --profile adresse stop

if [ -n "$(processus)" ]; then
  echo "POKER.IA ne s'est pas arrêté complètement." >&2
  exit 1
fi
echo "POKER.IA est arrêté."
