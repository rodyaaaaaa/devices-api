from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.contexts.auth.presentation.router import auth_router
from app.contexts.installations.presentation.router import installation_router
from app.contexts.inventory.presentation.router import inventory_router
from app.contexts.inventory.presentation.router import router as devices_router
from app.contexts.shared.infrastructure.database import engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


app = FastAPI(title="Terminal and Router Inventory", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(devices_router)
app.include_router(inventory_router)
app.include_router(installation_router)


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
