from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import Base

if TYPE_CHECKING:
    from app.modules.installations.models import Installation


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("price IS NULL OR price >= 0", name="ck_devices_price_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    inventory_number: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    device_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    manufacturer: Mapped[str] = mapped_column(String(120), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    serial_number: Mapped[str | None] = mapped_column(
        String(120),
        unique=True,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True, default="active")
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    responsible_person: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    supply_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("supply_items.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    issued_to: Mapped[str | None] = mapped_column(String(200), nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    issues: Mapped[list["StockIssue"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )
    status_history: Mapped[list["DeviceStatusHistory"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )
    installations: Mapped[list["Installation"]] = relationship(
        back_populates="device", foreign_keys="Installation.device_id"
    )
    supply_item: Mapped["SupplyItem | None"] = relationship(back_populates="devices")


class Supply(Base):
    __tablename__ = "supplies"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier: Mapped[str] = mapped_column(String(200), nullable=False)
    document_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    supplied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    items: Mapped[list["SupplyItem"]] = relationship(
        back_populates="supply", cascade="all, delete-orphan"
    )


class SupplyItem(Base):
    __tablename__ = "supply_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_supply_items_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_supply_items_price_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supply_id: Mapped[int] = mapped_column(ForeignKey("supplies.id", ondelete="CASCADE"))
    device_type: Mapped[str] = mapped_column(String(16), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(120), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    supply: Mapped[Supply] = relationship(back_populates="items")
    issues: Mapped[list["StockIssue"]] = relationship(back_populates="supply_item")
    devices: Mapped[list[Device]] = relationship(back_populates="supply_item")


class DeviceStatusHistory(Base):
    __tablename__ = "device_status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    device: Mapped[Device] = relationship(back_populates="status_history")


class StockIssue(Base):
    __tablename__ = "stock_issues"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_stock_issues_quantity_positive"),
        CheckConstraint(
            "(supply_item_id IS NOT NULL OR device_id IS NOT NULL) AND "
            "(device_id IS NULL OR quantity = 1)",
            name="ck_stock_issues_single_target",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supply_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("supply_items.id", ondelete="RESTRICT"), nullable=True
    )
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), nullable=True
    )
    quantity: Mapped[int] = mapped_column(nullable=False)
    issued_to: Mapped[str] = mapped_column(String(200), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    previous_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    supply_item: Mapped[SupplyItem | None] = relationship(back_populates="issues")
    device: Mapped[Device | None] = relationship(back_populates="issues")
