from fastapi import APIRouter

from app.ranges.service import RangeBook, range_book

router = APIRouter(tags=["ranges"])


@router.get("/ranges")
def read_ranges() -> RangeBook:
    """Donne les mains à jouer préflop, par position."""
    return range_book()
