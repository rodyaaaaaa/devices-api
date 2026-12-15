from app.contexts.installations.domain.models import Installation
from app.contexts.installations.domain.schemas import InstallationCreate
from app.contexts.installations.infrastructure.repositories import InstallationRepository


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
        return await self.repository.create(
            device_id, payload.model_dump(mode="python")
        )
