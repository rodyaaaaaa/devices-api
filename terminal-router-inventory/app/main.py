from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.auth import auth_router
from app.database import engine
from app.router import inventory_router
from app.router import router as devices_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


app = FastAPI(title="Terminal and Router Inventory", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(devices_router)
app.include_router(inventory_router)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
