from datetime import datetime, timezone
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import Base
from app.modules.inventory.models import Device, StockIssue, Supply, SupplyItem
from app.modules.inventory.repositories import DeviceRepository


@pytest.mark.asyncio
async def test_device_crud_and_filters(client: AsyncClient) -> None:
    response = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-001",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "XR-100",
            "status": "active",
            "serial_number": "SN-001",
            "ip_address": "192.168.1.1",
        },
    )
    assert response.status_code == 201
    device_id = response.json()["id"]
    assert response.json()["ip_address"] == "192.168.1.1"

    filtered = await client.get("/devices/", params={"device_type": "router", "status": "active"})
    assert filtered.status_code == 200
    assert [device["id"] for device in filtered.json()] == [device_id]
    assert (await client.get(f"/devices/{device_id}")).status_code == 200
    for workflow_status in ("issued", "installed", "retired"):
        response = await client.patch(
            f"/devices/{device_id}", json={"status": workflow_status}
        )
        assert response.status_code == 422

    updated = await client.patch(f"/devices/{device_id}", json={"status": "repair"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "repair"

    retired = await client.post(f"/devices/{device_id}/retire")
    assert retired.status_code == 200
    assert retired.json()["status"] == "retired"
    deleted = await client.delete(f"/devices/{device_id}")
    assert deleted.status_code == 409
    assert (await client.get(f"/devices/{device_id}")).status_code == 200
    restored = await client.patch(f"/devices/{device_id}", json={"status": "active"})
    assert restored.status_code == 409
    duplicate = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-001",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "XR-100",
            "status": "active",
        },
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_duplicate_inventory_number_returns_conflict(client: AsyncClient) -> None:
    payload = {
        "inventory_number": "INV-001",
        "device_type": "terminal",
        "manufacturer": "Example",
        "model": "T-1",
        "status": "active",
    }
    assert (await client.post("/devices/", json=payload)).status_code == 201
    duplicate = await client.post(
        "/devices/",
        json={**payload, "device_type": "router", "model": "R-1"},
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_supply_issue_and_stock_balance(client: AsyncClient) -> None:
    created = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "document_number": "INV-2026-01",
            "supplied_at": "2026-12-14T10:00:00Z",
            "items": [
                {
                    "device_type": "terminal",
                    "manufacturer": "Example",
                    "model": "T-1",
                    "quantity": 5,
                    "unit_price": "120.50",
                }
            ],
        },
    )
    assert created.status_code == 201
    supply_id = created.json()["id"]
    item_id = created.json()["items"][0]["id"]

    issued = await client.post(
        "/stock/issues",
        json={
            "supply_item_id": item_id,
            "quantity": 2,
            "issued_to": "Иван Иванов",
            "issued_at": "2026-12-14T11:00:00Z",
        },
    )
    assert issued.status_code == 201
    issue_id = issued.json()["id"]
    balance = (await client.get("/stock/supplies/balance")).json()
    assert balance["total_quantity"] == 3
    assert balance["total_value"] == "361.50"

    oversubscribed = await client.post(
        "/stock/issues",
        json={
            "supply_item_id": item_id,
            "quantity": 4,
            "issued_to": "Петр Петров",
            "issued_at": "2026-12-14T12:00:00Z",
        },
    )
    assert oversubscribed.status_code == 409

    returned = await client.patch(
        f"/stock/issues/{issue_id}",
        json={"returned_at": "2026-12-14T13:00:00Z"},
    )
    assert returned.status_code == 200
    balance = (await client.get("/stock/supplies/balance")).json()
    assert balance["total_quantity"] == 5
    assert balance["total_value"] == "602.50"

    updated = await client.patch(
        f"/supplies/{supply_id}", json={"supplier": "Updated supplier"}
    )
    assert updated.status_code == 200
    assert updated.json()["supplier"] == "Updated supplier"
    assert (await client.delete(f"/supplies/{supply_id}")).status_code == 409
    assert (await client.delete(f"/stock/issues/{issue_id}")).status_code == 204
    assert (await client.delete(f"/supplies/{supply_id}")).status_code == 204


@pytest.mark.asyncio
async def test_device_price_and_issue_return(client: AsyncClient) -> None:
    created = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-TERM-1",
            "device_type": "terminal",
            "manufacturer": "Example",
            "model": "T-1",
            "status": "active",
            "price": "250.75",
        },
    )
    assert created.status_code == 201
    device_id = created.json()["id"]
    assert created.json()["price"] == "250.75"
    assert created.json()["is_in_stock"] is True
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-14T10:00:00Z",
            "items": [
                {
                    "device_type": "terminal",
                    "manufacturer": "Example",
                    "model": "T-1",
                    "quantity": 1,
                    "unit_price": "250.75",
                }
            ],
        },
    )
    assert supply.status_code == 201
    item_id = supply.json()["items"][0]["id"]
    balance = (await client.get("/stock/balance")).json()
    assert balance["total_quantity"] == 1
    assert balance["total_value"] == "250.75"
    assert balance["by_device_type"][0]["device_type"] == "terminal"

    issued = await client.post(
        f"/devices/{device_id}/issue",
        json={
            "issued_to": "Анна Смирнова",
            "issued_at": "2026-12-14T11:00:00Z",
            "quantity": 1,
            "supply_item_id": item_id,
        },
    )
    assert issued.status_code == 201
    assert issued.json()["supply_item_id"] == item_id
    assert (await client.get("/stock/balance")).json()["total_quantity"] == 0
    issued_installed_device = await client.post(
        f"/devices/{device_id}/issue",
        json={
            "issued_to": "Another receiver",
            "issued_at": "2026-12-14T11:30:00Z",
            "quantity": 1,
        },
    )
    assert issued_installed_device.status_code == 409
    assert (await client.get("/stock/supplies/balance")).json()["total_quantity"] == 0
    assert (await client.delete(f"/devices/{device_id}")).status_code == 409
    device = (await client.get(f"/devices/{device_id}")).json()
    assert device["issued_to"] == "Анна Смирнова"
    assert device["is_in_stock"] is False

    returned = await client.post(
        f"/devices/{device_id}/return",
        json={"returned_at": "2026-12-14T12:00:00Z"},
    )
    assert returned.status_code == 200
    assert (await client.get("/stock/balance")).json()["total_quantity"] == 1
    assert (await client.get("/stock/balance")).json()["total_value"] == "250.75"
    device = (await client.get(f"/devices/{device_id}")).json()
    assert device["issued_to"] is None
    assert device["is_in_stock"] is True


@pytest.mark.asyncio
async def test_supply_receipt_registers_device_and_installation_changes_status(
    client: AsyncClient,
) -> None:
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-14T10:00:00Z",
            "items": [
                {
                    "device_type": "router",
                    "manufacturer": "Example",
                    "model": "XR-100",
                    "quantity": 2,
                    "unit_price": "100.00",
                }
            ],
        },
    )
    assert supply.status_code == 201
    supply_id = supply.json()["id"]
    item_id = supply.json()["items"][0]["id"]

    received = await client.post(
        f"/supplies/{supply_id}/devices",
        json={
            "supply_item_id": item_id,
            "device": {
                "inventory_number": "INV-RECEIVED-1",
                "device_type": "router",
                "manufacturer": "Example",
                "model": "XR-100",
                "status": "active",
                "serial_number": "SN-RECEIVED-1",
            },
        },
    )
    assert received.status_code == 201
    device_id = received.json()["id"]
    assert received.json()["status"] == "storage"
    assert received.json()["is_in_stock"] is True
    assert (await client.get("/stock/balance")).json()["total_quantity"] == 1
    assert (await client.get("/stock/supplies/balance")).json()["total_quantity"] == 1

    installed = await client.post(
        f"/devices/{device_id}/installations",
        json={
            "customer_name": "Example customer",
            "address": "Main street 1",
            "installed_at": "2026-12-14T12:00:00Z",
        },
    )
    assert installed.status_code == 201
    assert installed.json()["customer_name"] == "Example customer"
    device = (await client.get(f"/devices/{device_id}")).json()
    assert device["status"] == "installed"
    assert device["is_in_stock"] is False
    history = (await client.get(f"/devices/{device_id}/status-history")).json()
    assert [entry["new_status"] for entry in history] == ["storage", "installed"]
    assert (await client.get("/stock/balance")).json()["total_quantity"] == 0

    duplicate_installation = await client.post(
        f"/devices/{device_id}/installations",
        json={
            "customer_name": "Another customer",
            "installed_at": "2026-12-14T13:00:00Z",
        },
    )
    assert duplicate_installation.status_code == 409


@pytest.mark.asyncio
async def test_terminal_installation_can_reference_an_installed_router(
    client: AsyncClient,
) -> None:
    router = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-ROUTER-LINK",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "R-1",
            "status": "active",
        },
    )
    terminal = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-TERMINAL-LINK",
            "device_type": "terminal",
            "manufacturer": "Example",
            "model": "T-1",
            "status": "active",
        },
    )
    router_id = router.json()["id"]
    terminal_id = terminal.json()["id"]

    router_not_installed = await client.post(
        f"/devices/{terminal_id}/installations",
        json={
            "customer_name": "Customer",
            "router_id": router_id,
            "installed_at": "2026-12-14T12:00:00Z",
        },
    )
    assert router_not_installed.status_code == 409

    installed_router = await client.post(
        f"/devices/{router_id}/installations",
        json={
            "customer_name": "Customer",
            "address": "Office 1",
            "installed_at": "2026-12-14T12:00:00Z",
        },
    )
    assert installed_router.status_code == 201

    linked_terminal = await client.post(
        f"/devices/{terminal_id}/installations",
        json={
            "customer_name": "Customer",
            "address": "Office 1",
            "router_id": router_id,
            "installed_at": "2026-12-14T12:00:00Z",
        },
    )
    assert linked_terminal.status_code == 201
    assert linked_terminal.json()["router_id"] == router_id

    another_terminal = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-TERMINAL-LINK-2",
            "device_type": "terminal",
            "manufacturer": "Example",
            "model": "T-1",
            "status": "active",
        },
    )
    wrong_device_type = await client.post(
        f"/devices/{another_terminal.json()['id']}/installations",
        json={
            "customer_name": "Customer",
            "router_id": terminal_id,
            "installed_at": "2026-12-14T12:00:00Z",
        },
    )
    assert wrong_device_type.status_code == 409


@pytest.mark.asyncio
async def test_device_issue_status_is_restored_on_return(client: AsyncClient) -> None:
    created = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-STATUS-1",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "XR-100",
            "status": "storage",
        },
    )
    device_id = created.json()["id"]
    issued = await client.post(
        f"/devices/{device_id}/issue",
        json={
            "issued_to": "Receiver",
            "issued_at": "2026-12-14T11:00:00Z",
            "quantity": 1,
        },
    )
    assert issued.status_code == 201
    assert (await client.get(f"/devices/{device_id}")).json()["status"] == "issued"
    assert (await client.post(f"/devices/{device_id}/retire")).status_code == 409
    installation = await client.post(
        f"/devices/{device_id}/installations",
        json={
            "customer_name": "Example customer",
            "installed_at": "2026-12-14T11:00:00Z",
        },
    )
    assert installation.status_code == 409

    returned = await client.post(
        f"/devices/{device_id}/return",
        json={"returned_at": "2026-12-14T12:00:00Z"},
    )
    assert returned.status_code == 200
    device = (await client.get(f"/devices/{device_id}")).json()
    assert device["status"] == "storage"
    history = (await client.get(f"/devices/{device_id}/status-history")).json()
    assert [entry["new_status"] for entry in history] == [
        "storage",
        "issued",
        "storage",
    ]


@pytest.mark.asyncio
async def test_supply_stock_balance_uses_one_select_for_all_items() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        async with session_factory() as db:
            supplied_at = datetime(2026, 12, 14, tzinfo=timezone.utc)
            supply = Supply(supplier="Example supplier", supplied_at=supplied_at)
            db.add(supply)
            await db.flush()

            registered_item = SupplyItem(
                supply_id=supply.id,
                device_type="terminal",
                manufacturer="Example",
                model="T-1",
                quantity=5,
                unit_price=Decimal("10.00"),
            )
            untouched_item = SupplyItem(
                supply_id=supply.id,
                device_type="router",
                manufacturer="Example",
                model="R-1",
                quantity=4,
                unit_price=Decimal("20.00"),
            )
            db.add_all([registered_item, untouched_item])
            await db.flush()

            device = Device(
                inventory_number="INV-QUERY-1",
                device_type="terminal",
                manufacturer="Example",
                model="T-1",
                status="issued",
                supply_item_id=registered_item.id,
                issued_to="Customer",
            )
            db.add(device)
            await db.flush()
            db.add_all(
                [
                    StockIssue(
                        supply_item_id=registered_item.id,
                        quantity=2,
                        issued_to="Bulk recipient",
                        issued_at=supplied_at,
                    ),
                    StockIssue(
                        supply_item_id=registered_item.id,
                        device_id=device.id,
                        quantity=1,
                        issued_to="Customer",
                        issued_at=supplied_at,
                    ),
                ]
            )
            await db.commit()

            select_statements: list[str] = []

            def record_select(
                connection: object,
                cursor: object,
                statement: str,
                parameters: object,
                context: object,
                executemany: bool,
            ) -> None:
                if statement.lstrip().upper().startswith("SELECT"):
                    select_statements.append(statement)

            event.listen(engine.sync_engine, "before_cursor_execute", record_select)
            try:
                balances = await DeviceRepository(db).supply_stock_balance()
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", record_select)

            assert len(select_statements) == 1
            assert [item["quantity_available"] for item in balances] == [2, 4]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_issue_of_registered_device_does_not_double_decrement_supply(
    client: AsyncClient,
) -> None:
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-14T10:00:00Z",
            "items": [
                {
                    "device_type": "terminal",
                    "manufacturer": "Example",
                    "model": "T-1",
                    "quantity": 2,
                    "unit_price": "50.00",
                }
            ],
        },
    )
    supply_id = supply.json()["id"]
    item_id = supply.json()["items"][0]["id"]
    received = await client.post(
        f"/supplies/{supply_id}/devices",
        json={
            "supply_item_id": item_id,
            "device": {
                "inventory_number": "INV-LINKED-1",
                "device_type": "terminal",
                "manufacturer": "Example",
                "model": "T-1",
                "status": "active",
            },
        },
    )
    device_id = received.json()["id"]

    issued = await client.post(
        f"/devices/{device_id}/issue",
        json={
            "issued_to": "Receiver",
            "issued_at": "2026-12-14T11:00:00Z",
            "quantity": 1,
            "supply_item_id": item_id,
        },
    )
    assert issued.status_code == 201
    assert (await client.get("/stock/supplies/balance")).json()["total_quantity"] == 1

    assert (
        await client.post(
            f"/devices/{device_id}/return",
            json={"returned_at": "2026-12-14T12:00:00Z"},
        )
    ).status_code == 200
    balance = (await client.get("/stock/supplies/balance")).json()
    assert balance["total_quantity"] == 1


@pytest.mark.asyncio
async def test_supply_receipt_can_link_an_existing_device(client: AsyncClient) -> None:
    device = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-EXISTING-RECEIPT",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "XR-100",
            "status": "active",
        },
    )
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-14T10:00:00Z",
            "items": [
                {
                    "device_type": "router",
                    "manufacturer": "Example",
                    "model": "XR-100",
                    "quantity": 1,
                    "unit_price": "125.00",
                }
            ],
        },
    )
    linked = await client.post(
        f"/supplies/{supply.json()['id']}/devices",
        json={
            "supply_item_id": supply.json()["items"][0]["id"],
            "device_id": device.json()["id"],
        },
    )

    assert linked.status_code == 201
    assert linked.json()["id"] == device.json()["id"]
    assert linked.json()["price"] == "125.00"
    history = (
        await client.get(f"/devices/{device.json()['id']}/status-history")
    ).json()
    assert [entry["reason"] for entry in history] == [
        "Device registered",
        f"Received in supply {supply.json()['id']}",
    ]


@pytest.mark.asyncio
async def test_supply_payment_updates_balance_and_ledger(client: AsyncClient) -> None:
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-17T10:00:00Z",
            "items": [
                {
                    "device_type": "terminal",
                    "manufacturer": "Example",
                    "model": "T-1",
                    "quantity": 2,
                    "unit_price": "10.00",
                }
            ],
        },
    )
    assert supply.status_code == 201
    supply_id = supply.json()["id"]

    deposit = await client.post("/finance/deposits", json={"amount": "100.00"})
    assert deposit.status_code == 201

    payment = await client.post(f"/supplies/{supply_id}/pay")
    assert payment.status_code == 200
    assert payment.json()["total_price"] == "20.00"
    assert payment.json()["is_paid"] is True
    assert payment.json()["paid_at"] is not None
    assert (await client.get("/finance/balance")).json()["amount"] == "80.00"

    transactions = (await client.get("/finance/transactions")).json()
    payment_transaction = next(
        transaction
        for transaction in transactions
        if transaction["transaction_type"] == "supply_payment"
    )
    assert payment_transaction["amount"] == "-20.00"
    assert payment_transaction["supply_id"] == supply_id
    assert payment_transaction["created_by"] == 1


@pytest.mark.asyncio
async def test_double_supply_payment_returns_conflict_without_second_debit(
    client: AsyncClient,
) -> None:
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-17T10:00:00Z",
            "items": [
                {
                    "device_type": "router",
                    "manufacturer": "Example",
                    "model": "R-1",
                    "quantity": 1,
                    "unit_price": "10.00",
                }
            ],
        },
    )
    assert (await client.post("/finance/deposits", json={"amount": "30.00"})).status_code == 201

    first_payment = await client.post(f"/supplies/{supply.json()['id']}/pay")
    second_payment = await client.post(f"/supplies/{supply.json()['id']}/pay")

    assert first_payment.status_code == 200
    assert second_payment.status_code == 409
    assert (await client.get("/finance/balance")).json()["amount"] == "20.00"
    assert len((await client.get("/finance/transactions")).json()) == 2


@pytest.mark.asyncio
async def test_supply_payment_with_insufficient_balance_changes_nothing(
    client: AsyncClient,
) -> None:
    supply = await client.post(
        "/supplies/",
        json={
            "supplier": "Example supplier",
            "supplied_at": "2026-12-17T10:00:00Z",
            "items": [
                {
                    "device_type": "router",
                    "manufacturer": "Example",
                    "model": "R-1",
                    "quantity": 1,
                    "unit_price": "10.00",
                }
            ],
        },
    )

    payment = await client.post(f"/supplies/{supply.json()['id']}/pay")

    assert payment.status_code == 409
    assert (await client.get("/finance/balance")).json()["amount"] == "0.00"
    assert (await client.get("/finance/transactions")).json() == []
    assert (await client.get(f"/supplies/{supply.json()['id']}")).json()["is_paid"] is False


@pytest.mark.asyncio
async def test_devices_can_be_sorted_by_manufacturer(client: AsyncClient) -> None:
    for inventory_number, manufacturer in (
        ("INV-SORT-Z", "Zulu"),
        ("INV-SORT-A", "Alpha"),
        ("INV-SORT-M", "Mike"),
    ):
        response = await client.post(
            "/devices/",
            json={
                "inventory_number": inventory_number,
                "device_type": "router",
                "manufacturer": manufacturer,
                "model": "R-1",
                "status": "active",
            },
        )
        assert response.status_code == 201

    ascending = await client.get(
        "/devices/", params={"sort_by": "manufacturer", "order": "asc"}
    )
    descending = await client.get(
        "/devices/", params={"sort_by": "manufacturer", "order": "desc"}
    )

    assert [device["manufacturer"] for device in ascending.json()] == [
        "Alpha",
        "Mike",
        "Zulu",
    ]
    assert [device["manufacturer"] for device in descending.json()] == [
        "Zulu",
        "Mike",
        "Alpha",
    ]


@pytest.mark.asyncio
async def test_invalid_device_status_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-INVALID-STATUS",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "R-1",
            "status": "unknown",
        },
    )

    assert response.status_code == 422
