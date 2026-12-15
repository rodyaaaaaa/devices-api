from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.installations.models import Installation
from app.modules.inventory.enums import DeviceStatus
from app.modules.inventory.models import Device, DeviceStatusHistory


class InstallationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def device_exists(self, device_id: int) -> bool:
        return await self.db.get(Device, device_id) is not None

    async def get_devices_for_update(self, device_ids: set[int]) -> dict[int, Device]:
        result = await self.db.scalars(
            select(Device)
            .where(Device.id.in_(device_ids))
            .order_by(Device.id)
            .with_for_update()
        )
        return {device.id: device for device in result.all()}

    async def list(self, device_id: int | None = None) -> list[Installation]:
        statement = select(Installation).order_by(Installation.id)
        if device_id is not None:
            statement = statement.where(Installation.device_id == device_id)
        result = await self.db.scalars(statement)
        return list(result.all())

    async def create(
        self,
        device: Device,
        router_id: int | None,
        values: dict[str, object],
    ) -> Installation:
        installation = Installation(
            device_id=device.id, router_id=router_id, **values
        )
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
