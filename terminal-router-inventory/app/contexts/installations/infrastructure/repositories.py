from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contexts.installations.domain.models import Installation
from app.contexts.inventory.domain.models import Device, DeviceStatusHistory
from app.contexts.inventory.domain.schemas import DeviceStatus
from app.contexts.inventory.infrastructure.repositories import InventoryConflict


class InstallationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def device_exists(self, device_id: int) -> bool:
        return await self.db.get(Device, device_id) is not None

    async def list(self, device_id: int | None = None) -> list[Installation]:
        statement = select(Installation).order_by(Installation.id)
        if device_id is not None:
            statement = statement.where(Installation.device_id == device_id)
        result = await self.db.scalars(statement)
        return list(result.all())

    async def create(
        self, device_id: int, values: dict[str, object]
    ) -> Installation | None:
        device = await self.db.scalar(
            select(Device).where(Device.id == device_id).with_for_update()
        )
        if device is None:
            return None
        if device.issued_to is not None or device.status not in {
            DeviceStatus.ACTIVE.value,
            DeviceStatus.STORAGE.value,
        }:
            raise InventoryConflict("Device is not available in stock for installation")
        installation = Installation(device_id=device_id, **values)
        self.db.add(installation)
        self.db.add(
            DeviceStatusHistory(
                device=device,
                previous_status=device.status,
                new_status=DeviceStatus.INSTALLED.value,
                changed_at=values["installed_at"],
                reason=f"Installed for {values['customer_name']}",
            )
        )
        device.status = DeviceStatus.INSTALLED.value
        await self.db.commit()
        await self.db.refresh(installation)
        return installation
