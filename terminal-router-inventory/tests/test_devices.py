import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_device_crud_and_filters(client: AsyncClient) -> None:
    response = await client.post(
        "/devices/",
        json={
            "inventory_number": "INV-001",
            "device_type": "router",
            "manufacturer": "Example",
            "model": "XR-100",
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

    updated = await client.patch(f"/devices/{device_id}", json={"status": "repair"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "repair"

    assert (await client.delete(f"/devices/{device_id}")).status_code == 204
    assert (await client.get(f"/devices/{device_id}")).status_code == 404


@pytest.mark.asyncio
async def test_duplicate_inventory_number_returns_conflict(client: AsyncClient) -> None:
    payload = {
        "inventory_number": "INV-001",
        "device_type": "terminal",
        "manufacturer": "Example",
        "model": "T-1",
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
            "supply_item_id": item_id,
        },
    )
    assert issued.status_code == 201
    assert issued.json()["supply_item_id"] == item_id
    assert (await client.get("/stock/balance")).json()["total_quantity"] == 0
    assert (await client.get("/stock/supplies/balance")).json()["total_quantity"] == 0
    assert (await client.delete(f"/devices/{device_id}")).status_code == 409
    device = (await client.get(f"/devices/{device_id}")).json()
    assert device["issued_to"] == "Анна Смирнова"
    assert device["is_in_stock"] is False

    returned = await client.post(f"/devices/{device_id}/return", json={})
    assert returned.status_code == 200
    assert (await client.get("/stock/balance")).json()["total_quantity"] == 1
    assert (await client.get("/stock/balance")).json()["total_value"] == "250.75"
    device = (await client.get(f"/devices/{device_id}")).json()
    assert device["issued_to"] is None
    assert device["is_in_stock"] is True
