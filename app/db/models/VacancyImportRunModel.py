from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.BaseModels import Base


class VacancyImportRunModel(Base):
    __tablename__ = "vacancy_import_runs"
    __table_args__ = (
        Index(
            "ix_vacancy_import_runs_ready", "finished_at", "run_id",
            postgresql_where=text("finished_at IS NOT NULL AND processed_at IS NULL"),
        ),
    )

    run_id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    status: Mapped[str | None] = mapped_column(String(16))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
