from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.BaseModels import BaseModel


class NotificationModel(BaseModel):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "vacancy_id", "type", name="uq_notifications_user_vacancy_type"),
        UniqueConstraint("run_id", "user_id", name="uq_notifications_run_user"),
        CheckConstraint(
            "(run_id IS NULL AND vacancy_id IS NOT NULL AND matched_count IS NULL AND total_count IS NULL) OR "
            "(run_id IS NOT NULL AND vacancy_id IS NULL AND matched_count IS NOT NULL AND total_count IS NOT NULL "
            "AND matched_count >= 0 AND total_count > 0 AND matched_count <= total_count)",
            name="ck_notifications_target",
        ),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    vacancy_id: Mapped[int | None] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("vacancy_import_runs.run_id"))
    matched_count: Mapped[int | None]
    total_count: Mapped[int | None]
    type: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
