from datetime import datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyAddress,
    computed_field,
    model_validator,
)

from app.modules.inventory.enums import (
    BalanceTransactionType,
    DeviceStatus,
    DeviceType,
)
from app.modules.inventory.lifecycle import (
    validate_initial_status,
    validate_patch_target,
)


class DeviceCreate(BaseModel):
    inventory_number: str = Field(min_length=1, max_length=100)
    device_type: DeviceType
    manufacturer: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    status: DeviceStatus
    location: str | None = Field(default=None, max_length=200)
    responsible_person: str | None = Field(default=None, max_length=200)
    ip_address: IPvAnyAddress | None = None
    notes: str | None = None
    price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def reject_workflow_statuses(self) -> "DeviceCreate":
        validate_initial_status(self.status)
        return self


class DeviceUpdate(BaseModel):
    inventory_number: str | None = Field(default=None, min_length=1, max_length=100)
    device_type: DeviceType | None = None
    manufacturer: str | None = Field(default=None, min_length=1, max_length=120)
    model: str | None = Field(default=None, min_length=1, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    status: DeviceStatus | None = None
    location: str | None = Field(default=None, max_length=200)
    responsible_person: str | None = Field(default=None, max_length=200)
    ip_address: IPvAnyAddress | None = None
    notes: str | None = None
    price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "DeviceUpdate":
        required_fields = {
            "inventory_number",
            "device_type",
            "manufacturer",
            "model",
            "status",
        }
        for field_name in required_fields.intersection(self.model_fields_set):
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        if self.status is not None:
            validate_patch_target(self.status)
        return self


class DeviceRead(BaseModel):
    id: int
    inventory_number: str
    device_type: DeviceType
    manufacturer: str
    model: str
    serial_number: str | None
    status: DeviceStatus
    location: str | None
    responsible_person: str | None
    ip_address: IPv4Address | IPv6Address | None
    notes: str | None
    price: Decimal | None
    issued_to: str | None
    issued_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def is_in_stock(self) -> bool:
        return self.issued_to is None and self.status in {
            DeviceStatus.ACTIVE,
            DeviceStatus.STORAGE,
        }


class ReceivedDeviceCreate(BaseModel):
    supply_item_id: int = Field(gt=0)
    device_id: int | None = Field(default=None, gt=0)
    device: DeviceCreate | None = None

    @model_validator(mode="after")
    def require_existing_or_new_device(self) -> "ReceivedDeviceCreate":
        if (self.device_id is None) == (self.device is None):
            raise ValueError("Provide either device_id or device")
        return self


class DeviceStatusHistoryRead(BaseModel):
    id: int
    device_id: int
    previous_status: DeviceStatus | None
    new_status: DeviceStatus
    changed_at: datetime
    reason: str | None

    model_config = ConfigDict(from_attributes=True)


class SupplyItemCreate(BaseModel):
    device_type: DeviceType
    manufacturer: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    quantity: int = Field(gt=0)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class SupplyItemUpdate(BaseModel):
    device_type: DeviceType | None = None
    manufacturer: str | None = Field(default=None, min_length=1, max_length=120)
    model: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: int | None = Field(default=None, gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def reject_null_values(self) -> "SupplyItemUpdate":
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class SupplyItemRead(BaseModel):
    id: int
    supply_id: int
    device_type: DeviceType
    manufacturer: str
    model: str
    quantity: int
    unit_price: Decimal

    model_config = ConfigDict(from_attributes=True)


class SupplyCreate(BaseModel):
    supplier: str = Field(min_length=1, max_length=200)
    document_number: str | None = Field(default=None, max_length=100)
    supplied_at: datetime
    notes: str | None = None
    items: list[SupplyItemCreate] = Field(min_length=1)


class SupplyUpdate(BaseModel):
    supplier: str | None = Field(default=None, min_length=1, max_length=200)
    document_number: str | None = Field(default=None, max_length=100)
    supplied_at: datetime | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "SupplyUpdate":
        for field_name in {"supplier", "supplied_at"}.intersection(self.model_fields_set):
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class SupplyRead(BaseModel):
    id: int
    supplier: str
    document_number: str | None
    supplied_at: datetime
    notes: str | None
    paid_at: datetime | None
    created_at: datetime
    updated_at: datetime
    total_price: Decimal
    items: list[SupplyItemRead]

    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def is_paid(self) -> bool:
        return self.paid_at is not None


class StockIssueCreate(BaseModel):
    supply_item_id: int | None = None
    device_id: int | None = None
    quantity: int = Field(gt=0)
    issued_to: str = Field(min_length=1, max_length=200)
    issued_at: datetime
    notes: str | None = None

    @model_validator(mode="after")
    def require_single_target(self) -> "StockIssueCreate":
        if self.supply_item_id is None and self.device_id is None:
            raise ValueError("Provide supply_item_id, device_id, or both")
        if self.device_id is not None and self.quantity != 1:
            raise ValueError("A device issue quantity must be 1")
        return self


class StockIssueUpdate(BaseModel):
    quantity: int | None = Field(default=None, gt=0)
    issued_to: str | None = Field(default=None, min_length=1, max_length=200)
    issued_at: datetime | None = None
    returned_at: datetime | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "StockIssueUpdate":
        for field_name in {"quantity", "issued_to", "issued_at"}.intersection(
            self.model_fields_set
        ):
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class StockIssueRead(BaseModel):
    id: int
    supply_item_id: int | None
    device_id: int | None
    quantity: int
    issued_to: str
    issued_at: datetime
    returned_at: datetime | None
    notes: str | None

    model_config = ConfigDict(from_attributes=True)


class DeviceIssueCreate(BaseModel):
    issued_to: str = Field(min_length=1, max_length=200)
    issued_at: datetime
    quantity: Literal[1]
    supply_item_id: int | None = None
    notes: str | None = None


class DeviceReturn(BaseModel):
    returned_at: datetime


class BalanceDepositCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class BalanceRead(BaseModel):
    amount: Decimal
    inventory_value: Decimal
    unpriced_count: int


class BalanceTransactionRead(BaseModel):
    id: int
    amount: Decimal
    transaction_type: BalanceTransactionType
    supply_id: int | None
    created_by: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SupplyStockBalanceItem(BaseModel):
    supply_item_id: int
    supply_id: int
    device_type: DeviceType
    manufacturer: str
    model: str
    quantity_received: int
    quantity_issued: int
    quantity_available: int
    unit_price: Decimal
    stock_value: Decimal


class SupplyStockBalanceRead(BaseModel):
    items: list[SupplyStockBalanceItem]
    total_quantity: int
    total_value: Decimal


class DeviceStockBalanceItem(BaseModel):
    device_type: DeviceType
    quantity: int
    total_value: Decimal
    unpriced_count: int


class StockBalanceRead(BaseModel):
    total_quantity: int
    total_value: Decimal
    unpriced_count: int
    by_device_type: list[DeviceStockBalanceItem]
