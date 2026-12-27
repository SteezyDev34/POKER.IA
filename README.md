# POKER.IA

Assistant de révision poker : il analysera les historiques de mains Winamax (cash game), profilera les adversaires et expliquera les erreurs. Il s'utilise **uniquement après la session**, jamais en temps réel.

État actuel : base technique seulement (API, base de données, migrations, tests).

## Installer

Il faut [Docker Desktop](https://docs.docker.com/get-started/get-docker/) (lancé) et [uv](https://docs.astral.sh/uv/getting-started/installation/), qui installe lui-même la bonne version de Python.

```sh
git clone https://github.com/SteezyDev34/POKER.IA.git
cd POKER.IA
cp .env.example .env
```

Ouvrir `.env` et remplacer le mot de passe avant le premier lancement : PostgreSQL le retient à la création de la base.

## Lancer

```sh
docker compose up --build
```

Cette commande démarre PostgreSQL avec pgvector, applique les migrations, puis lance l'API :

- http://localhost:8000/health doit répondre `{"status":"ok","database":"ok"}`
- http://localhost:8000/docs liste les routes de l'API

`Ctrl+C` arrête tout. Les données sont conservées. `docker compose down --volumes` les **efface définitivement**.

## Tester

La base doit tourner (`docker compose up --detach db` suffit). Les tests utilisent une base séparée, `pokeria_test`, et ne touchent pas aux données.

```sh
cd backend
uv run pytest
```

GitHub lance les mêmes tests à chaque pull request.

## Développer

Pour que l'API se recharge à chaque modification, lancer seulement la base dans Docker :

```sh
docker compose up --detach db
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

| Besoin | Commande (dans `backend`) |
| --- | --- |
| Ajouter une dépendance | `uv add nom` |
| Créer une migration après avoir modifié les tables | `uv run alembic revision --autogenerate -m "description"` |
| Appliquer les migrations | `uv run alembic upgrade head` |
| Vérifier et corriger le style | `uv run ruff check --fix . && uv run ruff format .` |

## Organisation

```
backend/app/
  api/       routes de l'API
  db/        connexion et tables
  parsers/   lecture des historiques de mains
  stats/     statistiques et profils
  equity/    calculs d'equity
  coach/     coach LLM et ses outils
backend/migrations/   évolutions de la base
backend/tests/        tests automatiques
frontend/             interface web (phase 2)
data/                 historiques et PDF, jamais envoyés sur GitHub
```
