from hmac import compare_digest
from typing import Annotated

from decouple import config
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.repositories.VacancyNotificationRepository import VacancyNotificationRepository
from app.schemas.vacancy_import import VacancyImportCompletionSchema, VacancyImportSchema

parser_bearer = HTTPBearer(scheme_name="ParserBearer", auto_error=False)


async def require_parser(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(parser_bearer)],
) -> None:
    secret = config("PARSER_API_TOKEN", default="")
    if not secret or credentials is None or not compare_digest(
        credentials.credentials.encode("utf-8"), secret.encode("utf-8")
    ):
        raise HTTPException(
            status_code=401, detail="Invalid parser credentials", headers={"WWW-Authenticate": "Bearer"}
        )


router = APIRouter(
    prefix="/internal/vacancies", tags=["internal vacancies"], dependencies=[Depends(require_parser)]
)
VacancyNotificationRepoDep = Annotated[VacancyNotificationRepository, Depends()]


@router.post(
    "/imported",
    status_code=202,
    response_class=Response,
    responses={
        401: {"description": "Invalid parser credentials"},
        409: {"description": "Batch conflicts with an existing batch or a closed run"},
    },
)
async def accept_vacancy_import(payload: VacancyImportSchema, repository: VacancyNotificationRepoDep) -> None:
    """Queue vacancies reported by the parser after its import transaction commits."""
    if not await repository.enqueue(payload.run_id, payload.batch_id, payload.source, payload.vacancy_ids):
        raise HTTPException(status_code=409, detail="Batch conflicts with an existing batch or a closed run")


@router.post("/import-completed", status_code=202, response_class=Response)
async def finish_vacancy_import(
    payload: VacancyImportCompletionSchema, repository: VacancyNotificationRepoDep
) -> None:
    """Close a parser run and queue its summary."""
    if not await repository.finish_run(payload.run_id, payload.status):
        raise HTTPException(status_code=409, detail="Run already finished with a different status")
