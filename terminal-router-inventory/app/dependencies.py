from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db_session
from app.google_oauth import GoogleOAuthProvider
from app.repository import DeviceRepository, GoogleUserRepository
from app.service import DeviceService, GoogleAuthService, InventoryService


def get_device_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> DeviceService:
    return DeviceService(DeviceRepository(db))


def get_inventory_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> InventoryService:
    return InventoryService(DeviceRepository(db))


def get_google_auth_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> GoogleAuthService:
    provider = GoogleOAuthProvider(
        settings.google_client_id,
        settings.google_client_secret,
        settings.google_redirect_uri,
    )
    return GoogleAuthService(provider, GoogleUserRepository(db))
