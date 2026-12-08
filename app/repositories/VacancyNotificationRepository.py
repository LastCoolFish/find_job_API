import asyncio
from uuid import UUID

from scipy.sparse import vstack
from sqlalchemy import any_, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.engine import request
from app.db.models.DeviceTokenModel import DeviceTokenModel
from app.db.models.NotificationDeliveryModel import NotificationDeliveryModel
from app.db.models.NotificationModel import NotificationModel
from app.db.models.UserModel import RoleEnum, UserModel
from app.db.models.VacancyImportBatchModel import VacancyImportBatchModel
from app.db.models.VacancyImportRunModel import VacancyImportRunModel
from app.db.models.VacancyModel import VacancyModel
from app.recommendations.activity import count_activity_matches
from app.recommendations.tfidf import TfidfArtifact, load_tfidf_artifact, vacancy_to_text
from app.repositories.EventRepository import EventRepository
from app.scripts.retraining_tfidf import retrain


USER_BATCH_SIZE = 500


def _build_run_candidates(vacancies: list[VacancyModel]) -> TfidfArtifact:
    artifact = load_tfidf_artifact()
    vectorizer = artifact["vectorizer"]
    catalog_rows = {vacancy_id: row for row, vacancy_id in enumerate(artifact["vacancy_ids"])}
    new_vacancies = [vacancy for vacancy in vacancies if vacancy.id not in catalog_rows]
    vectors = artifact["vacancy_vectors"][
        [catalog_rows[vacancy.id] for vacancy in vacancies if vacancy.id in catalog_rows]
    ]
    if new_vacancies:
        vectors = vstack((vectors, vectorizer.transform([vacancy_to_text(v) for v in new_vacancies])), format="csr")
    candidate_ids = [vacancy.id for vacancy in vacancies if vacancy.id in catalog_rows]
    candidate_ids.extend(vacancy.id for vacancy in new_vacancies)
    return {
        "vectorizer": vectorizer, "vacancy_vectors": vectors, "vacancy_ids": candidate_ids,
    }


class VacancyNotificationRepository:
    async def _lock_run(self, run_id: UUID, session: AsyncSession) -> VacancyImportRunModel:
        run = VacancyImportRunModel
        await session.execute(insert(run).values(run_id=run_id).on_conflict_do_nothing(index_elements=[run.run_id]))
        return (await session.scalars(select(run).where(run.run_id == run_id).with_for_update())).one()

    @request
    async def enqueue(
        self, run_id: UUID, batch_id: UUID, source: str, vacancy_ids: list[int], session: AsyncSession,
    ) -> bool:
        batch = VacancyImportBatchModel
        canonical_ids = sorted(set(vacancy_ids))
        run = await self._lock_run(run_id, session)
        if run.finished_at is None:
            inserted_id = await session.scalar(
                insert(batch)
                .values(run_id=run_id, batch_id=batch_id, source=source, vacancy_ids=canonical_ids)
                .on_conflict_do_nothing(index_elements=[batch.batch_id])
                .returning(batch.id)
            )
            if inserted_id is not None:
                return True

        result = await session.execute(
            select(batch.run_id, batch.source, batch.vacancy_ids).where(batch.batch_id == batch_id)
        )
        return result.one_or_none() == (run_id, source, canonical_ids)

    @request
    async def finish_run(self, run_id: UUID, status: str, session: AsyncSession) -> bool:
        run = await self._lock_run(run_id, session)
        if run.finished_at is None:
            run.status = status
            run.finished_at = func.now()
        return run.status == status

    @request
    async def prepare_next_run(self, session: AsyncSession) -> bool:
        runs = VacancyImportRunModel
        run = await session.scalar(
            select(runs).where(runs.finished_at.is_not(None), runs.processed_at.is_(None))
            .order_by(runs.finished_at, runs.run_id).limit(1).with_for_update(skip_locked=True)
        )
        if run is None:
            return False

        batch, vacancy = VacancyImportBatchModel, VacancyModel
        result = await session.scalars(
            select(vacancy).options(selectinload(vacancy.skills))
            .join(batch, (vacancy.platform == batch.source) & (vacancy.id == any_(batch.vacancy_ids)))
            .where(batch.run_id == run.run_id).distinct().order_by(vacancy.id)
        )
        vacancies = list(result)
        if vacancies:
            await self._prepare_summaries(run.run_id, vacancies, session)
        run.processed_at = func.now()
        return True

    async def _prepare_summaries(
        self, run_id: UUID, vacancies: list[VacancyModel], session: AsyncSession,
    ) -> None:
        recipients = (
            select(DeviceTokenModel.user_id)
            .join(UserModel, UserModel.id == DeviceTokenModel.user_id)
            .where(DeviceTokenModel.token != "", UserModel.role != RoleEnum.BLOCKED)
            .distinct().order_by(DeviceTokenModel.user_id)
        )
        candidates = None
        last_user_id = 0
        while user_ids := list(await session.scalars(
            recipients.where(DeviceTokenModel.user_id > last_user_id).limit(USER_BATCH_SIZE)
        )):
            histories = await EventRepository().get_vacancy_histories(user_ids, session)
            counts = {}
            if histories:
                if candidates is None:
                    try:
                        candidates = await asyncio.to_thread(_build_run_candidates, vacancies)
                    except FileNotFoundError:
                        await retrain()
                        candidates = await asyncio.to_thread(_build_run_candidates, vacancies)
                counts = await asyncio.to_thread(count_activity_matches, histories, candidates)
            await self._insert_summaries(run_id, user_ids, counts, len(vacancies), session)
            last_user_id = user_ids[-1]

    async def _insert_summaries(
        self, run_id: UUID, user_ids: list[int], counts: dict[int, int], total: int, session: AsyncSession,
    ) -> None:
        created = (
            insert(NotificationModel.__table__)
            .values([
                dict(run_id=run_id, user_id=user_id, type="vacancy_summary",
                     matched_count=counts.get(user_id, 0), total_count=total)
                for user_id in user_ids
            ])
            .on_conflict_do_nothing(constraint="uq_notifications_run_user")
            .returning(NotificationModel.id, NotificationModel.user_id)
            .cte("created_notifications")
        )
        await session.execute(
            insert(NotificationDeliveryModel.__table__).from_select(
                ["notification_id", "device_id"],
                select(created.c.id, DeviceTokenModel.id)
                .join(DeviceTokenModel, DeviceTokenModel.user_id == created.c.user_id)
                .where(DeviceTokenModel.token != ""),
            )
        )
    async def claim_delivery(self, session: AsyncSession) -> NotificationDeliveryModel | None:
        delivery = NotificationDeliveryModel
        return await session.scalar(
            select(delivery)
            .where(delivery.status == "pending", delivery.available_at <= func.now())
            .order_by(delivery.available_at, delivery.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )

    async def get_delivery_target(
        self, delivery: NotificationDeliveryModel, session: AsyncSession
    ) -> tuple[UUID, int, int, str] | None:
        result = await session.execute(
            select(NotificationModel.run_id, NotificationModel.matched_count,
                   NotificationModel.total_count, DeviceTokenModel.token)
            .select_from(NotificationModel)
            .join(UserModel, UserModel.id == NotificationModel.user_id)
            .join(DeviceTokenModel, DeviceTokenModel.user_id == NotificationModel.user_id)
            .where(
                NotificationModel.id == delivery.notification_id,
                NotificationModel.run_id.is_not(None),
                DeviceTokenModel.id == delivery.device_id,
                DeviceTokenModel.token != "",
                UserModel.role != RoleEnum.BLOCKED,
            )
        )
        target = result.one_or_none()
        return target._tuple() if target is not None else None

    async def remove_unregistered_token(self, device_id: int, token: str, session: AsyncSession) -> None:
        await session.execute(
            delete(DeviceTokenModel).where(DeviceTokenModel.id == device_id, DeviceTokenModel.token == token)
        )
