from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import request
from app.db.models.DeviceTokenModel import DeviceTokenModel
from app.repositories.BaseRepository import BaseRepository


class DeviceTokenConflictError(Exception):
    """The token is registered to another installation."""


class DeviceTokenWriteError(Exception):
    """A registration failed without exposing database error details."""


class DeviceTokenRepository(BaseRepository[DeviceTokenModel]):
    model = DeviceTokenModel

    @request
    async def get_all_tokens(self, session: AsyncSession) -> list[str]:
        result = await session.scalars(select(DeviceTokenModel.token))
        return list(result.all())

    @request
    async def upsert(
        self, user_id: int, installation_id: UUID, token: str, session: AsyncSession,
        **device_data: str | None,
    ) -> None:
        values = {"user_id": user_id, "token": token, **device_data}
        statement = insert(DeviceTokenModel).values(installation_id=installation_id, **values)
        statement = statement.on_conflict_do_update(
            index_elements=[DeviceTokenModel.installation_id],
            set_={**{name: statement.excluded[name] for name in values}, "updated_at": func.clock_timestamp()},
        )

        try:
            # Serialize claims for the same token so expected conflicts never reach PostgreSQL's error log.
            await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(token, 0))))
            token_in_use = select(DeviceTokenModel.id).where(
                DeviceTokenModel.token == token, DeviceTokenModel.installation_id != installation_id
            ).exists()
            if await session.scalar(select(token_in_use)):
                raise DeviceTokenConflictError("FCM token is already registered to another installation")

            await session.execute(statement)
        except SQLAlchemyError as error:
            # Driver errors can contain the raw token in DETAIL even with hide_parameters enabled.
            if isinstance(error, IntegrityError):
                constraint = getattr(error.orig.__cause__, "constraint_name", None)
                if constraint == "device_tokens_token_key":
                    raise DeviceTokenConflictError("FCM token is already registered to another installation") from None
            raise DeviceTokenWriteError(f"Device token registration failed ({type(error).__name__})") from None
