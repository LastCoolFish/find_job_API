from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, EmailStr, Field, SecretStr, field_validator

from security import ensure_fits_bcrypt

NormalizedEmail = Annotated[EmailStr, AfterValidator(str.lower)]


class RegistrationEmailCodeSchema(BaseModel):
    email: NormalizedEmail


class EmailChangeRequestSchema(BaseModel):
    new_email: NormalizedEmail
    current_password: SecretStr

    @field_validator("current_password")
    @classmethod
    def password_fits_bcrypt(cls, value: SecretStr) -> SecretStr:
        ensure_fits_bcrypt(value.get_secret_value())
        return value


class EmailCodeConfirmationSchema(BaseModel):
    email_verification_id: UUID
    code: Annotated[str, Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")]


class EmailCodeSentSchema(BaseModel):
    email_verification_id: UUID
    expires_at: datetime
    resend_after: datetime
