from sqlalchemy import Select, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.functions import count
from sqlalchemy.sql.sqltypes import Float

from app.db.engine import request
from app.db.models.EventModel import EventModel, EventTypeEnum
from app.db.models.VacancyModel import VacancyModel
from app.db.models.VacancySkillModel import VacancySkillModel
from logging_config import get_logger
from app.repositories.BaseRepository import BaseRepository
from app.schemas.common import SortOrder
from app.schemas.vacancy import VacancyFilterSchema, VacancySortField

logger = get_logger(__name__)

_SORTABLE_COLUMNS = {
    "id": VacancyModel.id,
    "job_title": VacancyModel.job_title,
    "salary": VacancyModel.salary,
    "grade": VacancyModel.grade,
    "place": VacancyModel.place,
}

_ENGAGEMENT_SORT_FIELDS = {"views", "ctr"}


class VacancyRepository(BaseRepository[VacancyModel]):
    model = VacancyModel

    def _apply_sort(self, query: Select, sort_by: VacancySortField | None, order: SortOrder) -> Select:
        """
        Applies ORDER BY for either a plain vacancy column or an engagement metric
        (views/ctr), which requires joining aggregated event counts first.

        :param query: sqlalchemy.Select to sort
        :param sort_by: column or engagement metric to sort by, or None to leave unsorted
        :param order: "asc" or "desc"
        :return: the query with ORDER BY (and, for engagement metrics, the join) applied
        """
        if sort_by not in _ENGAGEMENT_SORT_FIELDS:
            return self._sort(query, _SORTABLE_COLUMNS.get(sort_by), order)

        engagement = (
            select(
                EventModel.vacancy_id.label("vacancy_id"),
                func.count().filter(EventModel.event_type == EventTypeEnum.VIEW_START).label("views"),
                func.count().filter(EventModel.event_type == EventTypeEnum.LINK_CLICK).label("clicks"),
            )
            .where(EventModel.vacancy_id.isnot(None))
            .group_by(EventModel.vacancy_id)
            .subquery()
        )
        query = query.outerjoin(engagement, VacancyModel.id == engagement.c.vacancy_id)

        views = func.coalesce(engagement.c.views, 0)
        if sort_by == "views":
            column = views
        else:
            column = cast(func.coalesce(engagement.c.clicks, 0), Float) / func.nullif(views, 0)

        return self._sort(query, column, order)

    @staticmethod
    def _sort_conditions(sort_by: VacancySortField | None) -> list:
        """
        Extra WHERE conditions required to make a given sort meaningful.
        Sorting by salary excludes vacancies with no salary, since a null salary
        has no defined position in an ascending/descending order.

        :param sort_by: column or engagement metric to sort by, or None
        :return: list of SQLAlchemy conditions, to be applied with .where(*conditions)
        """
        if sort_by == "salary":
            return [VacancyModel.salary.isnot(None)]
        return []

    @request
    async def get_all(
        self,
        session: AsyncSession,
        limit: int | None = None,
        offset: int = 0,
        sort_by: VacancySortField | None = None,
        order: SortOrder = "asc",
    ) -> tuple[list[VacancyModel], int]:
        conditions = self._sort_conditions(sort_by)

        query = select(VacancyModel).options(
            selectinload(VacancyModel.company),
            selectinload(VacancyModel.skills),
        ).where(*conditions)

        query = self._apply_sort(query, sort_by, order)
        query = self._paginate(query, limit, offset)

        items = list((await session.execute(query)).scalars().all())
        total = await self._count(session, *conditions)
        return items, total

    @request
    async def get_by_id(self, model_id: int, session: AsyncSession) -> VacancyModel | None:
        result = await session.execute(
            select(VacancyModel)
            .where(VacancyModel.id == model_id)
            .options(
                selectinload(VacancyModel.company),
                selectinload(VacancyModel.skills),
            )
        )
        return result.scalars().one_or_none()

    @request
    async def get_by_ids(self, vacancy_ids: list[int], session: AsyncSession) -> list[VacancyModel]:
        result = await session.execute(
            select(VacancyModel)
            .where(VacancyModel.id.in_(vacancy_ids))
            .options(selectinload(VacancyModel.company), selectinload(VacancyModel.skills))
        )
        return list(result.scalars().all())

    @request
    async def get_platforms(self, session: AsyncSession) -> list[str]:
        """
        Returns the distinct platform values used across all vacancies, sorted alphabetically.

        :param session: sqlalchemy.AsyncSession
        :return: list of distinct platform names
        """
        result = await session.execute(
            select(VacancyModel.platform).distinct().order_by(VacancyModel.platform)
        )
        return list(result.scalars().all())

    @request
    async def get_by_skills(self, skills_id: list[int], session: AsyncSession) -> list[VacancyModel]:
        subquery = (select(VacancySkillModel.vacancy_id)
                 .where(VacancySkillModel.skill_id.in_(skills_id))
                 .group_by(VacancySkillModel.vacancy_id)
                 .having(count(VacancySkillModel.vacancy_id) == len(skills_id)))

        query = (
            select(VacancyModel)
            .where(VacancyModel.id.in_(subquery))
            .options(
                selectinload(VacancyModel.company),
                selectinload(VacancyModel.skills),
            )
        )

        result = await session.execute(query)
        return list(result.scalars().all())

    @staticmethod
    def _build_conditions(filters: VacancyFilterSchema) -> list:
        """
        Translates a VacancyFilterSchema into a list of WHERE conditions; a filter
        left as None does not contribute a condition.

        :param filters: VacancyFilterSchema - optional filter values
        :return: list of SQLAlchemy conditions, to be applied with .where(*conditions)
        """
        conditions = []
        if filters.job_title is not None:
            conditions.append(VacancyModel.job_title.ilike(f"%{filters.job_title}%"))
        if filters.salary_min is not None:
            conditions.append(VacancyModel.salary >= filters.salary_min)
        if filters.salary_max is not None:
            conditions.append(VacancyModel.salary <= filters.salary_max)
        if filters.place is not None:
            conditions.append(VacancyModel.place.ilike(f"%{filters.place}%"))
        if filters.grade is not None:
            conditions.append(VacancyModel.grade == filters.grade)
        if filters.format is not None:
            conditions.append(VacancyModel.format == filters.format)
        if filters.platform is not None:
            conditions.append(VacancyModel.platform == filters.platform)
        if filters.company_id is not None:
            conditions.append(VacancyModel.company_id == filters.company_id)
        return conditions

    @request
    async def get_filtered(
        self,
        filters: VacancyFilterSchema,
        session: AsyncSession,
        limit: int | None = None,
        offset: int = 0,
        sort_by: VacancySortField | None = None,
        order: SortOrder = "asc",
    ) -> tuple[list[VacancyModel], int]:
        """
        Returns vacancies matching every given filter; a filter left as None is not applied. \n

        :param filters: VacancyFilterSchema - optional filter values
        :param session: sqlalchemy.AsyncSession
        :param limit: max number of vacancies to return, or None for no limit
        :param offset: number of matching vacancies to skip
        :param sort_by: column to sort by, or None to leave the result unsorted
        :param order: "asc" or "desc"
        :return: tuple of (vacancies matching all provided filters, total matching count)
        """
        conditions = self._build_conditions(filters) + self._sort_conditions(sort_by)

        query = select(VacancyModel).options(
            selectinload(VacancyModel.company),
            selectinload(VacancyModel.skills),
        ).where(*conditions)

        query = self._apply_sort(query, sort_by, order)
        query = self._paginate(query, limit, offset)

        items = list((await session.execute(query)).scalars().all())
        total = await self._count(session, *conditions)
        return items, total
