from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.equity.service import (
    DEFAULT_TRIALS,
    Equity,
    EquityError,
    PotOdds,
    calc_equity,
    pot_odds,
)

router = APIRouter(tags=["equity"])

Amount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=4)]


class EquityRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "hero": "Ah Kd",
                "villain_range": "QQ+, AKs, ATo-A8o",
                "board": "As 9c 4h",
                "pot": 15,
                "to_call": 5,
            }
        }
    )

    hero: str = Field(max_length=20, description="Les deux cartes du héros")
    villain_range: str = Field(max_length=10_000, description="Mains possibles de l'adversaire")
    board: str = Field("", max_length=40, description="Vide préflop, sinon 3, 4 ou 5 cartes")
    trials: int = Field(
        DEFAULT_TRIALS, ge=1_000, le=10_000_000, description="Tirages de la simulation préflop"
    )
    pot: Amount | None = Field(None, description="Pot, mise adverse comprise")
    to_call: Amount | None = Field(None, description="Montant à payer, dans la même unité")

    @model_validator(mode="after")
    def _pot_with_call(self) -> Self:
        if (self.pot is None) != (self.to_call is None):
            raise ValueError("pot et to_call vont ensemble")
        return self


class EquityResponse(BaseModel):
    equity: Equity
    # Absente si la demande ne donne ni pot ni montant à payer.
    pot_odds: PotOdds | None


@router.post("/equity", responses={status.HTTP_400_BAD_REQUEST: {"description": "Entrée invalide"}})
def compute_equity(request: EquityRequest) -> EquityResponse:
    """Calcule l'equity du héros contre une range et, si le pot est donné, la cote."""
    try:
        odds = None
        if request.pot is not None and request.to_call is not None:
            odds = pot_odds(request.pot, request.to_call)
        equity = calc_equity(request.hero, request.villain_range, request.board, request.trials)
    except EquityError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from error
    return EquityResponse(equity=equity, pot_odds=odds)
