from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.inventory.enums import (
    BalanceTransactionType,
    DeviceSortBy,
    DeviceStatus,
    DeviceType,
    SortOrder,
)
from app.modules.inventory.lifecycle import (
    validate_available_for_workflow,
    validate_transition,
)
from app.modules.inventory.models import (
    AccountBalance,
    BalanceTransaction,
    Device,
    DeviceStatusHistory,
    StockIssue,
    Supply,
    SupplyItem,
)


class DeviceConflict(Exception):
    pass


class InventoryConflict(Exception):
    pass


class DeviceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list(
        self,
        device_type: DeviceType | None = None,
        status: DeviceStatus | None = None,
        sort_by: DeviceSortBy | None = None,
        order: SortOrder = SortOrder.ASC,
    ) -> list[Device]:
        if sort_by is DeviceSortBy.MANUFACTURER:
            primary_order = (
                Device.manufacturer.desc()
                if order is SortOrder.DESC
                else Device.manufacturer.asc()
            )
            statement = select(Device).order_by(primary_order, Device.id)
        else:
            primary_order = Device.id.desc() if order is SortOrder.DESC else Device.id.asc()
            statement = select(Device).order_by(primary_order)
        if device_type is not None:
            statement = statement.where(Device.device_type == device_type.value)
        if status is not None:
            statement = statement.where(Device.status == status.value)
        result = await self.db.scalars(statement)
        return list(result.all())

    async def get(self, device_id: int) -> Device | None:
        return await self.db.get(Device, device_id)

    async def get_for_update(self, device_id: int) -> Device | None:
        return await self.db.scalar(
            select(Device).where(Device.id == device_id).with_for_update()
        )

    async def create(self, values: dict[str, object]) -> Device:
        device = Device(**values)
        self.db.add(device)
        try:
            await self.db.flush()
            self.db.add(
                DeviceStatusHistory(
                    device_id=device.id,
                    new_status=device.status,
                    reason="Device registered",
                )
            )
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            raise DeviceConflict from error
        await self.db.refresh(device)
        return device

    async def update(
        self,
        device: Device,
        changes: dict[str, object],
        *,
        status_change_reason: str = "Status changed",
    ) -> Device:
        if device.supply_item_id is not None and {
            "device_type",
            "manufacturer",
            "model",
        }.intersection(changes):
            raise InventoryConflict(
                "Device model details cannot change while linked to a supply item"
            )
        new_status = changes.get("status", device.status)
        if new_status != device.status:
            self.db.add(
                DeviceStatusHistory(
                    device=device,
                    previous_status=device.status,
                    new_status=new_status,
                    reason=status_change_reason,
                )
            )
        for field_name, value in changes.items():
            setattr(device, field_name, value)
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            raise DeviceConflict from error
        await self.db.refresh(device)
        return device

    async def list_device_status_history(
        self, device_id: int
    ) -> list[DeviceStatusHistory] | None:
        if await self.db.get(Device, device_id) is None:
            return None
        result = await self.db.scalars(
            select(DeviceStatusHistory)
            .where(DeviceStatusHistory.device_id == device_id)
            .order_by(DeviceStatusHistory.id)
        )
        return list(result.all())

    async def register_received_device(
        self,
        supply_id: int,
        supply_item_id: int,
        device_id: int | None,
        new_device_values: dict[str, object] | None,
    ) -> Device | None:
        item = await self.db.scalar(
            select(SupplyItem)
            .where(
                SupplyItem.id == supply_item_id,
                SupplyItem.supply_id == supply_id,
            )
            .with_for_update()
        )
        if item is None:
            return None

        registered_count = await self.db.scalar(
            select(func.count(Device.id)).where(Device.supply_item_id == item.id)
        )
        issued_bulk = await self._issued_quantity(item.id)
        if registered_count + issued_bulk >= item.quantity:
            raise InventoryConflict("Supply item quantity is already fully accounted for")

        if device_id is not None:
            device = await self.db.scalar(
                select(Device).where(Device.id == device_id).with_for_update()
            )
            if device is None:
                return None
            if device.supply_item_id is not None:
                raise InventoryConflict("Device is already linked to a supply item")
            if not self._matches_supply_item(device, item):
                raise InventoryConflict("Device does not match the selected supply item")
            validate_available_for_workflow(device.status, device.issued_to)
            device.supply_item_id = item.id
            if device.price is None:
                device.price = item.unit_price
            self.db.add(
                DeviceStatusHistory(
                    device=device,
                    previous_status=device.status,
                    new_status=device.status,
                    reason=f"Received in supply {supply_id}",
                )
            )
        else:
            if new_device_values is None:
                raise ValueError("New device data is required")
            if not self._matches_supply_values(new_device_values, item):
                raise InventoryConflict("Device does not match the selected supply item")
            device_values = dict(new_device_values)
            device_values["status"] = DeviceStatus.STORAGE.value
            if device_values.get("price") is None:
                device_values["price"] = item.unit_price
            device = Device(**device_values, supply_item_id=item.id)
            self.db.add(device)
            await self.db.flush()
            self.db.add(
                DeviceStatusHistory(
                    device=device,
                    new_status=DeviceStatus.STORAGE.value,
                    reason=f"Received in supply {supply_id}",
                )
            )
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            raise DeviceConflict from error
        await self.db.refresh(device)
        return device

    @staticmethod
    def _matches_supply_item(device: Device, item: SupplyItem) -> bool:
        return (
            device.device_type == item.device_type
            and device.manufacturer == item.manufacturer
            and device.model == item.model
        )

    @staticmethod
    def _matches_supply_values(
        values: dict[str, object], item: SupplyItem
    ) -> bool:
        return (
            values.get("device_type") == item.device_type
            and values.get("manufacturer") == item.manufacturer
            and values.get("model") == item.model
        )

    async def delete(self, device: Device) -> None:
        raise InventoryConflict(
            "Physical deletion is disabled; use the retirement workflow"
        )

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
        locked_supply = await self.db.scalar(
            select(Supply).where(Supply.id == supply.id).with_for_update()
        )
        if locked_supply is None:
            return
        if locked_supply.paid_at is not None:
            raise InventoryConflict("Cannot delete a paid supply")
        item_ids = select(SupplyItem.id).where(SupplyItem.supply_id == supply.id)
        has_issues = await self.db.scalar(
            select(StockIssue.id).where(StockIssue.supply_item_id.in_(item_ids)).limit(1)
        )
        if has_issues is not None:
            raise InventoryConflict("Cannot delete a supply that has issue history")
        has_devices = await self.db.scalar(
            select(Device.id).where(Device.supply_item_id.in_(item_ids)).limit(1)
        )
        if has_devices is not None:
            raise InventoryConflict("Cannot delete a supply linked to registered devices")
        await self.db.delete(supply)
        await self.db.commit()

    async def get_supply_item(self, item_id: int) -> SupplyItem | None:
        return await self.db.get(SupplyItem, item_id)

    async def create_supply_item(
        self, supply_id: int, values: dict[str, object]
    ) -> SupplyItem | None:
        supply = await self.db.scalar(
            select(Supply).where(Supply.id == supply_id).with_for_update()
        )
        if supply is None:
            return None
        if supply.paid_at is not None:
            raise InventoryConflict("Cannot change items on a paid supply")
        item = SupplyItem(supply_id=supply_id, **values)
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def update_supply_item(
        self, item: SupplyItem, changes: dict[str, object]
    ) -> SupplyItem:
        supply = await self.db.scalar(
            select(Supply)
            .where(Supply.id == item.supply_id)
            .with_for_update()
        )
        if supply is None:
            raise RuntimeError("Supply item has no associated supply")
        if supply.paid_at is not None:
            raise InventoryConflict("Cannot change items on a paid supply")
        await self.db.scalar(
            select(SupplyItem).where(SupplyItem.id == item.id).with_for_update()
        )
        if "quantity" in changes:
            devices_count = await self.db.scalar(
                select(func.count(Device.id)).where(Device.supply_item_id == item.id)
            )
            issued = await self._issued_quantity(item.id)
            if changes["quantity"] < devices_count + issued:
                raise InventoryConflict(
                    "Quantity cannot be lower than registered and issued stock"
                )
        if {"device_type", "manufacturer", "model"}.intersection(changes):
            has_devices = await self.db.scalar(
                select(Device.id).where(Device.supply_item_id == item.id).limit(1)
            )
            if has_devices is not None:
                raise InventoryConflict(
                    "Supply item model details cannot change while devices are linked"
                )
        for field_name, value in changes.items():
            setattr(item, field_name, value)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def delete_supply_item(self, item: SupplyItem) -> None:
        supply = await self.db.scalar(
            select(Supply)
            .where(Supply.id == item.supply_id)
            .with_for_update()
        )
        if supply is None:
            raise RuntimeError("Supply item has no associated supply")
        if supply.paid_at is not None:
            raise InventoryConflict("Cannot change items on a paid supply")
        has_issues = await self.db.scalar(
            select(StockIssue.id)
            .where(StockIssue.supply_item_id == item.id)
            .limit(1)
        )
        if has_issues is not None:
            raise InventoryConflict("Cannot delete a supply item that has issue history")
        has_devices = await self.db.scalar(
            select(Device.id).where(Device.supply_item_id == item.id).limit(1)
        )
        if has_devices is not None:
            raise InventoryConflict(
                "Cannot delete a supply item linked to registered devices"
            )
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
            is_linked_device = device is not None and device.supply_item_id == item.id
            if not is_linked_device:
                available = await self._available_quantity(item.id)
                if values["quantity"] > available:
                    raise InventoryConflict("Issue quantity exceeds available stock")
            if device is not None and (
                device.device_type != item.device_type
                or device.manufacturer != item.manufacturer
                or device.model != item.model
            ):
                raise InventoryConflict("Device does not match the selected supply item")
        if device is not None:
            validate_available_for_workflow(device.status, device.issued_to)
            validate_transition(device.status, DeviceStatus.ISSUED, "issue")
            issue_values = dict(values)
            issue_values["previous_status"] = device.status
            issue = StockIssue(**issue_values)
        else:
            issue = StockIssue(**values)
        self.db.add(issue)
        if device is not None:
            issued_to = values.get("issued_to")
            issued_at = values.get("issued_at")
            if not isinstance(issued_to, str) or not isinstance(issued_at, datetime):
                raise ValueError("A device issue requires a recipient and issue date")
            device.issued_to = issued_to
            device.issued_at = issued_at
            self.db.add(
                DeviceStatusHistory(
                    device=device,
                    previous_status=device.status,
                    new_status=DeviceStatus.ISSUED.value,
                    changed_at=issued_at,
                    reason=f"Issued to {issued_to}",
                )
            )
            device.status = DeviceStatus.ISSUED.value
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
        old_returned_at = issue.returned_at
        returned_at = changes.get("returned_at", old_returned_at)
        linked_device = (
            issue.device_id is not None
            and issue.device_id
            == await self.db.scalar(
                select(Device.id).where(
                    Device.id == issue.device_id,
                    Device.supply_item_id == issue.supply_item_id,
                )
            )
        )
        if issue.supply_item_id is not None and returned_at is None and not linked_device:
            available = await self._available_quantity(
                issue.supply_item_id, exclude_issue_id=issue.id
            )
            if quantity > available:
                raise InventoryConflict("Issue quantity exceeds available stock")
        device = (
            await self.db.scalar(
                select(Device).where(Device.id == issue.device_id).with_for_update()
            )
            if issue.device_id is not None
            else None
        )
        if old_returned_at is not None and returned_at is None and device is not None:
            validate_available_for_workflow(device.status, device.issued_to)
            active_issue = await self.db.scalar(
                select(StockIssue.id).where(
                    StockIssue.device_id == device.id,
                    StockIssue.returned_at.is_(None),
                    StockIssue.id != issue.id,
                )
            )
            if active_issue is not None:
                raise InventoryConflict("Device already has an active issue")
        for field_name, value in changes.items():
            setattr(issue, field_name, value)
        if device is not None:
            if issue.returned_at is None:
                device.issued_to = issue.issued_to
                device.issued_at = issue.issued_at
            else:
                device.issued_to = None
                device.issued_at = None
            if (old_returned_at is None) != (returned_at is None):
                new_status = (
                    DeviceStatus.ISSUED.value
                    if old_returned_at is not None
                    else issue.previous_status or DeviceStatus.ACTIVE.value
                )
                validate_transition(
                    device.status,
                    new_status,
                    "reopen_issue" if old_returned_at is not None else "return",
                )
                self.db.add(
                    DeviceStatusHistory(
                        device=device,
                        previous_status=device.status,
                        new_status=new_status,
                        changed_at=issue.issued_at if old_returned_at is not None else returned_at,
                        reason=(
                            "Issue reopened"
                            if old_returned_at is not None
                            else "Device returned"
                        ),
                    )
                )
                device.status = new_status
        await self.db.commit()
        await self.db.refresh(issue)
        return issue

    async def delete_issue(self, issue: StockIssue) -> None:
        if issue.device_id is not None and issue.returned_at is None:
            device = await self.db.get(Device, issue.device_id)
            if device is not None:
                device.issued_to = None
                device.issued_at = None
                if issue.returned_at is None:
                    restored_status = issue.previous_status or DeviceStatus.ACTIVE.value
                    validate_transition(device.status, restored_status, "return")
                    self.db.add(
                        DeviceStatusHistory(
                            device=device,
                            previous_status=device.status,
                            new_status=restored_status,
                            reason="Issue cancelled",
                        )
                    )
                    device.status = restored_status
        await self.db.delete(issue)
        await self.db.commit()

    async def supply_stock_balance(self) -> list[dict[str, object]]:
        registered_devices = (
            select(
                Device.supply_item_id.label("supply_item_id"),
                func.count(Device.id).label("quantity"),
            )
            .where(Device.supply_item_id.is_not(None))
            .group_by(Device.supply_item_id)
            .subquery()
        )
        unregistered_issues = (
            select(
                StockIssue.supply_item_id.label("supply_item_id"),
                func.sum(StockIssue.quantity).label("quantity"),
            )
            .where(
                StockIssue.supply_item_id.is_not(None),
                StockIssue.returned_at.is_(None),
                or_(
                    StockIssue.device_id.is_(None),
                    StockIssue.device_id.not_in(
                        select(Device.id).where(
                            Device.supply_item_id == StockIssue.supply_item_id
                        )
                    ),
                ),
            )
            .group_by(StockIssue.supply_item_id)
            .subquery()
        )
        result = await self.db.execute(
            select(
                SupplyItem,
                func.coalesce(registered_devices.c.quantity, 0).label(
                    "registered_quantity"
                ),
                func.coalesce(unregistered_issues.c.quantity, 0).label(
                    "unregistered_issued_quantity"
                ),
            )
            .outerjoin(
                registered_devices,
                registered_devices.c.supply_item_id == SupplyItem.id,
            )
            .outerjoin(
                unregistered_issues,
                unregistered_issues.c.supply_item_id == SupplyItem.id,
            )
            .order_by(SupplyItem.id)
        )
        balances = []
        for item, registered, unregistered_issued in result.all():
            available = item.quantity - int(registered) - int(unregistered_issued)
            issued = item.quantity - available
            balances.append(
                {
                    "supply_item_id": item.id,
                    "supply_id": item.supply_id,
                    "device_type": item.device_type,
                    "manufacturer": item.manufacturer,
                    "model": item.model,
                    "quantity_received": item.quantity,
                    "quantity_issued": issued,
                    "quantity_available": available,
                    "unit_price": item.unit_price,
                    "stock_value": item.unit_price * available,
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
            .where(
                Device.issued_to.is_(None),
                Device.status.in_(
                    [DeviceStatus.ACTIVE.value, DeviceStatus.STORAGE.value]
                ),
            )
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

    async def get_account_balance(self) -> AccountBalance:
        balance = await self.db.get(AccountBalance, 1)
        if balance is None:
            raise RuntimeError("Account balance is not initialized")
        return balance

    async def list_balance_transactions(self) -> list[BalanceTransaction]:
        result = await self.db.scalars(
            select(BalanceTransaction).order_by(
                BalanceTransaction.created_at.desc(),
                BalanceTransaction.id.desc(),
            )
        )
        return list(result.all())

    async def deposit_balance(
        self,
        amount: Decimal,
        created_by: int,
    ) -> BalanceTransaction:
        balance = await self.db.scalar(
            select(AccountBalance)
            .where(AccountBalance.id == 1)
            .with_for_update()
        )
        if balance is None:
            raise RuntimeError("Account balance is not initialized")
        balance.amount += amount
        transaction = BalanceTransaction(
            amount=amount,
            transaction_type=BalanceTransactionType.DEPOSIT,
            created_by=created_by,
        )
        self.db.add(transaction)
        await self.db.commit()
        await self.db.refresh(transaction)
        return transaction

    async def pay_supply(
        self,
        supply_id: int,
        created_by: int,
    ) -> Supply | None:
        balance = await self.db.scalar(
            select(AccountBalance)
            .where(AccountBalance.id == 1)
            .with_for_update()
        )
        if balance is None:
            raise RuntimeError("Account balance is not initialized")
        supply = await self.db.scalar(
            select(Supply)
            .where(Supply.id == supply_id)
            .options(selectinload(Supply.items))
            .with_for_update(of=Supply)
        )
        if supply is None:
            return None
        if supply.paid_at is not None:
            raise InventoryConflict("Supply has already been paid")

        total_price = supply.total_price
        if balance.amount < total_price:
            raise InventoryConflict("Insufficient balance")

        balance.amount -= total_price
        supply.paid_at = datetime.now(timezone.utc)
        self.db.add(
            BalanceTransaction(
                amount=-total_price,
                transaction_type=BalanceTransactionType.SUPPLY_PAYMENT,
                supply_id=supply.id,
                created_by=created_by,
            )
        )
        await self.db.commit()
        paid_supply = await self.get_supply(supply.id)
        if paid_supply is None:
            raise RuntimeError("Paid supply could not be loaded")
        return paid_supply

    async def _available_quantity(
        self, item_id: int, exclude_issue_id: int | None = None
    ) -> int:
        item = await self.db.get(SupplyItem, item_id)
        if item is None:
            return 0
        registered = await self.db.scalar(
            select(func.count(Device.id)).where(Device.supply_item_id == item_id)
        )
        issued = await self._issued_quantity(item_id, exclude_issue_id)
        return item.quantity - registered - issued

    async def _issued_quantity(
        self,
        item_id: int,
        exclude_issue_id: int | None = None,
    ) -> int:
        registered_devices = select(Device.id).where(Device.supply_item_id == item_id)
        statement = select(func.coalesce(func.sum(StockIssue.quantity), 0)).where(
            StockIssue.supply_item_id == item_id,
            StockIssue.returned_at.is_(None),
        )
        statement = statement.where(
            or_(
                StockIssue.device_id.is_(None),
                StockIssue.device_id.not_in(registered_devices),
            )
        )
        if exclude_issue_id is not None:
            statement = statement.where(StockIssue.id != exclude_issue_id)
        return int(await self.db.scalar(statement))
