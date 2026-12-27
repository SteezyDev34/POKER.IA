"""Stats et profils en ligne de commande : python -m app.stats [--joueur PSEUDO] ..."""

import argparse
import sys
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.stats.counts import HandFilter, Stat, recompute_stats, store_stats
from app.stats.profiles import PlayerProfile, ProfileStat, player_profiles

LABELS = {
    Stat.VPIP: "VPIP",
    Stat.PFR: "PFR",
    Stat.THREE_BET: "3-bet",
    Stat.FOLD_TO_THREE_BET: "Fold to 3-bet",
    Stat.C_BET: "C-bet",
    Stat.FOLD_TO_C_BET: "Fold to c-bet",
    Stat.AGGRESSION: "AF",
    Stat.WTSD: "WTSD",
}


def format_value(stat: Stat, value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}" if stat is Stat.AGGRESSION else f"{value:.0f} %"


def format_table(profiles: list[PlayerProfile]) -> str:
    """Une ligne par joueur, avec les stats lissées qui servent au classement."""
    lines = [f"{'Joueur':<20} {'Mains':>5}  {'VPIP':>5}  {'PFR':>5}  {'Confiance':<9}  Profil"]
    for player in profiles:
        vpip, pfr = (format_value(s, player.stats[s].smoothed) for s in (Stat.VPIP, Stat.PFR))
        name = f"{player.pseudo} (moi)" if player.is_hero else player.pseudo
        lines.append(
            f"{name:<20} {player.hands:>5}  {vpip:>5}  {pfr:>5}  "
            f"{player.confidence:<9}  {player.profile}"
        )
    return "\n".join(lines)


def format_player(player: PlayerProfile) -> str:
    def line(stat: Stat, value: ProfileStat) -> str:
        count = f"{value.made}/{value.chances}"
        return (
            f"{LABELS[stat]:<14} {format_value(stat, value.raw):>6}  {count:>9}  "
            f"{format_value(stat, value.smoothed):>6}  {value.confidence}"
        )

    return "\n".join(
        [
            f"{player.pseudo} : {player.profile}",
            f"{player.hands} main(s), confiance {player.confidence}",
            *([f"Ajustement : {player.advice}"] if player.advice else []),
            "",
            f"{'Stat':<14} {'Brut':>6}  {'Comptes':>9}  {'Lissé':>6}  Confiance",
            *(line(stat, value) for stat, value in player.stats.items()),
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.stats", description="Affiche les stats et les profils des joueurs."
    )
    parser.add_argument("--joueur", metavar="PSEUDO", help="détail d'un seul joueur")
    parser.add_argument("--session", type=int, metavar="ID", help="une seule session")
    parser.add_argument("--du", type=date.fromisoformat, metavar="AAAA-MM-JJ", help="premier jour")
    parser.add_argument("--au", type=date.fromisoformat, metavar="AAAA-MM-JJ", help="dernier jour")
    parser.add_argument(
        "--recalculer", action="store_true", help="refait d'abord les stats de toutes les mains"
    )
    args = parser.parse_args()

    def midnight(day: date) -> datetime:
        """Minuit à l'heure de l'ordinateur."""
        return datetime.combine(day, time()).astimezone()

    hands = HandFilter(
        session_id=args.session,
        since=midnight(args.du) if args.du else None,
        until=midnight(args.au + timedelta(days=1)) if args.au else None,
    )
    with Session(get_engine()) as db:
        if args.recalculer:
            recompute_stats(db)
        else:
            # Mains importées avant l'ajout des stats.
            store_stats(db)
        db.commit()
        profiles = player_profiles(db, hands)
    if args.joueur is not None:
        profiles = [profile for profile in profiles if profile.pseudo == args.joueur]
    if not profiles:
        print("Aucune main ne correspond.", file=sys.stderr)
        return 1
    print("\n\n".join(map(format_player, profiles)) if args.joueur else format_table(profiles))
    return 0


if __name__ == "__main__":
    sys.exit(main())
