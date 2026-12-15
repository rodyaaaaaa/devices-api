from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.modules.auth.google_oauth import GoogleOAuthProvider
from app.modules.auth.repositories import GoogleUserRepository
from app.modules.auth.services import GoogleAuthService
from app.modules.installations.repositories import InstallationRepository
from app.modules.installations.services import InstallationService
from app.modules.inventory.repositories import DeviceRepository
from app.modules.inventory.services import DeviceService, InventoryService


def get_device_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> DeviceService:
    return DeviceService(DeviceRepository(db))


def get_inventory_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> InventoryService:
    return InventoryService(DeviceRepository(db))


def get_installation_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> InstallationService:
    return InstallationService(InstallationRepository(db))


def get_google_auth_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> GoogleAuthService:
    provider = GoogleOAuthProvider(
        settings.google_client_id,
        settings.google_client_secret,
        settings.google_redirect_uri,
    )
    return GoogleAuthService(provider, GoogleUserRepository(db))
