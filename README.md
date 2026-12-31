# POKER.IA

Assistant de révision poker : il analysera les historiques de mains Winamax (cash game), profilera les adversaires et expliquera les erreurs. Il sert à **étudier et simuler des mains après la session**, jamais en temps réel.

État actuel : import des historiques Winamax, stats et profils des joueurs, calcul d'equity, coach IA, simulateur et interface web pour revoir ses mains. Tout tourne sur l'ordinateur.

## Installer

Il faut :

- [Docker Desktop](https://docs.docker.com/get-started/get-docker/), lancé ;
- [uv](https://docs.astral.sh/uv/getting-started/installation/), qui installe lui-même la bonne version de Python ;
- [Node.js](https://nodejs.org/fr/download) 22.18 ou plus récent, pour l'interface.

```sh
git clone https://github.com/SteezyDev34/POKER.IA.git
cd POKER.IA
cp .env.example .env
```

Ouvrir `.env` et remplacer le mot de passe avant le premier lancement : PostgreSQL le retient à la création de la base.

## Lancer

```sh
./lancer.sh
```

Puis ouvrir http://localhost:3000, ou http://poker-ia.local sur un Mac avec [OrbStack](https://orbstack.dev) à la place de Docker Desktop. Le premier lancement est plus long : il installe ce qui manque. `Ctrl+C` arrête l'API et l'interface ; `./arreter.sh`, depuis n'importe quel Terminal, arrête tout, base comprise. Les données sont conservées. `docker compose down --volumes` les **efface définitivement**.

**Sur un disque externe exFAT (Mac)**, `./lancer.sh` installe les paquets Python dans `~/Library/Caches/pokeria/venv`, car `uv` échoue sur ce type de disque. Pour les autres commandes de ce README, taper d'abord `export UV_PROJECT_ENVIRONMENT="$HOME/Library/Caches/pokeria/venv"`.

Pour lancer seulement l'API :

```sh
docker compose up --detach db
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app
```

La base tourne dans Docker et l'API directement sur l'ordinateur, car depuis Docker elle ne verrait pas le dossier des historiques :

- http://localhost:8000/health doit répondre `{"status":"ok","database":"ok"}`
- http://localhost:8000/docs liste les routes de l'API

`docker compose up --build` lance aussi l'API dans Docker. Tout y fonctionne, sauf la connexion de Claude Code et la lecture du dossier des historiques.

L'API et l'interface n'ont pas de mot de passe : ne pas les rendre accessibles depuis internet.

## Utiliser l'interface

1. **Indiquer le dossier des historiques.** Il est demandé au premier lancement, puis se change dans « Réglages ». « Tester » affiche le nombre de fichiers trouvés, sans rien enregistrer.
2. **Importer.** « Importer les nouvelles mains » lit ce dossier ; « Ajouter des fichiers » prend des fichiers choisis à la main.
3. **Ouvrir une main** dans la liste. Les flèches ← et → du clavier font avancer le coup.
4. **Revoir ses décisions.** Cliquer sur une décision place la table à ce moment-là. Le pot et l'equity nécessaire s'affichent sans IA ; le verdict et les conseils demandent une analyse du coach.
5. **Regarder un joueur.** Cliquer sur son siège : profil général, session en cours, écarts notables et mains précédentes. Par défaut, seules les mains jouées avant celle-ci comptent, comme pour le coach.
6. **Poser une question au coach.** Il connaît la main ouverte, son analyse et les dix derniers échanges à son sujet.
7. **Voir les mains à jouer.** « Ranges » affiche la grille des 169 mains de départ pour chaque position, en cash game à 6 joueurs avec 100 bb.
8. **Comprendre un terme.** Le « ? » à côté d'une stat donne sa définition ; « Plus d'infos » ouvre le « Lexique », qui explique aussi à quoi sert de l'analyser. Les textes sont dans `frontend/lib/glossary.ts`, à revoir si le calcul d'une stat ou `profiles.toml` change.
9. **Connaître ses adversaires.** « Adversaires » montre l'adversaire moyen (tous les joueurs réunis), avec un conseil quand une tendance est nette, puis les joueurs croisés dans au moins 100 mains. Repères, conseils et seuils sont dans la partie `[opponents]` de `profiles.toml`. Le coach s'en sert aussi face à un joueur peu connu.
10. **Simuler un coup.** « Simulateur », ou les boutons sous la table d'une main : voir plus bas.

Ces ranges sont provisoires et viennent de [PokerSkill](https://www.pokerskill.com/charts/opening-ranges/). Pour les remplacer, modifier `backend/app/ranges/ranges.json` : l'API refuse une range dont le pourcentage de mains ne correspond pas à `percent`. Le coach ne s'en sert pas encore.

Fermer la page pendant une analyse ne l'annule pas : elle se termine et s'affichera au retour.

## Simuler une main

Une simulation part toujours d'une main importée : ses joueurs passent à la table avec leurs sièges, leurs stacks et leurs profils.

- **Simuler à partir d'ici** (ou « Rejouer ce coup ») reprend le vrai coup au moment affiché. Tes cartes, le board et les cartes montrées à l'abattage restent ceux de la vraie main ; le reste est tiré au hasard.
- **Nouvelle donne avec ces joueurs** distribue de nouvelles cartes : avant de la lancer, tu choisis tes cartes, le flop, la turn et la river ; une case vide est tirée au hasard. Tu désignes aussi le joueur au bouton : les blindes et les positions en découlent. Depuis la table, « Donne suivante » ouvre le même choix avec le bouton avancé d'un joueur, et « Donne au hasard » la distribue tout de suite. Chacun retrouve son stack de départ.
- **Exercices** : dans le choix des cartes, « En faire un exercice » enregistre la donne sous un nom, avec jusqu'à six boards nommés. « Lancer », sur la page Simulateur, la joue depuis le début : les cartes à venir restent cachées, chaque street apparaît à la fin du tour de mise, et avec plusieurs boards tu choisis lequel arrive au flop. Les listes n'affichent pas les cartes d'un exercice.

En fin de coup, « Rejouer avec un autre board » garde les cartes et les actions préflop d'une nouvelle donne, avec un autre board préparé ou un board au hasard.

Tu valides l'action de chaque joueur, adversaires compris. L'application ne propose que ce que les règles permettent et calcule le pot, les tapis et les pots annexes, sans rake. « Annuler la dernière action » permet d'essayer autre chose : les cartes à venir ne changent pas.

Le bouton « bb / € » en haut de la table affiche tous les montants en big blinds ou dans la devise de la main, y compris le montant à taper et ceux cités par le coach. Le choix est retenu. Le coach, lui, raisonne toujours en big blinds.

À ton tour, « Quelles sont mes possibilités ? » demande au coach de comparer de deux à quatre actions, d'après celles déjà validées et les profils tels qu'ils étaient avant la main d'origine. Sous le conseil, « Demander au coach » permet de poser des questions sur la décision en cours : le coach connaît le coup, son conseil et les échanges précédents. Chaque demande ou question consomme l'abonnement ; un conseil déjà donné se relit gratuitement, même après un retour en arrière. Le coach ne connaît ni les cartes adverses, ni la suite du vrai coup.

Le board se choisit seulement avant la donne, et les cartes adverses ne se choisissent pas, pour que l'outil ne serve pas pendant une partie. Le coach ne voit que les cartes déjà distribuées. Les simulations n'entrent dans aucune stat. Les consignes propres au simulateur sont dans `backend/app/coach/simulation.md`.

## Utiliser l'API

Tout s'essaie depuis http://localhost:8000/docs, avec le bouton « Try it out ».

| Route | Rôle |
| --- | --- |
| `GET /settings`, `PUT /settings` | lire ou changer le dossier des historiques |
| `PUT /settings/coach` | choisir l'IA du coach, `claude_code` ou `api` |
| `POST /imports/scan` | importer les nouvelles mains de ce dossier |
| `POST /imports` | importer des fichiers choisis à la main |
| `GET /hands` | lister les mains : jours, session, position et résultat du héros |
| `GET /hands/{id}` | une main complète, avec l'identifiant de chaque joueur |
| `GET /hands/{id}/players` | profils et mains précédentes des joueurs, tels qu'ils étaient avant la main |
| `GET /players/{id}/profile` | stats, profil et nombre de mains d'un joueur |
| `POST /settings/test` | contrôler un dossier sans l'enregistrer |
| `POST /equity` | equity contre une range et cote du pot |
| `POST /hands/{id}/analysis` | faire analyser une main par le coach |
| `GET /hands/{id}/analysis` | relire la dernière analyse d'une main |
| `GET /hands/{id}/coach` | décisions, analyse et questions déjà posées sur une main |
| `POST /coach/questions` | poser une question au coach, avec `hand_id` pour parler d'une main |
| `POST …/analysis/stream`, `POST /coach/questions/stream` | mêmes demandes, avec l'avancement ligne par ligne |
| `POST /hands/{id}/simulations` | créer une simulation : `replay` (vrai coup) ou `deal` (nouvelle donne) |
| `GET /simulations`, `GET /simulations/{id}` | dernières simulations, état de l'une d'elles |
| `POST /simulations/{id}/actions`, `…/rewind`, `…/next` | valider une action, revenir en arrière, donne suivante |
| `POST /simulations/{id}/board` | choisir un board préparé, ou rejouer avec un autre à partir du flop |
| `GET /exercises`, `POST /hands/{id}/exercises`, `DELETE /exercises/{id}` | lister, préparer ou supprimer un exercice |
| `POST /exercises/{id}/simulations` | lancer un exercice |
| `POST /simulations/{id}/coach` | demander au coach les possibilités du héros |
| `POST /simulations/{id}/coach/questions` | poser une question sur le conseil de la décision en cours |
| `GET /coach/runs/{id}` | journal d'une demande : outils appelés, durées, tokens, équivalent au tarif de l'API |

**Dossier des historiques.** `GET /settings` propose les emplacements Winamax trouvés sur l'ordinateur. Un nouveau dossier n'est enregistré que s'il est lisible et contient des fichiers Winamax. Sur Mac, si l'accès est refusé, autoriser Terminal dans Réglages Système > Confidentialité et sécurité > Fichiers et dossiers.

**Import sans attente.** `/imports/scan` lit tous les fichiers du dossier, même ceux qui viennent de changer. Si un fichier est complété plus tard, l'import suivant ajoute seulement ses nouvelles mains.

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

En haut de la liste des mains, « Mon jeu » montre ton résultat, tes stats et ton style de jeu. Il suit les filtres de date et de session, pas ceux de position et de résultat, qui fausseraient les stats. Le gain pour 100 mains est donné avec sa marge d'erreur à 95 % : il reste en gris tant qu'elle dépasse le gain lui-même.

Le même détail existe pour tous les joueurs, dans un terminal :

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

Le coach passe par [Claude Code](https://code.claude.com/docs/fr/overview), avec ton abonnement Claude (Pro, Max ou Ultra). Aucune clé API n'est nécessaire. « Réglages » permet de choisir l'API Claude à la place.

1. Si Claude Code n'est pas encore sur l'ordinateur, [l'installer](https://code.claude.com/docs/fr/setup).
2. Taper `claude auth login` dans un terminal et se connecter avec son compte Claude. Si c'est déjà fait, il n'y a rien à faire.
3. Ouvrir une main dans l'interface et cliquer sur « Demander l'analyse au coach ».

« Réglages » indique si la connexion est bonne. Quand l'API de POKER.IA tourne dans Docker, elle ne voit pas cette connexion : seule une clé API y fonctionne.

**Vitesse.** « Réglages » propose deux façons de répondre. « Rapide », par défaut : réflexion et réponse courtes. « Approfondi » : le coach réfléchit plus et détaille davantage. Les calculs et les vérifications sont les mêmes. Le texte s'affiche pendant l'écriture ; ses chiffres ne sont vérifiés qu'à la fin.

**Limites de l'abonnement.** Chaque analyse et chaque question comptent dans les mêmes limites que tes autres usages de Claude. Une fois la limite atteinte, le coach donne l'heure à laquelle il pourra répondre. Si tu as activé l'usage supplémentaire payant sur ton compte Claude, il peut prendre le relais au-delà de la limite.

**Avec l'API Claude.** Créer une clé sur https://platform.claude.com, y ajouter du crédit et une limite de dépense, la coller dans `.env` à la ligne `ANTHROPIC_API_KEY`, relancer POKER.IA, puis choisir « API Claude » dans « Réglages ». Chaque demande est alors facturée. Tant que « Claude Code » est choisi, cette clé n'est jamais utilisée.

**Usage personnel.** Anthropic réserve la connexion par abonnement à son titulaire : une autre personne qui utilise POKER.IA se connecte avec son propre compte. Pour proposer l'outil à d'autres en service, il faudrait passer par l'API.

**Ce que contient l'analyse.** Pour chaque décision du héros : l'action jouée et l'action recommandée, la range adverse estimée, l'equity contre cette range, l'equity nécessaire pour payer et l'écart entre les deux, l'ajustement au profil et la référence. Les folds préflop évidents sont ignorés. Le coach donne une equity, pas la stratégie optimale d'un solveur.

**D'où viennent les chiffres.** L'equity et la cote affichées sont reprises du journal des outils, pas du texte de l'IA. Les autres pourcentages, montants en bb et écarts en points cités dans le texte sont comparés à ce journal : ceux qui n'y figurent pas sont renvoyés à l'IA pour correction, puis signalés dans `unverified_numbers` s'ils restent.

**Jugé sans connaître la fin.** Les cartes adverses et le résultat de la main analysée sont cachés à l'IA.

**Analysée une seule fois.** Une analyse est enregistrée et relue sans appeler l'IA tant que le modèle, la vitesse, les consignes et les outils ne changent pas. `{"refresh": true}` la refait.

**Données envoyées.** La main, les stats et les pseudos des joueurs partent chez Anthropic, comme toute conversation avec Claude. Avec un abonnement Pro, Max ou Ultra, elles y sont gardées 30 jours, ou 5 ans et utilisées pour améliorer Claude si ce réglage est activé : le vérifier sur https://claude.ai/settings/data-privacy-controls.

Les consignes du coach sont dans `backend/app/coach/prompt.md`. À chaque modification voulue, augmenter `PROMPT_NUMBER` dans `agent.py`.

## Évaluer le coach

Une série de mains inventées, dont la bonne réponse est écrite d'avance, vérifie que le coach conseille bien. À relancer après chaque changement des consignes, des outils ou du modèle.

```sh
cd backend
uv run python -m app.evaluation --lister                          # voir les mains, sans IA
uv run python -m app.evaluation --mains nuts-check-river --essais 1   # essayer sur une main
uv run python -m app.evaluation                                   # toutes les mains, 3 essais chacune
```

**Chaque essai est une vraie analyse**, faite avec l'IA choisie dans « Réglages ». L'évaluation complète en fait 69 : elle peut atteindre les limites de l'abonnement, et s'arrête alors d'elle-même. Commencer par quelques mains. La consommation s'affiche en dollars, au tarif de l'API ; ce montant n'est facturé qu'avec une clé API. `--budget 5` ne lance plus rien au-delà de 5 $ (10 $ par défaut) ; les essais déjà commencés se terminent.

**Objectif** : au moins 80 % de bonnes recommandations et aucun chiffre inventé. Le bilan donne aussi les verdicts cohérents, les sources, la prudence face à un joueur peu connu et l'absence de range signalée. Ces trois derniers contrôles cherchent des mots-clés : ils servent d'alerte, pas de preuve. Le détail de chaque essai est gardé dans `data/evaluations/`.

**Sans toucher à tes mains.** L'évaluation crée une base à part, `pokeria_evaluation`, et l'efface à la fin.

**Les réponses attendues** sont dans `backend/app/evaluation/cases.toml`, avec leur origine :

- `certain` : vraie contre n'importe quelle main adverse ;
- `calcul` : découle de l'equity contre une range supposée ;
- `avis` : jugement de poker, sans calcul pour le prouver.

Les deux dernières sont à confirmer par un joueur. Le passé des adversaires est dans `history.toml`, au même endroit.

## Outils du coach

Le coach ne calcule rien lui-même : il appelle les outils définis dans `backend/app/coach/tools.py`.

| Outil | Rôle |
| --- | --- |
| `get_hand` | main complète, avec le pot et le montant à payer à chaque action |
| `calc_equity` | equity contre une range |
| `pot_odds` | cote du pot et equity minimale |
| `get_range` | range de référence ; défini, mais désactivé tant que les tableaux des formations ne sont pas convertis |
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

Le vrai Claude Code y parle à une fausse API, sur l'ordinateur : les tests n'utilisent ni compte ni abonnement.

Pour l'interface :

```sh
cd frontend
npm run lint
npm run typecheck
npm test
```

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

Dans un autre terminal, l'interface :

```sh
cd frontend
npm install
npm run dev
```

Elle s'attend à trouver l'API sur http://127.0.0.1:8000 ; la variable `API_URL` permet d'en indiquer une autre. Après une modification des routes de l'API, `npm run types` met à jour `frontend/lib/schema.d.ts`.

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
  ranges/    ranges préflop de référence
  coach/     coach LLM et ses outils
  simulator/  règles du jeu et simulations
  evaluation/  mains de test et note du coach
backend/migrations/   évolutions de la base
backend/tests/        tests automatiques
frontend/
  app/       pages, et relais vers l'API
  components/  écrans et panneaux
  lib/       appels à l'API, replayer, textes
data/                 PDF et autres données, jamais envoyés sur GitHub
historiques/          vraies mains pour les tests, jamais envoyées sur GitHub
```
