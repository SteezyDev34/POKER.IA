from fastapi import FastAPI

from app.api import health

app = FastAPI(title="POKER.IA")
app.include_router(health.router)
