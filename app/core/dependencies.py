from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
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
