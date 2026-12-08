import json
from functools import lru_cache

import firebase_admin
from decouple import config
from firebase_admin import credentials, messaging
from firebase_admin.exceptions import FirebaseError

from logging_config import get_logger

logger = get_logger(__name__)

FCM_BATCH_SIZE = 100


class PushConfigurationError(Exception):
    """The Firebase service account is missing or invalid."""


class PushSendError(Exception):
    """FCM did not return results for a batch."""


@lru_cache(maxsize=1)
def _firebase_app() -> firebase_admin.App:
    service_account_json = config("FIREBASE_SERVICE_ACCOUNT_JSON", default="")
    if not service_account_json:
        raise PushConfigurationError("Firebase service account is not configured")

    try:
        service_account = json.loads(service_account_json)
        if not isinstance(service_account, dict) or not service_account.get("project_id"):
            raise ValueError("Missing Firebase project ID")
        credential = credentials.Certificate(service_account)
        return firebase_admin.initialize_app(credential, options={"httpTimeout": 15}, name="findjob-push")
    except (ValueError, TypeError) as error:
        logger.error("Invalid Firebase service account (%s)", type(error).__name__)
        raise PushConfigurationError("Firebase service account configuration is invalid") from None


async def send_push_batch(
    tokens: list[str], *, title: str, body: str, data: dict[str, str] | None = None
) -> messaging.BatchResponse:
    message = messaging.MulticastMessage(
        tokens=tokens, notification=messaging.Notification(title=title, body=body), data=data
    )
    return await messaging.send_each_for_multicast_async(message, app=_firebase_app())


async def broadcast_push(text: str, tokens: list[str]) -> int:
    """Send the same notification to each listed token and count FCM acceptances."""
    targets = [token for token in tokens if token]
    if not targets:
        return 0

    accepted = 0
    for offset in range(0, len(targets), FCM_BATCH_SIZE):
        try:
            result = await send_push_batch(targets[offset:offset + FCM_BATCH_SIZE], title="FindJob", body=text)
        except (FirebaseError, ValueError) as error:
            logger.error("FCM broadcast batch failed (%s)", type(error).__name__)
            raise PushSendError("FCM did not confirm the entire broadcast") from None
        accepted += result.success_count
    return accepted
