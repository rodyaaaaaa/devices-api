from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuthTokenResponse(BaseModel):
    user_id: int
    email: str
    name: str | None
    access_token: str
    token_type: str = "bearer"


class AuthUserRead(BaseModel):
    id: int
    email: str
    name: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EmailOtpRequest(BaseModel):
    email: str


class EmailOtpVerify(BaseModel):
    email: str
    code: str
