from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import case

from app.db.models.EventModel import EventTypeEnum
from app.db.models.UserModel import UserModel
from dependencies import CurrentUser, require_admin, require_self
from logging_config import get_logger
from app.repositories.DeviceTokenRepository import DeviceTokenConflictError, DeviceTokenRepository
from app.repositories.EventRepository import EventRepository
from app.repositories.UserRepository import UserRepository
from app.routers.email_verification import EmailVerificationRoute, limit_email_requests
from app.schemas.common import PaginatedResponse, SortOrder
from app.schemas.device_token import DeviceTokenRegistrationSchema
from app.schemas.email_verification import EmailChangeRequestSchema, EmailCodeConfirmationSchema, EmailCodeSentSchema
from app.schemas.event import EventOutSchema
from app.schemas.user import UserCreateSchema, UserOutSchema, UserUpdateSchema, UserWithProfileOutSchema
from app.services.email_verification import confirm_email_change, register_user, request_email_change

logger = get_logger(__name__)

router = APIRouter(prefix="/users", tags=["users"])

UserRepoDep = Annotated[UserRepository, Depends()]
EventRepoDep = Annotated[EventRepository, Depends()]
DeviceTokenRepoDep = Annotated[DeviceTokenRepository, Depends()]


class DeviceTokenRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as error:
                # A missing field can cause FastAPI's error to include the entire request body.
                details = [
                    {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                    for item in error.errors()
                ]
                return JSONResponse(status_code=422, content={"detail": details})

        return handle


device_token_router = APIRouter(route_class=DeviceTokenRoute)
email_router = APIRouter(prefix="/users", tags=["users"], route_class=EmailVerificationRoute)


@device_token_router.post("/me/device-tokens", status_code=204, responses={409: {"description": "FCM token already registered"}})
async def register_device_token(
    payload: DeviceTokenRegistrationSchema,
    current_user: CurrentUser,
    device_token_repository: DeviceTokenRepoDep,
) -> None:
    """Synchronize one installation's push token and bind it to the authenticated user."""
    try:
        await device_token_repository.upsert(
            current_user.id, token=payload.token.get_secret_value(), **payload.model_dump(exclude={"token"})
        )
    except DeviceTokenConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


router.include_router(device_token_router)


@router.get("", dependencies=[Depends(require_admin)])
async def get_all_users(user_repository: UserRepoDep) -> list[UserOutSchema]:
    """
    The base endpoint `/users` returns all users.

    Access: admins only.

    :param user_repository: Depends(UserRepository)
    :return: all users
    """
    logger.info("Fetching all users")
    users = await user_repository.get_all()
    return [UserOutSchema.model_validate(user) for user in users]


@router.get("/{user_id}", dependencies=[Depends(require_self)])
async def get_user(user_id: int, user_repository: UserRepoDep) -> UserOutSchema:
    """
    The `/users/{user_id}` endpoint returns a single user by id.

    Access: only the user themselves.

    :param user_id: id of the user to return
    :param user_repository: Depends(UserRepository)
    :return: the user, or 404 if it does not exist
    """
    logger.info(f"Fetching user id={user_id}")
    user = await user_repository.get_by_id(user_id)
    if user is None:
        logger.warning(f"User id={user_id} not found")
        raise HTTPException(status_code=404, detail="User not found")
    return UserOutSchema.model_validate(user)


@router.get("/{user_id}/events", dependencies=[Depends(require_admin)])
async def get_user_events(
        user_id: int,
        user_repository: UserRepoDep,
        event_repository: EventRepoDep,
        event_type: EventTypeEnum | None = None,
        limit: Annotated[int | None, Query(ge=1, le=100)] = None,
        offset: Annotated[int, Query(ge=0)] = 0,
        order: SortOrder = "desc",
) -> PaginatedResponse[EventOutSchema]:
    """
    The `/users/{user_id}/events` endpoint returns the user's recorded activity
    (view start/end, link click, search), newest first by default.

    Access: admins only.

    :param user_id: id of the user whose events to return
    :param user_repository: Depends(UserRepository)
    :param event_repository: Depends(EventRepository)
    :param event_type: restrict to a single event type, or None for all types
    :param limit: max number of events to return, or None for no limit
    :param offset: number of matching events to skip
    :param order: "asc" or "desc", by occurred_at
    :return: the user's events, or 404 if the user does not exist
    """
    user = await user_repository.get_by_id(user_id)
    if user is None:
        logger.warning(f"User id={user_id} not found")
        raise HTTPException(status_code=404, detail="User not found")

    logger.info(
        f"Fetching events user_id={user_id} event_type={event_type} "
        f"limit={limit} offset={offset} order={order}"
    )
    events, total = await event_repository.get_by_user_id(
        user_id, limit=limit, offset=offset, event_type=event_type, order=order
    )
    return PaginatedResponse(
        items=[EventOutSchema.model_validate(event) for event in events],
        total=total,
        limit=limit,
        offset=offset,
    )


@email_router.post("", status_code=201)
async def create_user(payload: UserCreateSchema, user_repository: UserRepoDep) -> UserWithProfileOutSchema:
    """Verify the email code and register a user with their profile in one transaction."""
    user = await register_user(payload, user_repository)
    return UserWithProfileOutSchema.model_validate(user)


@email_router.post("/me/email-change", status_code=202, dependencies=[Depends(limit_email_requests)])
async def start_email_change(payload: EmailChangeRequestSchema, current_user: CurrentUser) -> EmailCodeSentSchema:
    """Send or resend a confirmation code to the new address after checking the password."""
    return await request_email_change(current_user, payload)


@email_router.post("/me/email-change/confirm")
async def complete_email_change(payload: EmailCodeConfirmationSchema, current_user: CurrentUser) -> UserOutSchema:
    """Confirm the new address and return the updated account."""
    user = await confirm_email_change(current_user.id, payload)
    return UserOutSchema.model_validate(user)


@router.put("/{user_id}", dependencies=[Depends(require_admin)])
async def update_user(user_id: int, payload: UserUpdateSchema, user_repository: UserRepoDep) -> UserOutSchema:
    """
    The `/users/{user_id}` PUT endpoint updates an existing user.

    Access: admins only.

    :param user_id: id of the user to update
    :param payload: UserUpdateSchema - fields to update
    :param user_repository: Depends(UserRepository)
    :return: the updated user, or 404 if it does not exist
    """
    logger.info(f"Updating user id={user_id}")
    changes = payload.model_dump(exclude_unset=True)
    if "email" in changes:
        changes["email_verified_at"] = case((UserModel.email == changes["email"], UserModel.email_verified_at))
    user = await user_repository.update_by_id(user_id, **changes)
    if user is None:
        logger.warning(f"User id={user_id} not found")
        raise HTTPException(status_code=404, detail="User not found")
    return UserOutSchema.model_validate(user)


@router.delete("/{user_id}", status_code=204, dependencies=[Depends(require_admin)])
async def delete_user(user_id: int, user_repository: UserRepoDep) -> None:
    """
    The `/users/{user_id}` DELETE endpoint deletes a user by id.

    Access: admins only.

    :param user_id: id of the user to delete
    :param user_repository: Depends(UserRepository)
    :return: None
    """
    logger.info(f"Deleting user id={user_id}")
    user = await user_repository.delete_by_id(user_id)
    if user is None:
        logger.warning(f"User id={user_id} not found")
        raise HTTPException(status_code=404, detail="User not found")
