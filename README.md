# POKER.IA

Assistant de révision poker : il analysera les historiques de mains Winamax (cash game), profilera les adversaires et expliquera les erreurs. Il s'utilise **uniquement après la session**, jamais en temps réel.

État actuel : import des historiques Winamax, stats et profils des joueurs, calcul d'equity et coach IA, par une API locale et en partie en ligne de commande. Pas encore d'interface.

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
docker compose up --detach db
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app
```

La base tourne dans Docker et l'API directement sur l'ordinateur, car depuis Docker elle ne verrait pas le dossier des historiques :

- http://localhost:8000/health doit répondre `{"status":"ok","database":"ok"}`
- http://localhost:8000/docs liste les routes de l'API

`Ctrl+C` arrête l'API et `docker compose stop` la base. Les données sont conservées. `docker compose down --volumes` les **efface définitivement**.

`docker compose up --build` lance aussi l'API dans Docker. Tout y fonctionne, sauf la lecture du dossier des historiques.

L'API n'a pas de mot de passe : ne pas la rendre accessible depuis internet.

## Utiliser l'API

Tout s'essaie depuis http://localhost:8000/docs, avec le bouton « Try it out ».

| Route | Rôle |
| --- | --- |
| `GET /settings`, `PUT /settings` | lire ou changer le dossier des historiques |
| `POST /imports/scan` | importer les nouvelles mains de ce dossier |
| `POST /imports` | importer des fichiers choisis à la main |
| `GET /hands` | lister les mains : jours, session, position et résultat du héros |
| `GET /hands/{id}` | une main complète, avec l'identifiant de chaque joueur |
| `GET /players/{id}/profile` | stats, profil et nombre de mains d'un joueur |
| `POST /equity` | equity contre une range et cote du pot |
| `POST /hands/{id}/analysis` | faire analyser une main par le coach (payant) |
| `GET /hands/{id}/analysis` | relire la dernière analyse d'une main |
| `POST /coach/questions` | poser une question au coach (payant) |
| `GET /coach/runs/{id}` | journal d'une demande : outils appelés, durées, tokens, coût estimé |

**Dossier des historiques.** `GET /settings` propose les emplacements Winamax trouvés sur l'ordinateur. Un nouveau dossier n'est enregistré que s'il est lisible et contient des fichiers Winamax. Sur Mac, si l'accès est refusé, autoriser Terminal dans Réglages Système > Confidentialité et sécurité > Fichiers et dossiers.

**Après la session seulement.** Un fichier modifié depuis moins de 30 minutes n'est pas encore importé par `/imports/scan`. Ce délai se règle avec `IMPORT_QUIET_MINUTES` dans `.env`.

**Equity.** Dès le flop, le résultat est exact. Préflop, c'est une simulation d'un million de tirages, juste à environ 0,1 point près. Les ranges pondérées ne sont pas gérées.

## Importer des mains

La base doit tourner. Indiquer un fichier `.txt`, plusieurs, ou un dossier entier :

```sh
cd backend
uv run alembic upgrade head
uv run python -m app.imports "/chemin/vers/le dossier/history"
```

Les fichiers sont seulement lus, jamais modifiés. Un bilan s'affiche : mains lues, nouvelles, doublons ignorés, mains en erreur avec la raison, trous dans l'historique. On peut relancer la commande sur les mêmes fichiers : seules les nouvelles mains sont ajoutées.

- Seul le cash game Hold'em no limit en argent réel est importé. Tournois, Expresso et autres variantes sont ignorés et comptés.
- Une main incohérente (par exemple des mises différentes du pot) n'est pas importée : elle va dans la table `import_errors`.
- Après 30 minutes sans main à une table, une nouvelle session commence. Ce délai se règle avec `SESSION_GAP_MINUTES` dans `.env`.

## Voir les stats et les profils

```sh
cd backend
uv run python -m app.stats                          # tous les joueurs
uv run python -m app.stats --joueur "PSEUDO"        # le détail d'un joueur
uv run python -m app.stats --du 2026-12-01 --au 2026-12-31
uv run python -m app.stats --session 12
```

| Stat | Réussites / occasions |
| --- | --- |
| VPIP | met volontairement de l'argent préflop / mains où il a eu une décision à prendre |
| PFR | relance préflop / mêmes mains |
| 3-bet | surrelance / doit parler après une seule relance adverse, avec assez de jetons pour surrelancer |
| Fold to 3-bet | se couche / a fait la première relance et subit une surrelance |
| C-bet | mise au flop / dernier relanceur préflop, et personne n'a misé avant lui |
| Fold to c-bet | se couche / doit parler face à une c-bet que personne n'a relancée |
| AF | mises et relances / suivis, après le flop seulement |
| WTSD | va à l'abattage / a vu le flop, tapis préflop compris |

Payer une blinde ou checker en grosse blinde ne compte pas dans le VPIP. Si tout le monde se couche avant la grosse blinde, celle-ci n'a rien décidé : la main n'entre ni dans son VPIP ni dans son PFR.

Avec peu de mains, chaque stat est rapprochée de la moyenne des adversaires (« lissé »). Les profils, les seuils, la force du lissage et les niveaux de confiance se règlent dans `backend/app/stats/profiles.toml`. Sous 30 mains, un joueur reste « Indéterminé ».

Les stats sont enregistrées à l'import. `--recalculer` les refait toutes, utile si leur définition change.

## Faire analyser une main par le coach

Le coach utilise l'API Claude, payante à l'usage et séparée d'un abonnement Claude.

1. Créer une clé sur https://platform.claude.com, y ajouter du crédit et fixer une limite de dépense.
2. La coller dans `.env`, à la ligne `ANTHROPIC_API_KEY`. Elle ne doit aller nulle part ailleurs : ni dans le dépôt, ni dans un message.
3. Relancer l'API.
4. Dans http://localhost:8000/docs, trouver l'identifiant d'une main avec `GET /hands`, puis appeler `POST /hands/{id}/analysis`.

**Ce que contient l'analyse.** Pour chaque décision du héros : l'action jouée et l'action recommandée, la range adverse estimée, l'equity contre cette range, l'equity nécessaire pour payer et l'écart entre les deux, l'ajustement au profil et la référence. Les folds préflop évidents sont ignorés. Le coach donne une equity, pas la stratégie optimale d'un solveur.

**D'où viennent les chiffres.** L'equity et la cote affichées sont reprises du journal des outils, pas du texte de l'IA. Les autres pourcentages, montants en bb et écarts en points cités dans le texte sont comparés à ce journal : ceux qui n'y figurent pas sont renvoyés à l'IA pour correction, puis signalés dans `unverified_numbers` s'ils restent.

**Jugé sans connaître la fin.** Les cartes adverses et le résultat de la main analysée sont cachés à l'IA.

**Payé une seule fois.** Une analyse est enregistrée et relue gratuitement tant que le modèle, les consignes et les outils ne changent pas. `{"refresh": true}` la refait.

**Après la session seulement.** Le coach refuse toute demande si une main de la base date de moins de 30 minutes (`IMPORT_QUIET_MINUTES`).

**Données envoyées.** La main, les stats et les pseudos des joueurs partent vers l'API d'Anthropic. Le modèle par défaut, Claude Opus 5.6, impose leur conservation pendant 30 jours. `COACH_MODEL` permet d'en choisir un autre.

Les consignes du coach sont dans `backend/app/coach/prompt.md`. À chaque modification voulue, augmenter `PROMPT_NUMBER` dans `agent.py`.

## Outils du coach

Le coach ne calcule rien lui-même : il appelle les outils définis dans `backend/app/coach/tools.py`.

| Outil | Rôle |
| --- | --- |
| `get_hand` | main complète, avec le pot et le montant à payer à chaque action |
| `calc_equity` | equity contre une range |
| `pot_odds` | cote du pot et equity minimale |
| `get_range` | range de référence ; répond « aucune range » tant que les tableaux des formations ne sont pas convertis |
| `get_player_profile` | profil et stats d'un joueur sur tout l'historique |
| `get_session_profile` | stats d'une session, habitudes du joueur dans ses autres sessions, écarts notables |
| `get_session_hands` | ses mains pendant la session, 30 au maximum, de la plus récente à la plus ancienne |
| `search_knowledge` | passages des formations ; défini, mais désactivé jusqu'à la phase 3 |

**Rien après la main analysée.** Quand le coach analyse une main, les outils ne montrent et ne comptent que ce qui a été joué avant elle.

**Écarts de session.** Un écart n'est signalé qu'avec au moins 30 mains dans la session et 100 dans les autres, et si le hasard seul le produirait dans moins de 0,5 % des sessions. Ces seuils se règlent dans la partie `[session]` de `backend/app/stats/profiles.toml`.

## Tester

La base doit tourner (`docker compose up --detach db` suffit). Les tests utilisent une base séparée, `pokeria_test`, et ne touchent pas aux données.

```sh
cd backend
uv run pytest
```

Le coach y parle à une fausse API Claude : les tests ne coûtent rien et n'ont pas besoin de clé.

GitHub lance les mêmes tests à chaque pull request.

Pour vérifier aussi la lecture de vraies mains, les déposer dans `historiques/`, à la racine du projet. Ce dossier n'est jamais envoyé sur GitHub ; sans lui, ce contrôle est ignoré.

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
  parsers/   lecture des historiques de mains (une classe par salle)
  imports/   enregistrement des mains et regroupement en sessions
  stats/     statistiques et profils
  hands/     liste et détail des mains
  equity/    calculs d'equity et de cote
  coach/     coach LLM et ses outils
backend/migrations/   évolutions de la base
backend/tests/        tests automatiques
frontend/             interface web (phase 2)
data/                 PDF et autres données, jamais envoyés sur GitHub
historiques/          vraies mains pour les tests, jamais envoyées sur GitHub
```
