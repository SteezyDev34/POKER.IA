from fastapi import FastAPI

from app.api import coach, equity, hands, health, imports, ranges, simulator

app = FastAPI(title="POKER.IA")
app.include_router(health.router)
app.include_router(imports.router)
app.include_router(hands.router)
app.include_router(equity.router)
app.include_router(coach.router)
app.include_router(ranges.router)
app.include_router(simulator.router)
