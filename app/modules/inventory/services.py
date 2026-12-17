from decimal import Decimal

from app.modules.inventory.enums import (
    DeviceSortBy,
    DeviceStatus,
    DeviceType,
    SortOrder,
)
from app.modules.inventory.lifecycle import (
    DeviceLifecycleError,
    validate_transition,
)
from app.modules.inventory.models import (
    BalanceTransaction,
    Device,
    DeviceStatusHistory,
    StockIssue,
    Supply,
    SupplyItem,
)
from app.modules.inventory.repositories import DeviceRepository
from app.modules.inventory.views import (
    BalanceDepositCreate,
    BalanceRead,
    DeviceCreate,
    DeviceIssueCreate,
    DeviceReturn,
    DeviceUpdate,
    ReceivedDeviceCreate,
    StockBalanceRead,
    StockIssueCreate,
    StockIssueUpdate,
    SupplyCreate,
    SupplyItemCreate,
    SupplyItemUpdate,
    SupplyStockBalanceRead,
    SupplyUpdate,
)


class DeviceService:
    def __init__(self, repository: DeviceRepository):
        self.repository = repository

    async def list_devices(
        self,
        device_type: DeviceType | None = None,
        status: DeviceStatus | None = None,
        sort_by: DeviceSortBy | None = None,
        order: SortOrder = SortOrder.ASC,
    ) -> list[Device]:
        return await self.repository.list(device_type, status, sort_by, order)

    async def get_device(self, device_id: int) -> Device | None:
        return await self.repository.get(device_id)

    async def create_device(self, payload: DeviceCreate) -> Device:
        values = payload.model_dump(mode="json")
        return await self.repository.create(values)

    async def update_device(self, device_id: int, payload: DeviceUpdate) -> Device | None:
        device = await self.repository.get_for_update(device_id)
        if device is None:
            return None
        changes = payload.model_dump(exclude_unset=True, mode="json")
        requested_status = changes.get("status")
        if requested_status is not None:
            validate_transition(device.status, requested_status, "patch")
        return await self.repository.update(device, changes)

    async def retire_device(self, device_id: int) -> Device | None:
        device = await self.repository.get_for_update(device_id)
        if device is None:
            return None
        if device.issued_to is not None:
            raise DeviceLifecycleError("Return the device before retiring it")
        validate_transition(device.status, DeviceStatus.RETIRED, "retire")
        return await self.repository.update(
            device,
            {"status": DeviceStatus.RETIRED.value},
            status_change_reason="Device retired",
        )

    async def delete_device(self, device_id: int) -> bool:
        device = await self.repository.get(device_id)
        if device is None:
            return False
        await self.repository.delete(device)
        return True

    async def device_status_history(
        self, device_id: int
    ) -> list[DeviceStatusHistory] | None:
        return await self.repository.list_device_status_history(device_id)


class InventoryService:
    def __init__(self, repository: DeviceRepository):
        self.repository = repository

    async def list_supplies(self) -> list[Supply]:
        return await self.repository.list_supplies()

    async def get_supply(self, supply_id: int) -> Supply | None:
        return await self.repository.get_supply(supply_id)

    async def create_supply(self, payload: SupplyCreate) -> Supply:
        values = payload.model_dump(exclude={"items"}, mode="python")
        values["items"] = [item.model_dump(mode="python") for item in payload.items]
        return await self.repository.create_supply(values)

    async def update_supply(
        self, supply_id: int, payload: SupplyUpdate
    ) -> Supply | None:
        supply = await self.repository.get_supply(supply_id)
        if supply is None:
            return None
        return await self.repository.update_supply(
            supply, payload.model_dump(exclude_unset=True, mode="python")
        )

    async def delete_supply(self, supply_id: int) -> bool:
        supply = await self.repository.get_supply(supply_id)
        if supply is None:
            return False
        await self.repository.delete_supply(supply)
        return True

    async def create_supply_item(
        self, supply_id: int, payload: SupplyItemCreate
    ) -> SupplyItem | None:
        values = payload.model_dump(mode="python")
        values["device_type"] = payload.device_type.value
        return await self.repository.create_supply_item(supply_id, values)

    async def register_received_device(
        self, supply_id: int, payload: ReceivedDeviceCreate
    ) -> Device | None:
        new_device_values = (
            payload.device.model_dump(mode="json")
            if payload.device is not None
            else None
        )
        return await self.repository.register_received_device(
            supply_id,
            payload.supply_item_id,
            payload.device_id,
            new_device_values,
        )

    async def get_supply_item(self, item_id: int) -> SupplyItem | None:
        return await self.repository.get_supply_item(item_id)

    async def update_supply_item(
        self, item_id: int, payload: SupplyItemUpdate
    ) -> SupplyItem | None:
        item = await self.repository.get_supply_item(item_id)
        if item is None:
            return None
        changes = payload.model_dump(exclude_unset=True, mode="python")
        if "device_type" in changes:
            changes["device_type"] = payload.device_type.value
        return await self.repository.update_supply_item(item, changes)

    async def delete_supply_item(self, item_id: int) -> bool:
        item = await self.repository.get_supply_item(item_id)
        if item is None:
            return False
        await self.repository.delete_supply_item(item)
        return True

    async def list_issues(self) -> list[StockIssue]:
        return await self.repository.list_issues()

    async def get_issue(self, issue_id: int) -> StockIssue | None:
        return await self.repository.get_issue(issue_id)

    async def create_issue(self, payload: StockIssueCreate) -> StockIssue | None:
        return await self.repository.create_issue(payload.model_dump(mode="python"))

    async def issue_device(
        self, device_id: int, payload: DeviceIssueCreate
    ) -> StockIssue | None:
        values = payload.model_dump(mode="python")
        values.update(device_id=device_id, returned_at=None)
        return await self.repository.create_issue(values)

    async def return_device(
        self, device_id: int, payload: DeviceReturn
    ) -> StockIssue | None:
        issue = await self.repository.get_active_device_issue(device_id)
        if issue is None:
            return None
        return await self.repository.update_issue(
            issue, {"returned_at": payload.returned_at}
        )

    async def update_issue(
        self, issue_id: int, payload: StockIssueUpdate
    ) -> StockIssue | None:
        issue = await self.repository.get_issue(issue_id)
        if issue is None:
            return None
        return await self.repository.update_issue(
            issue, payload.model_dump(exclude_unset=True, mode="python")
        )

    async def delete_issue(self, issue_id: int) -> bool:
        issue = await self.repository.get_issue(issue_id)
        if issue is None:
            return False
        await self.repository.delete_issue(issue)
        return True

    async def stock_balance(self) -> StockBalanceRead:
        totals = {
            device_type: {
                "device_type": device_type,
                "quantity": 0,
                "total_value": Decimal("0.00"),
                "unpriced_count": 0,
            }
            for device_type in DeviceType
        }
        for item in await self.repository.device_stock_balance():
            totals[DeviceType(item["device_type"])] = item
        by_device_type = [
            {
                **item,
                "device_type": DeviceType(item["device_type"]),
            }
            for item in totals.values()
        ]
        return StockBalanceRead(
            total_quantity=sum(item["quantity"] for item in by_device_type),
            total_value=sum(
                (item["total_value"] for item in by_device_type),
                start=Decimal("0.00"),
            ),
            unpriced_count=sum(item["unpriced_count"] for item in by_device_type),
            by_device_type=by_device_type,
        )

    async def supply_stock_balance(self) -> SupplyStockBalanceRead:
        items = await self.repository.supply_stock_balance()
        return SupplyStockBalanceRead(
            items=items,
            total_quantity=sum(item["quantity_available"] for item in items),
            total_value=sum(
                (item["stock_value"] for item in items),
                start=Decimal("0.00"),
            ),
        )

    async def balance(self) -> BalanceRead:
        balance = await self.repository.get_account_balance()
        device_balance = await self.stock_balance()
        supply_balance = await self.supply_stock_balance()
        return BalanceRead(
            amount=balance.amount,
            inventory_value=device_balance.total_value + supply_balance.total_value,
            unpriced_count=device_balance.unpriced_count,
        )

    async def list_balance_transactions(self) -> list[BalanceTransaction]:
        return await self.repository.list_balance_transactions()

    async def deposit_balance(
        self,
        payload: BalanceDepositCreate,
        created_by: int,
    ) -> BalanceTransaction:
        return await self.repository.deposit_balance(payload.amount, created_by)

    async def pay_supply(
        self,
        supply_id: int,
        created_by: int,
    ) -> Supply | None:
        return await self.repository.pay_supply(supply_id, created_by)
