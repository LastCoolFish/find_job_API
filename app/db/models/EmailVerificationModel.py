from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as PgEnum,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.BaseModels import Base


class EmailVerificationPurposeEnum(str, enum.Enum):
    REGISTRATION = "registration"
    EMAIL_CHANGE = "email_change"


class EmailVerificationStatusEnum(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"


class EmailVerificationModel(Base):
    __tablename__ = "email_verifications"
    __table_args__ = (
        Index(
            "uq_email_verifications_registration_email", "email", unique=True,
            postgresql_where=text("purpose = 'registration'"),
        ),
        Index(
            "uq_email_verifications_email_change_user", "user_id", unique=True,
            postgresql_where=text("purpose = 'email_change'"),
        ),
        CheckConstraint(
            "(purpose = 'registration' AND user_id IS NULL) OR "
            "(purpose = 'email_change' AND user_id IS NOT NULL)",
            name="ck_email_verifications_purpose_user",
        ),
        CheckConstraint(
            "(status = 'in_progress' AND blocked_until IS NULL) OR "
            "(status = 'blocked' AND blocked_until IS NOT NULL)",
            name="ck_email_verifications_status_blocked_until",
        ),
        CheckConstraint("octet_length(code_hmac) = 32", name="ck_email_verifications_code_hmac_size"),
        CheckConstraint("send_count >= 0", name="ck_email_verifications_send_count"),
        CheckConstraint("failed_verify_count >= 0", name="ck_email_verifications_failed_verify_count"),
    )

    email_verification_id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    email: Mapped[str] = mapped_column(String(255))
    purpose: Mapped[EmailVerificationPurposeEnum] = mapped_column(
        PgEnum(
            EmailVerificationPurposeEnum,
            name="email_verification_purpose",
            values_callable=lambda members: [member.value for member in members],
        ),
    )
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_hmac: Mapped[bytes] = mapped_column(LargeBinary(32))
    status: Mapped[EmailVerificationStatusEnum] = mapped_column(
        PgEnum(
            EmailVerificationStatusEnum,
            name="email_verification_status",
            values_callable=lambda members: [member.value for member in members],
        ),
        server_default=EmailVerificationStatusEnum.IN_PROGRESS.value,
    )
    send_count: Mapped[int] = mapped_column(server_default=text("0"))
    failed_verify_count: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
