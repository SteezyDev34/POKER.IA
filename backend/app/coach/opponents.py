"""Profils des adversaires, donnés d'emblée : chaque appel d'outil évité fait gagner un aller-retour
avec le modèle."""

import json
from collections.abc import Iterable

from app.coach.agent import Conversation

# En dessous, un profil n'est qu'un indice : la moyenne des adversaires aide.
FEW_HANDS = 100


def present_opponents(conversation: Conversation, player_ids: Iterable[int]) -> str:
    """Ce que les outils savent des adversaires, noté dans le journal comme tout autre appel."""
    profiles, reliable = [], True
    for player_id in dict.fromkeys(player_ids):
        result = conversation.call_tool("get_player_profile", {"player_id": player_id})
        content = result.content if result.is_error else json.loads(result.content)
        profiles.append({"player_id": player_id, "profile": content})
        reliable = reliable and not result.is_error and content["hands"] >= FEW_HANDS
    parts = [
        "Profils des adversaires, tels que les renvoie get_player_profile :\n\n"
        f"{json.dumps(profiles, ensure_ascii=False)}"
    ]
    if not reliable:
        average = conversation.call_tool("get_average_opponent", {})
        parts.append(
            f"Moyenne des adversaires, telle que la renvoie get_average_opponent :\n\n"
            f"{average.content}"
        )
    parts.append(
        "Ne redemande pas ces données. S'il te faut calc_equity, fais tous les appels d'un coup, "
        "dans un seul tour et sans texte, puis réponds."
    )
    return "\n\n".join(parts)
