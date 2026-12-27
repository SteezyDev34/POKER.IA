from app.parsers.base import HandError

# Du bouton vers le premier joueur à parler.
FROM_BUTTON = ["BTN", "CO", "HJ", "LJ"]


def assign_positions(
    seats: list[int], button_seat: int, small_blind_seat: int | None, big_blind_seat: int
) -> dict[int, str]:
    """Donne la position de chaque siège qui participe au coup.

    Les noms se comptent depuis le bouton. Le premier à parler s'appelle UTG dès qu'il y a
    quatre joueurs hors blindes (UTG, HJ, CO, BTN en 6-max complet). Si le siège du bouton est
    vide, le dernier joueur avant les blindes est BTN, car il en joue le rôle. En duel, le
    joueur au bouton paie la petite blinde : il est BTN.
    """
    if big_blind_seat not in seats:
        raise HandError("la grosse blinde ne participe pas au coup")
    positions = {big_blind_seat: "BB"}
    if small_blind_seat is not None and small_blind_seat != button_seat:
        positions[small_blind_seat] = "SB"

    # Ordre de parole préflop : à partir du siège qui suit la grosse blinde.
    speaking = sorted(seats, key=lambda seat: (seat <= big_blind_seat, seat))
    others = [seat for seat in speaking if seat not in positions]
    if button_seat in others and others[-1] != button_seat:
        raise HandError("le bouton n'est pas juste avant les blindes")

    count = len(others)
    if count < 4:
        names = FROM_BUTTON[:count]
    else:
        late = FROM_BUTTON[: min(count - 1, 4)]
        early = [f"UTG+{rank}" if rank else "UTG" for rank in range(count - len(late))]
        names = late + early[::-1]
    positions.update(zip(reversed(others), names, strict=True))
    return positions
