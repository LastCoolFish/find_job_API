from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Uuid, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.BaseModels import BaseModel


class VacancyImportBatchModel(BaseModel):
    __tablename__ = "vacancy_import_batches"
    __table_args__ = (
        Index("ix_vacancy_import_batches_pending", "id", postgresql_where=text("processed_at IS NULL")),
    )

    batch_id: Mapped[UUID] = mapped_column(Uuid(), unique=True)
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("vacancy_import_runs.run_id"), index=True)
    source: Mapped[str] = mapped_column(String(12))
    vacancy_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
