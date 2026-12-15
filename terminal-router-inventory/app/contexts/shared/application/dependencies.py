from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.contexts.auth.application.services import GoogleAuthService
from app.contexts.auth.infrastructure.google_oauth import GoogleOAuthProvider
from app.contexts.auth.infrastructure.repositories import GoogleUserRepository
from app.contexts.installations.application.services import InstallationService
from app.contexts.installations.infrastructure.repositories import InstallationRepository
from app.contexts.inventory.application.services import DeviceService, InventoryService
from app.contexts.inventory.infrastructure.repositories import DeviceRepository
from app.contexts.shared.infrastructure.config import settings
from app.contexts.shared.infrastructure.database import get_db_session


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
