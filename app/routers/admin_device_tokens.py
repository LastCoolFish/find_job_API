from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from app.repositories.DeviceTokenRepository import DeviceTokenRepository
from app.schemas.device_token import DeviceTokenOutSchema, PushBroadcastResultSchema, PushBroadcastSchema
from app.services.push_notifications import PushConfigurationError, PushSendError, broadcast_push
from dependencies import require_admin

router = APIRouter(
    prefix="/admin/device-tokens",
    tags=["push notifications"],
    dependencies=[Depends(require_admin)],
)

DeviceTokenRepoDep = Annotated[DeviceTokenRepository, Depends()]


@router.get("")
async def list_device_tokens(repository: DeviceTokenRepoDep, response: Response) -> list[DeviceTokenOutSchema]:
    """List registered installations and their current FCM tokens."""
    response.headers["Cache-Control"] = "no-store"
    devices = await repository.get_all()
    return [DeviceTokenOutSchema.model_validate(device) for device in devices]


@router.post(
    "",
    responses={
        502: {"description": "FCM did not confirm the broadcast"},
        503: {"description": "Firebase credentials are unavailable"},
    },
)
async def broadcast_to_devices(
    payload: PushBroadcastSchema, repository: DeviceTokenRepoDep
) -> PushBroadcastResultSchema:
    """Send a notification to every registered installation."""
    tokens = await repository.get_all_tokens()
    try:
        accepted = await broadcast_push(payload.text, tokens)
    except PushConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except PushSendError as error:
        raise HTTPException(status_code=502, detail=str(error)) from None
    return PushBroadcastResultSchema(total=len(tokens), accepted=accepted, failed=len(tokens) - accepted)
