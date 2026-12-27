"""Coût estimé d'un appel à l'API Claude."""

from decimal import Decimal

from anthropic.types import Usage

# Dollars par million de tokens : entrée, écriture en cache (5 min), lecture du cache, sortie.
# Relevés le 2026-12-27 sur https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-opus-5-6": ("4", "5", "0.20", "20"),
    "claude-opus-5-5": ("4", "5", "0.20", "20"),
    "claude-sonnet-5-6": ("2", "2.50", "0.10", "10"),
    "claude-sonnet-5-5": ("2", "2.50", "0.10", "10"),
}


def estimate_cost(model: str, usage: Usage) -> Decimal | None:
    """Coût en dollars, ou None si le prix du modèle n'est pas connu."""
    prices = PRICES.get(model)
    if prices is None:
        return None
    tokens = (
        usage.input_tokens,
        usage.cache_creation_input_tokens or 0,
        usage.cache_read_input_tokens or 0,
        usage.output_tokens,
    )
    return sum(
        (count * Decimal(price) for count, price in zip(tokens, prices, strict=True)), Decimal(0)
    ) / Decimal(1_000_000)
