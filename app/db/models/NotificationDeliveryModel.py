from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.BaseModels import BaseModel


class NotificationDeliveryModel(BaseModel):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("notification_id", "device_id", name="uq_notification_deliveries_notification_device"),
        Index("ix_notification_deliveries_pending", "available_at", "id", postgresql_where=text("status = 'pending'")),
    )

    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"))
    # Keep the attempt history when a device is unlinked or its invalid token is removed.
    device_id: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
