"""Échecs du coach. Leur message est destiné à l'utilisateur."""


class CoachError(Exception):
    """L'analyse a commencé mais n'a pas abouti."""


class CoachUnavailable(CoachError):
    """L'IA n'a pas pu répondre : compte non connecté, limite du forfait, réseau…"""


class CoachConflict(CoachError):
    """Demande refusée sans appeler l'IA."""
