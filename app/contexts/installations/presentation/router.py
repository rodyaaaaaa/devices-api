from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.contexts.auth.presentation.router import get_current_user
from app.contexts.installations.application.services import InstallationService
from app.contexts.installations.domain.schemas import InstallationCreate, InstallationRead
from app.contexts.inventory.infrastructure.repositories import InventoryConflict
from app.contexts.shared.application.dependencies import get_installation_service

installation_router = APIRouter(
    tags=["installations"],
    dependencies=[Depends(get_current_user)],
)


@installation_router.post(
    "/devices/{device_id}/installations",
    response_model=InstallationRead,
    status_code=status.HTTP_201_CREATED,
)
async def install_device(
    device_id: int,
    payload: InstallationCreate,
    service: Annotated[InstallationService, Depends(get_installation_service)],
) -> InstallationRead:
    try:
        installation = await service.install_device(device_id, payload)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if installation is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return installation


@installation_router.get(
    "/devices/{device_id}/installations", response_model=list[InstallationRead]
)
async def list_device_installations(
    device_id: int,
    service: Annotated[InstallationService, Depends(get_installation_service)],
) -> list[InstallationRead]:
    installations = await service.list_installations(device_id)
    if not installations and not await service.device_exists(device_id):
        raise HTTPException(status_code=404, detail="Device not found")
    return installations


@installation_router.get("/installations/", response_model=list[InstallationRead])
async def list_installations(
    service: Annotated[InstallationService, Depends(get_installation_service)],
) -> list[InstallationRead]:
    return await service.list_installations()
