from app.modules.installations.errors import InstallationRuleViolation
from app.modules.installations.models import Installation
from app.modules.installations.repositories import InstallationRepository
from app.modules.installations.views import InstallationCreate
from app.modules.inventory.enums import DeviceStatus, DeviceType
from app.modules.inventory.lifecycle import (
    validate_available_for_workflow,
    validate_transition,
)


class InstallationService:
    def __init__(self, repository: InstallationRepository):
        self.repository = repository

    async def list_installations(
        self, device_id: int | None = None
    ) -> list[Installation]:
        return await self.repository.list(device_id)

    async def device_exists(self, device_id: int) -> bool:
        return await self.repository.device_exists(device_id)

    async def install_device(
        self, device_id: int, payload: InstallationCreate
    ) -> Installation | None:
        device_ids = {device_id}
        if payload.router_id is not None:
            device_ids.add(payload.router_id)
        devices = await self.repository.get_devices_for_update(device_ids)
        device = devices.get(device_id)
        if device is None:
            return None

        validate_available_for_workflow(device.status, device.issued_to)
        validate_transition(device.status, DeviceStatus.INSTALLED, "install")

        if payload.router_id is not None:
            router = devices.get(payload.router_id)
            if router is None:
                return None
            if device.device_type != DeviceType.TERMINAL.value:
                raise InstallationRuleViolation(
                    "Only a terminal can be linked to an installed router"
                )
            if router.device_type != DeviceType.ROUTER.value:
                raise InstallationRuleViolation("router_id must reference a router")
            if router.status != DeviceStatus.INSTALLED.value:
                raise InstallationRuleViolation("The linked router must be installed")

        values = payload.model_dump(mode="python", exclude={"router_id"})
        return await self.repository.create(device, payload.router_id, values)
