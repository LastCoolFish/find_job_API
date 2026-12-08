from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

VacancyId = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]


class VacancyImportSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: UUID
    run_id: UUID
    source: Annotated[str, Field(min_length=1, max_length=12)]
    vacancy_ids: Annotated[list[VacancyId], Field(min_length=1, max_length=500)]


class VacancyImportCompletionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    status: Literal["completed", "failed"]
