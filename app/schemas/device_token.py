from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, SecretStr, StringConstraints


class DeviceTokenRegistrationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    installation_id: UUID
    token: SecretStr
    platform: str
    device_manufacturer: str | None
    device_model: str | None
    os_version: str | None
    locale: str | None
    timezone: str | None


class DeviceTokenOutSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    installation_id: UUID
    token: str
    platform: str
    device_model: str | None


class PushBroadcastSchema(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class PushBroadcastResultSchema(BaseModel):
    total: int
    accepted: int
    failed: int
