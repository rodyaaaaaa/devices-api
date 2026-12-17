from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.dependencies import (
    get_device_service,
    get_inventory_service,
)
from app.modules.auth.controllers import get_current_user
from app.modules.auth.models import User
from app.modules.inventory.enums import DeviceSortBy, SortOrder
from app.modules.inventory.lifecycle import DeviceLifecycleError
from app.modules.inventory.repositories import (
    DeviceConflict,
    InventoryConflict,
)
from app.modules.inventory.services import DeviceService, InventoryService
from app.modules.inventory.views import (
    BalanceDepositCreate,
    BalanceRead,
    BalanceTransactionRead,
    DeviceCreate,
    DeviceIssueCreate,
    DeviceRead,
    DeviceReturn,
    DeviceStatus,
    DeviceStatusHistoryRead,
    DeviceType,
    DeviceUpdate,
    ReceivedDeviceCreate,
    StockBalanceRead,
    StockIssueCreate,
    StockIssueRead,
    StockIssueUpdate,
    SupplyCreate,
    SupplyItemCreate,
    SupplyItemRead,
    SupplyItemUpdate,
    SupplyRead,
    SupplyStockBalanceRead,
    SupplyUpdate,
)

router = APIRouter(
    prefix="/devices",
    tags=["devices"],
    dependencies=[Depends(get_current_user)],
)
inventory_router = APIRouter(
    tags=["inventory"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/", response_model=list[DeviceRead])
async def list_devices(
    service: Annotated[DeviceService, Depends(get_device_service)],
    device_type: DeviceType | None = Query(default=None),
    device_status: DeviceStatus | None = Query(default=None, alias="status"),
    sort_by: DeviceSortBy | None = Query(default=None),
    order: SortOrder = Query(default=SortOrder.ASC),
) -> list[DeviceRead]:
    return await service.list_devices(device_type, device_status, sort_by, order)


@router.post("/", response_model=DeviceRead, status_code=status.HTTP_201_CREATED)
async def create_device(
    payload: DeviceCreate,
    service: Annotated[DeviceService, Depends(get_device_service)],
) -> DeviceRead:
    try:
        return await service.create_device(payload)
    except DeviceConflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Inventory number or serial number already exists",
        ) from None


@router.get("/{device_id}", response_model=DeviceRead)
async def get_device(
    device_id: int,
    service: Annotated[DeviceService, Depends(get_device_service)],
) -> DeviceRead:
    device = await service.get_device(device_id)
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return device


@router.patch("/{device_id}", response_model=DeviceRead)
async def update_device(
    device_id: int,
    payload: DeviceUpdate,
    service: Annotated[DeviceService, Depends(get_device_service)],
) -> DeviceRead:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide at least one field to update",
        )
    try:
        device = await service.update_device(device_id, payload)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except DeviceConflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Inventory number or serial number already exists",
        ) from None
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return device


@router.delete("/{device_id}", status_code=status.HTTP_409_CONFLICT)
async def delete_device(
    device_id: int,
    service: Annotated[DeviceService, Depends(get_device_service)],
) -> Response:
    try:
        deleted = await service.delete_device(device_id)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Physical deletion is disabled; use the retirement workflow",
    )


@router.post("/{device_id}/retire", response_model=DeviceRead)
async def retire_device(
    device_id: int,
    service: Annotated[DeviceService, Depends(get_device_service)],
) -> DeviceRead:
    try:
        device = await service.retire_device(device_id)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


@router.get(
    "/{device_id}/status-history", response_model=list[DeviceStatusHistoryRead]
)
async def device_status_history(
    device_id: int,
    service: Annotated[DeviceService, Depends(get_device_service)],
) -> list[DeviceStatusHistoryRead]:
    history = await service.device_status_history(device_id)
    if history is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return history


@router.post("/{device_id}/issue", response_model=StockIssueRead, status_code=201)
async def issue_device(
    device_id: int,
    payload: DeviceIssueCreate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> StockIssueRead:
    try:
        issue = await service.issue_device(device_id, payload)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if issue is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return issue


@router.post("/{device_id}/return", response_model=StockIssueRead)
async def return_device(
    device_id: int,
    payload: DeviceReturn,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> StockIssueRead:
    try:
        issue = await service.return_device(device_id, payload)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if issue is None:
        raise HTTPException(status_code=404, detail="No active issue for this device")
    return issue


@inventory_router.get("/supplies/", response_model=list[SupplyRead])
async def list_supplies(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> list[SupplyRead]:
    return await service.list_supplies()


@inventory_router.post("/supplies/", response_model=SupplyRead, status_code=201)
async def create_supply(
    payload: SupplyCreate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyRead:
    return await service.create_supply(payload)


@inventory_router.get("/supplies/{supply_id}", response_model=SupplyRead)
async def get_supply(
    supply_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyRead:
    supply = await service.get_supply(supply_id)
    if supply is None:
        raise HTTPException(status_code=404, detail="Supply not found")
    return supply


@inventory_router.post("/supplies/{supply_id}/pay", response_model=SupplyRead)
async def pay_supply(
    supply_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> SupplyRead:
    try:
        supply = await service.pay_supply(supply_id, user.id)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if supply is None:
        raise HTTPException(status_code=404, detail="Supply not found")
    return supply


@inventory_router.patch("/supplies/{supply_id}", response_model=SupplyRead)
async def update_supply(
    supply_id: int,
    payload: SupplyUpdate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyRead:
    if not payload.model_fields_set:
        raise HTTPException(status_code=422, detail="Provide at least one field to update")
    supply = await service.update_supply(supply_id, payload)
    if supply is None:
        raise HTTPException(status_code=404, detail="Supply not found")
    return supply


@inventory_router.delete("/supplies/{supply_id}", status_code=204)
async def delete_supply(
    supply_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> Response:
    try:
        deleted = await service.delete_supply(supply_id)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Supply not found")
    return Response(status_code=204)


@inventory_router.post(
    "/supplies/{supply_id}/items", response_model=SupplyItemRead, status_code=201
)
async def create_supply_item(
    supply_id: int,
    payload: SupplyItemCreate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyItemRead:
    try:
        item = await service.create_supply_item(supply_id, payload)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if item is None:
        raise HTTPException(status_code=404, detail="Supply not found")
    return item


@inventory_router.post(
    "/supplies/{supply_id}/devices", response_model=DeviceRead, status_code=201
)
async def register_received_device(
    supply_id: int,
    payload: ReceivedDeviceCreate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> DeviceRead:
    try:
        device = await service.register_received_device(supply_id, payload)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except DeviceConflict:
        raise HTTPException(
            status_code=409,
            detail="Inventory number or serial number already exists",
        ) from None
    if device is None:
        raise HTTPException(
            status_code=404, detail="Supply, supply item, or device not found"
        )
    return device


@inventory_router.patch("/supply-items/{item_id}", response_model=SupplyItemRead)
async def update_supply_item(
    item_id: int,
    payload: SupplyItemUpdate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyItemRead:
    if not payload.model_fields_set:
        raise HTTPException(status_code=422, detail="Provide at least one field to update")
    try:
        item = await service.update_supply_item(item_id, payload)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if item is None:
        raise HTTPException(status_code=404, detail="Supply item not found")
    return item


@inventory_router.get("/supply-items/{item_id}", response_model=SupplyItemRead)
async def get_supply_item(
    item_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyItemRead:
    item = await service.get_supply_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Supply item not found")
    return item


@inventory_router.delete("/supply-items/{item_id}", status_code=204)
async def delete_supply_item(
    item_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> Response:
    try:
        deleted = await service.delete_supply_item(item_id)
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Supply item not found")
    return Response(status_code=204)


@inventory_router.get("/stock/balance", response_model=StockBalanceRead)
async def stock_balance(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> StockBalanceRead:
    return await service.stock_balance()


@inventory_router.get("/finance/balance", response_model=BalanceRead)
async def finance_balance(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> BalanceRead:
    return await service.balance()


@inventory_router.get(
    "/finance/transactions",
    response_model=list[BalanceTransactionRead],
)
async def finance_transactions(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> list[BalanceTransactionRead]:
    return await service.list_balance_transactions()


@inventory_router.post(
    "/finance/deposits",
    response_model=BalanceTransactionRead,
    status_code=status.HTTP_201_CREATED,
)
async def deposit_balance(
    payload: BalanceDepositCreate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    user: Annotated[User, Depends(get_current_user)],
) -> BalanceTransactionRead:
    return await service.deposit_balance(payload, user.id)


@inventory_router.get("/stock/supplies/balance", response_model=SupplyStockBalanceRead)
async def supply_stock_balance(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> SupplyStockBalanceRead:
    return await service.supply_stock_balance()


@inventory_router.get("/stock/issues", response_model=list[StockIssueRead])
async def list_issues(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> list[StockIssueRead]:
    return await service.list_issues()


@inventory_router.post("/stock/issues", response_model=StockIssueRead, status_code=201)
async def create_issue(
    payload: StockIssueCreate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> StockIssueRead:
    try:
        issue = await service.create_issue(payload)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if issue is None:
        raise HTTPException(status_code=404, detail="Supply item or device not found")
    return issue


@inventory_router.get("/stock/issues/{issue_id}", response_model=StockIssueRead)
async def get_issue(
    issue_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> StockIssueRead:
    issue = await service.get_issue(issue_id)
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    return issue


@inventory_router.patch("/stock/issues/{issue_id}", response_model=StockIssueRead)
async def update_issue(
    issue_id: int,
    payload: StockIssueUpdate,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> StockIssueRead:
    if not payload.model_fields_set:
        raise HTTPException(status_code=422, detail="Provide at least one field to update")
    try:
        issue = await service.update_issue(issue_id, payload)
    except DeviceLifecycleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except InventoryConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    return issue


@inventory_router.delete("/stock/issues/{issue_id}", status_code=204)
async def delete_issue(
    issue_id: int,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> Response:
    if not await service.delete_issue(issue_id):
        raise HTTPException(status_code=404, detail="Issue not found")
    return Response(status_code=204)
