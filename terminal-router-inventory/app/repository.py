from __future__ import annotations

from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Device, StockIssue, Supply, SupplyItem, User
from app.schemas import DeviceStatus, DeviceType


class DeviceConflict(Exception):
    pass


class InventoryConflict(Exception):
    pass


class OAuthAccountConflict(Exception):
    pass


class GoogleUserRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.db.get(User, user_id)

    async def get_by_google_id(self, google_id: str) -> User | None:
        return await self.db.scalar(select(User).where(User.google_id == google_id))

    async def get_by_email(self, email: str) -> User | None:
        return await self.db.scalar(select(User).where(User.email == email))

    async def create(self, google_id: str, email: str, name: str | None) -> User:
        user = User(google_id=google_id, email=email, name=name)
        self.db.add(user)
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            existing_user = await self.get_by_google_id(google_id)
            if existing_user is not None and existing_user.email == email:
                return existing_user
            raise OAuthAccountConflict from error
        await self.db.refresh(user)
        return user


class DeviceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list(
        self,
        device_type: DeviceType | None = None,
        status: DeviceStatus | None = None,
    ) -> list[Device]:
        statement = select(Device).order_by(Device.id)
        if device_type is not None:
            statement = statement.where(Device.device_type == device_type.value)
        if status is not None:
            statement = statement.where(Device.status == status.value)
        result = await self.db.scalars(statement)
        return list(result.all())

    async def get(self, device_id: int) -> Device | None:
        return await self.db.get(Device, device_id)

    async def create(self, values: dict[str, object]) -> Device:
        device = Device(**values)
        self.db.add(device)
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            raise DeviceConflict from error
        await self.db.refresh(device)
        return device

    async def update(self, device: Device, changes: dict[str, object]) -> Device:
        for field_name, value in changes.items():
            setattr(device, field_name, value)
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            raise DeviceConflict from error
        await self.db.refresh(device)
        return device

    async def delete(self, device: Device) -> None:
        has_issues = await self.db.scalar(
            select(StockIssue.id).where(StockIssue.device_id == device.id).limit(1)
        )
        if has_issues is not None:
            raise InventoryConflict("Cannot delete a device that has issue history")
        await self.db.delete(device)
        await self.db.commit()

    async def list_supplies(self) -> list[Supply]:
        result = await self.db.scalars(
            select(Supply).options(selectinload(Supply.items)).order_by(Supply.id)
        )
        return list(result.all())

    async def get_supply(self, supply_id: int) -> Supply | None:
        result = await self.db.scalars(
            select(Supply)
            .where(Supply.id == supply_id)
            .options(selectinload(Supply.items))
        )
        return result.first()

    async def create_supply(self, values: dict[str, object]) -> Supply:
        raw_items = values.get("items")
        if not isinstance(raw_items, list) or not all(
            isinstance(item, dict) for item in raw_items
        ):
            raise ValueError("Supply items must be a list of item objects")
        supply = Supply(**{key: value for key, value in values.items() if key != "items"})
        supply.items = [SupplyItem(**item) for item in raw_items]
        self.db.add(supply)
        await self.db.commit()
        result = await self.get_supply(supply.id)
        if result is None:
            raise RuntimeError("Created supply could not be loaded")
        return result

    async def update_supply(self, supply: Supply, changes: dict[str, object]) -> Supply:
        for field_name, value in changes.items():
            setattr(supply, field_name, value)
        await self.db.commit()
        result = await self.get_supply(supply.id)
        if result is None:
            raise RuntimeError("Updated supply could not be loaded")
        return result

    async def delete_supply(self, supply: Supply) -> None:
        item_ids = select(SupplyItem.id).where(SupplyItem.supply_id == supply.id)
        has_issues = await self.db.scalar(
            select(StockIssue.id).where(StockIssue.supply_item_id.in_(item_ids)).limit(1)
        )
        if has_issues is not None:
            raise InventoryConflict("Cannot delete a supply that has issue history")
        await self.db.delete(supply)
        await self.db.commit()

    async def get_supply_item(self, item_id: int) -> SupplyItem | None:
        return await self.db.get(SupplyItem, item_id)

    async def create_supply_item(
        self, supply_id: int, values: dict[str, object]
    ) -> SupplyItem | None:
        if await self.db.get(Supply, supply_id) is None:
            return None
        item = SupplyItem(supply_id=supply_id, **values)
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def update_supply_item(
        self, item: SupplyItem, changes: dict[str, object]
    ) -> SupplyItem:
        await self.db.scalar(
            select(SupplyItem).where(SupplyItem.id == item.id).with_for_update()
        )
        if "quantity" in changes:
            issued = await self.db.scalar(
                select(func.coalesce(func.sum(StockIssue.quantity), 0)).where(
                    StockIssue.supply_item_id == item.id,
                    StockIssue.returned_at.is_(None),
                )
            )
            if changes["quantity"] < issued:
                raise InventoryConflict("Quantity cannot be lower than currently issued stock")
        for field_name, value in changes.items():
            setattr(item, field_name, value)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def delete_supply_item(self, item: SupplyItem) -> None:
        has_issues = await self.db.scalar(
            select(StockIssue.id)
            .where(StockIssue.supply_item_id == item.id)
            .limit(1)
        )
        if has_issues is not None:
            raise InventoryConflict("Cannot delete a supply item that has issue history")
        await self.db.delete(item)
        await self.db.commit()

    async def list_issues(self) -> list[StockIssue]:
        result = await self.db.scalars(select(StockIssue).order_by(StockIssue.id))
        return list(result.all())

    async def get_issue(self, issue_id: int) -> StockIssue | None:
        return await self.db.get(StockIssue, issue_id)

    async def get_active_device_issue(self, device_id: int) -> StockIssue | None:
        result = await self.db.scalars(
            select(StockIssue).where(
                StockIssue.device_id == device_id,
                StockIssue.returned_at.is_(None),
            )
        )
        return result.first()

    async def create_issue(self, values: dict[str, object]) -> StockIssue | None:
        supply_item_id = values.get("supply_item_id")
        device_id = values.get("device_id")
        device = (
            await self.db.scalar(
                select(Device).where(Device.id == device_id).with_for_update()
            )
            if device_id is not None
            else None
        )
        if device_id is not None and device is None:
            return None
        item = (
            await self.db.scalar(
                select(SupplyItem)
                .where(SupplyItem.id == supply_item_id)
                .with_for_update()
            )
            if supply_item_id is not None
            else None
        )
        if supply_item_id is not None and item is None:
            return None
        if item is not None:
            available = await self._available_quantity(item.id)
            if values["quantity"] > available:
                raise InventoryConflict("Issue quantity exceeds available stock")
            if device is not None and (
                device.device_type != item.device_type
                or device.manufacturer != item.manufacturer
                or device.model != item.model
            ):
                raise InventoryConflict("Device does not match the selected supply item")
        if device is not None and device.issued_to is not None:
            raise InventoryConflict("Device is already issued")
        issue = StockIssue(**values)
        self.db.add(issue)
        if device is not None:
            issued_to = values.get("issued_to")
            issued_at = values.get("issued_at")
            if not isinstance(issued_to, str) or not isinstance(issued_at, datetime):
                raise ValueError("A device issue requires a recipient and issue date")
            device.issued_to = issued_to
            device.issued_at = issued_at
        await self.db.commit()
        await self.db.refresh(issue)
        return issue

    async def update_issue(
        self, issue: StockIssue, changes: dict[str, object]
    ) -> StockIssue:
        await self.db.scalar(
            select(StockIssue).where(StockIssue.id == issue.id).with_for_update()
        )
        quantity = changes.get("quantity", issue.quantity)
        if issue.device_id is not None and quantity != 1:
            raise InventoryConflict("A device issue quantity must be 1")
        returned_at = changes.get("returned_at", issue.returned_at)
        if issue.supply_item_id is not None and returned_at is None:
            available = await self._available_quantity(
                issue.supply_item_id, exclude_issue_id=issue.id
            )
            if quantity > available:
                raise InventoryConflict("Issue quantity exceeds available stock")
        for field_name, value in changes.items():
            setattr(issue, field_name, value)
        device = await self.db.get(Device, issue.device_id) if issue.device_id else None
        if device is not None:
            if issue.returned_at is None:
                device.issued_to = issue.issued_to
                device.issued_at = issue.issued_at
            else:
                device.issued_to = None
                device.issued_at = None
        await self.db.commit()
        await self.db.refresh(issue)
        return issue

    async def delete_issue(self, issue: StockIssue) -> None:
        if issue.device_id is not None and issue.returned_at is None:
            device = await self.db.get(Device, issue.device_id)
            if device is not None:
                device.issued_to = None
                device.issued_at = None
        await self.db.delete(issue)
        await self.db.commit()

    async def supply_stock_balance(self) -> list[dict[str, object]]:
        items = await self.db.scalars(
            select(SupplyItem).options(selectinload(SupplyItem.issues)).order_by(SupplyItem.id)
        )
        balances = []
        for item in items:
            issued = sum(
                issue.quantity for issue in item.issues if issue.returned_at is None
            )
            balances.append(
                {
                    "supply_item_id": item.id,
                    "supply_id": item.supply_id,
                    "device_type": item.device_type,
                    "manufacturer": item.manufacturer,
                    "model": item.model,
                    "quantity_received": item.quantity,
                    "quantity_issued": issued,
                    "quantity_available": item.quantity - issued,
                    "unit_price": item.unit_price,
                    "stock_value": item.unit_price * (item.quantity - issued),
                }
            )
        return balances

    async def device_stock_balance(self) -> list[dict[str, object]]:
        result = await self.db.execute(
            select(
                Device.device_type,
                func.count(Device.id).label("quantity"),
                func.coalesce(func.sum(Device.price), 0).label("total_value"),
                func.sum(case((Device.price.is_(None), 1), else_=0)).label(
                    "unpriced_count"
                ),
            )
            .where(Device.issued_to.is_(None))
            .group_by(Device.device_type)
        )
        return [
            {
                "device_type": row.device_type,
                "quantity": row.quantity,
                "total_value": row.total_value,
                "unpriced_count": row.unpriced_count,
            }
            for row in result.all()
        ]

    async def _available_quantity(
        self, item_id: int, exclude_issue_id: int | None = None
    ) -> int:
        item = await self.db.get(SupplyItem, item_id)
        if item is None:
            return 0
        statement = select(func.coalesce(func.sum(StockIssue.quantity), 0)).where(
            StockIssue.supply_item_id == item_id,
            StockIssue.returned_at.is_(None),
        )
        if exclude_issue_id is not None:
            statement = statement.where(StockIssue.id != exclude_issue_id)
        issued = await self.db.scalar(statement)
        return item.quantity - issued
