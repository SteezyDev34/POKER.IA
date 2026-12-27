"""Contrôles de cohérence, communs à toutes les salles et lancés sur chaque main lue."""

from app.parsers.base import HandError
from app.parsers.model import ActionType, ParsedHand


def check_hand(hand: ParsedHand) -> None:
    """Lève HandError si la main est incohérente : mieux vaut l'écarter que fausser les stats."""
    invested = sum(player.invested for player in hand.players)
    collected = sum(player.collected for player in hand.players)
    if invested != hand.pot + hand.rake:
        raise HandError(f"mises ({invested}) différentes du pot plus rake ({hand.pot + hand.rake})")
    if collected != hand.pot:
        raise HandError(f"gains ({collected}) différents du pot ({hand.pot})")

    for player in hand.players:
        if player.invested > player.stack:
            raise HandError(f"siège {player.seat} : mise supérieure au stack")
        if len(player.cards) not in (0, 2):
            raise HandError(f"siège {player.seat} : {len(player.cards)} carte(s) au lieu de 2")

    if len(hand.board) not in (0, 3, 4, 5):
        raise HandError(f"board de {len(hand.board)} carte(s)")
    cards = [*hand.board, *(card for player in hand.players for card in player.cards)]
    if len(cards) != len(set(cards)):
        raise HandError("carte en double")

    folded = set()
    for action in hand.actions:
        if action.pseudo in folded:
            raise HandError("un joueur couché agit encore")
        if action.type is ActionType.FOLD:
            folded.add(action.pseudo)
