from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field


class InstallationCreate(BaseModel):
    router_id: int | None = Field(default=None, gt=0)
    customer_name: str = Field(min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=500)
    installed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    installed_by: str | None = Field(default=None, max_length=200)
    notes: str | None = None


class InstallationRead(BaseModel):
    id: int
    device_id: int
    router_id: int | None
    customer_name: str
    address: str | None
    installed_at: datetime
    installed_by: str | None
    notes: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
