from datetime import timedelta
from typing import Any

from sqlalchemy import Row, case, func, literal, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import request
from app.db.models.EventModel import EventModel, EventTarget, EventTypeEnum
from app.db.models.SkillModel import SkillModel
from app.db.models.VacancyModel import VacancyModel
from app.db.models.VacancySkillModel import VacancySkillModel
from logging_config import get_logger
from app.repositories.BaseRepository import BaseRepository
from app.schemas.common import SortOrder

logger = get_logger(__name__)

_TARGET_COLUMN = {
    EventTarget.VACANCY: EventModel.vacancy_id,
    EventTarget.ORDER: EventModel.order_id,
}


class EventRepository(BaseRepository[EventModel]):
    model = EventModel

    @request
    async def get_by_user_id(
        self,
        user_id: int,
        session: AsyncSession,
        limit: int | None = None,
        offset: int = 0,
        event_type: EventTypeEnum | None = None,
        order: SortOrder = "desc",
    ) -> tuple[list[EventModel], int]:
        """
        Returns events recorded for a user, newest first by default. \n

        :param user_id: id of the user whose events to return
        :param session: sqlalchemy.AsyncSession
        :param limit: max number of events to return, or None for no limit
        :param offset: number of matching events to skip
        :param event_type: restrict to a single event type, or None for all types
        :param order: "asc" or "desc", by occurred_at
        :return: tuple of (the user's events, total matching count)
        """
        conditions = [EventModel.user_id == user_id]
        if event_type is not None:
            conditions.append(EventModel.event_type == event_type)

        query = select(EventModel).where(*conditions)
        query = self._sort(query, EventModel.occurred_at, order)
        query = self._paginate(query, limit, offset)

        items = list((await session.execute(query)).scalars().all())
        total = await self._count(session, *conditions)
        return items, total

    @request
    async def get_vacancy_weights_by_user_id(
        self, user_id: int, session: AsyncSession
    ) -> dict[int, tuple[str, int]]:
        """Return {vacancy_id: (current vacancy text, strongest 30-day interaction weight)}."""
        histories = await self.get_vacancy_histories([user_id], session)
        return histories.get(user_id, {})

    async def get_vacancy_histories(
        self, user_ids: list[int], session: AsyncSession,
    ) -> dict[int, dict[int, tuple[str, int]]]:
        weight = case(
            (EventModel.event_type == EventTypeEnum.LINK_CLICK, 3),
            ((EventModel.event_type == EventTypeEnum.VIEW_END) & (EventModel.duration_seconds >= 30), 2),
            (EventModel.event_type == EventTypeEnum.VIEW_START, 1),
        ).label("weight")
        weighted_events = (
            select(EventModel.user_id, EventModel.vacancy_id, weight)
            .where(
                EventModel.user_id.in_(user_ids),
                EventModel.vacancy_id.isnot(None),
                EventModel.order_id.is_(None),
                EventModel.occurred_at >= func.localtimestamp() - timedelta(days=30),
            )
            .subquery()
        )

        vacancy_weights = (
            select(weighted_events.c.user_id, weighted_events.c.vacancy_id, func.max(weighted_events.c.weight).label("weight"))
            .where(weighted_events.c.weight.isnot(None))
            .group_by(weighted_events.c.user_id, weighted_events.c.vacancy_id)
            .subquery()
        )

        separator = literal("\n")
        skills_text = (
            select(func.string_agg(SkillModel.name, aggregate_order_by(separator, SkillModel.id)))
            .select_from(VacancySkillModel)
            .join(SkillModel, SkillModel.id == VacancySkillModel.skill_id)
            .where(VacancySkillModel.vacancy_id == VacancyModel.id)
            .correlate(VacancyModel)
            .scalar_subquery()
        )
        vacancy_text = func.concat_ws(separator, VacancyModel.job_title, VacancyModel.description, skills_text)
        query = (
            select(vacancy_weights.c.user_id, VacancyModel.id, vacancy_text, vacancy_weights.c.weight)
            .select_from(VacancyModel)
            .join(vacancy_weights, vacancy_weights.c.vacancy_id == VacancyModel.id)
        )
        histories: dict[int, dict[int, tuple[str, int]]] = {}
        for user_id, vacancy_id, text, score_weight in await session.execute(query):
            histories.setdefault(user_id, {})[vacancy_id] = (text, score_weight)
        return histories

    @request
    async def get_views(self, target: EventTarget, ids: list[int], session: AsyncSession) -> dict[int, int]:
        """
        Returns the count of distinct users who viewed each vacancy/order, for all given ids
        in a single query instead of one query per item. Repeated views by the same user
        count once.

        :param target: EventTarget.VACANCY or EventTarget.ORDER - which id column to group by
        :param ids: ids of the vacancies/orders to count views for
        :param session: sqlalchemy.ext.asyncio.AsyncSession
        :return: dict of {id: view_count}; ids with no views get 0
        """
        column = _TARGET_COLUMN[target]
        query = (
            select(column, func.count(func.distinct(EventModel.user_id)).label("views"))
            .where(column.in_(ids), EventModel.event_type == EventTypeEnum.VIEW_START)
            .group_by(column)
        )
        counts = dict((await session.execute(query)).all())

        return {i: counts.get(i, 0) for i in ids}

    @request
    async def get_analytic_info(
        self, target: EventTarget, target_id: int, session: AsyncSession
    ) -> Row[tuple[Any, Any, Any]]:
        """
        Returns engagement analytics for a single vacancy/order: average view duration,
        number of link clicks and total views (distinct users who viewed it - repeated
        views by the same user count once).

        :param target: EventTarget.VACANCY or EventTarget.ORDER - which id column to filter by
        :param target_id: id of the vacancy/order to compute analytics for
        :param session: sqlalchemy.ext.asyncio.AsyncSession
        :return: Row with avg_view_duration (None if never viewed), link_clicks, total_views
        """
        column = _TARGET_COLUMN[target]
        query = select(
            func.avg(EventModel.duration_seconds).filter(
                EventModel.event_type == EventTypeEnum.VIEW_END
            ).label("avg_view_duration"),
            func.count().filter(
                EventModel.event_type == EventTypeEnum.LINK_CLICK
            ).label("link_clicks"),
            func.count(func.distinct(EventModel.user_id)).filter(
                EventModel.event_type == EventTypeEnum.VIEW_START
            ).label("total_views"),
        ).where(column == target_id)

        return (await session.execute(query)).one()
