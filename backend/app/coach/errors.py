"""Échecs du coach. Leur message est destiné à l'utilisateur."""


class CoachError(Exception):
    """L'analyse a commencé mais n'a pas abouti."""


class CoachUnavailable(CoachError):
    """L'IA n'a pas pu répondre : clé absente ou refusée, réseau, service saturé…"""


class CoachConflict(CoachError):
    """Demande refusée avant tout appel payant."""
