"""Mains fabriquées au format Winamax. Joueurs, tables et numéros sont inventés.

Le dépôt est public : ne jamais y mettre de vraie main ni de vrai pseudo.
"""

DEFAULT_SEATS = [
    (1, "Alice", "2"),
    (2, "Bob.42", "2"),
    (3, "Hero", "2"),
    (4, "Dan-_X", "2"),
    (5, "Eve", "2"),
    (6, "Fay", "2"),
]


def make_hand(
    body: str,
    *,
    rank: int = 1,
    date: str = "2026/01/10 20:00:00",
    table: str = "Table Test 1",
    table_id: int = 1001,
    button: int = 6,
    seats: list[tuple[int, str, str]] = DEFAULT_SEATS,
) -> str:
    seat_lines = "\n".join(f"Seat {seat}: {name} ({stack}€)" for seat, name, stack in seats)
    return (
        f"Winamax Poker - CashGame - HandId: #{table_id}-{rank}-1700000000 - "
        f"Holdem no limit (0.01€/0.02€) - {date} UTC\n"
        f"Table: '{table}' 6-max (real money) Seat #{button} is the button\n"
        f"{seat_lines}\n{body.strip()}\n\n\n"
    )


# Tout le monde se couche jusqu'à la grosse blinde.
WALK = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Dealt to Hero [7c 2d]
*** PRE-FLOP *** 
Hero folds
Dan-_X folds
Eve folds
Fay folds
Alice folds
Bob.42 collected 0.03€ from pot
*** SUMMARY ***
Total pot 0.03€ | No rake
Seat 2: Bob.42 (big blind) won 0.03€
"""

# 3-bet, quatre streets, abattage et rake.
SHOWDOWN = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Dealt to Hero [Ah Kd]
*** PRE-FLOP *** 
Hero raises 0.04€ to 0.06€
Dan-_X folds
Eve folds
Fay folds
Alice raises 0.12€ to 0.18€
Bob.42 folds
Hero calls 0.12€
*** FLOP *** [As 9c 4h]
Alice bets 0.20€
Hero calls 0.20€
*** TURN *** [As 9c 4h][2d]
Alice checks
Hero checks
*** RIVER *** [As 9c 4h 2d][Jc]
Alice checks
Hero bets 0.40€
Alice calls 0.40€
*** SHOW DOWN ***
Hero shows [Ah Kd] (One pair : Aces)
Alice shows [Qs Qh] (One pair : Queens)
Hero collected 1.50€ from pot
*** SUMMARY ***
Total pot 1.50€ | Rake 0.08€
Board: [As 9c 4h 2d Jc]
Seat 1: Alice (small blind) showed [Qs Qh] and lost with One pair : Queens
Seat 3: Hero showed [Ah Kd] and won 1.50€ with One pair : Aces
"""

# Eve arrive et paie une blinde hors position ; Fay est assise sans jouer ; siège 4 vide.
NEWCOMER_SEATS = [
    (1, "Alice", "2"),
    (2, "Bob.42", "2"),
    (3, "Hero", "2"),
    (5, "Eve", "2"),
    (6, "Fay", "0"),
]
NEWCOMER = """
*** ANTE/BLINDS ***
Bob.42 posts small blind 0.01€
Hero posts big blind 0.02€
Eve posts big blind 0.02€ out of position
Dealt to Hero [7c 2d]
*** PRE-FLOP *** 
Eve raises 0.04€ to 0.06€
Alice folds
Bob.42 folds
Hero folds
Eve collected 0.09€ from pot
*** SUMMARY ***
Total pot 0.09€ | No rake
Seat 5: Eve won 0.09€
"""

# Mise à tapis que personne ne suit : elle reste comptée dans le pot.
UNCALLED_ALL_IN = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Dealt to Hero [7c 2d]
*** PRE-FLOP *** 
Hero folds
Dan-_X folds
Eve folds
Fay folds
Alice raises 1.98€ to 2€ and is all-in
Bob.42 folds
Alice collected 2.02€ from pot
*** SUMMARY ***
Total pot 2.02€ | No rake
Seat 1: Alice (small blind) won 2.02€
"""

# À CONFIRMER sur une vraie main : libellés des side pots et de l'all-in payé.
SIDE_POT_SEATS = [(1, "Alice", "0.50"), (2, "Bob.42", "2"), (3, "Hero", "2")]
SIDE_POT = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Dealt to Hero [Ah Ad]
*** PRE-FLOP *** 
Hero raises 0.04€ to 0.06€
Alice raises 0.44€ to 0.50€ and is all-in
Bob.42 calls 0.48€
Hero calls 0.44€
*** FLOP *** [As 9c 4h]
Bob.42 bets 1.50€ and is all-in
Hero calls 1.50€ and is all-in
*** TURN *** [As 9c 4h][2d]
*** RIVER *** [As 9c 4h 2d][Jc]
*** SHOW DOWN ***
Bob.42 shows [Kc Kh] (One pair : Kings)
Hero shows [Ah Ad] (Trips of Aces)
Alice shows [5h 3h] (Straight Five high)
Hero collected 2.90€ from side pot 1
Alice collected 1.40€ from main pot
*** SUMMARY ***
Total pot 4.30€ | Main pot 1.40€ | Side pot 1 2.90€ | Rake 0.20€
Board: [As 9c 4h 2d Jc]
"""

# À CONFIRMER sur une vraie main : pot partagé.
SPLIT_POT = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Dealt to Hero [7c 2d]
*** PRE-FLOP *** 
Hero folds
Dan-_X folds
Eve folds
Fay folds
Alice calls 0.01€
Bob.42 checks
*** FLOP *** [As Ks Qs]
Alice checks
Bob.42 checks
*** TURN *** [As Ks Qs][Js]
Alice checks
Bob.42 checks
*** RIVER *** [As Ks Qs Js][Ts]
Alice checks
Bob.42 checks
*** SHOW DOWN ***
Alice shows [3c 3d] (Royal Flush)
Bob.42 shows [4c 4d] (Royal Flush)
Alice collected 0.02€ from pot
Bob.42 collected 0.02€ from pot
*** SUMMARY ***
Total pot 0.04€ | No rake
Board: [As Ks Qs Js Ts]
"""

# À CONFIRMER sur une vraie main : tapis payés par trois joueurs, deux side pots, cartes cachées.
TWO_SIDE_POTS_SEATS = [
    (1, "Alice", "0.50"),
    (2, "Bob.42", "1"),
    (3, "Hero", "2"),
    (4, "Dan-_X", "2"),
]
TWO_SIDE_POTS = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Dealt to Hero [Ah Ad]
*** PRE-FLOP *** 
Hero raises 0.04€ to 0.06€
Dan-_X calls 0.06€
Alice raises 0.44€ to 0.50€ and is all-in
Bob.42 raises 0.50€ to 1€ and is all-in
Hero raises 1€ to 2€ and is all-in
Dan-_X calls 1.94€ and is all-in
*** FLOP *** [As 9c 4h]
*** TURN *** [As 9c 4h][2d]
*** RIVER *** [As 9c 4h 2d][Jc]
*** SHOW DOWN ***
Hero shows [Ah Ad] (Trips of Aces)
Dan-_X mucks
Bob.42 mucks
Alice shows [5h 3h] (Straight Five high)
Hero collected 2€ from side pot 2
Hero collected 1.50€ from side pot 1
Alice collected 1.75€ from main pot
*** SUMMARY ***
Total pot 5.25€ | Main pot 1.75€ | Side pot 1 1.50€ | Side pot 2 2€ | Rake 0.25€
Board: [As 9c 4h 2d Jc]
"""

# À CONFIRMER sur une vraie main : retour à la table avec les deux blindes à payer.
BOTH_BLINDS = """
*** ANTE/BLINDS ***
Alice posts small blind 0.01€
Bob.42 posts big blind 0.02€
Eve posts small blind 0.01€ out of position
Eve posts big blind 0.02€ out of position
Dealt to Hero [7c 2d]
*** PRE-FLOP *** 
Hero folds
Dan-_X calls 0.02€
Eve raises 0.06€ to 0.08€
Fay folds
Alice folds
Bob.42 folds
Dan-_X folds
Eve collected 0.14€ from pot
*** SUMMARY ***
Total pot 0.14€ | No rake
"""

TOURNAMENT = """Winamax Poker - Tournament "Test" buyIn: 0.90€ + 0.10€ level: 1 - \
HandId: #1-1-1 - Holdem no limit (10/20) - 2026/01/10 20:00:00 UTC
Table: 'Test(1)#0' 6-max (real money) Seat #1 is the button

"""
EXPRESSO = TOURNAMENT.replace('"Test"', '"Expresso"')
