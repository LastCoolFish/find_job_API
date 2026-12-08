import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from firebase_admin import messaging
from firebase_admin.exceptions import FirebaseError
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from app.db.engine import SessionFactory, engine
from app.repositories.VacancyNotificationRepository import VacancyNotificationRepository
from app.services.push_notifications import PushConfigurationError, send_push_batch
from logging_config import get_logger

logger = get_logger(__name__)

MAX_ATTEMPTS = 4
SEND_TIMEOUT_SECONDS = 45
RETRYABLE_CODES = {"DEADLINE_EXCEEDED", "INTERNAL", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "UNKNOWN"}


def matching_line(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return f"Вам подходит {count} вакансия"
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return f"Вам подходят {count} вакансии"
    return f"Вам подходят {count} вакансий"


def retry_delay(error: Exception, attempt: int) -> timedelta:
    delay = timedelta(seconds=60 * 2 ** (attempt - 1))
    response = getattr(error, "http_response", None)
    if response is None or not (header := response.headers.get("Retry-After")):
        return delay

    try:
        if header.isdecimal():
            return max(delay, timedelta(seconds=int(header)))
        return max(delay, parsedate_to_datetime(header) - datetime.now(timezone.utc))
    except (ValueError, TypeError, OverflowError):
        return delay


async def deliver_next(repository: VacancyNotificationRepository) -> bool:
    # Keep one delivery locked until its result commits. Losing the connection releases the claim.
    async with SessionFactory.begin() as session:
        delivery = await repository.claim_delivery(session)
        if delivery is None:
            return False

        target = await repository.get_delivery_target(delivery, session)
        if target is None:
            delivery.status = "skipped"
            return True

        run_id, matched, total, token = target
        delivery.attempts += 1
        try:
            async with asyncio.timeout(SEND_TIMEOUT_SECONDS):
                result = await send_push_batch(
                    [token], title="Новые вакансии",
                    body=f"{matching_line(matched)}\nВсего новых вакансий: {total}",
                    data={"type": "vacancy_summary", "run_id": str(run_id),
                          "matched_count": str(matched), "total_count": str(total)},
                )
            response, = result.responses
            if response.success:
                delivery.status = "accepted"
                return True
            error = response.exception
        except (FirebaseError, TimeoutError, ValueError) as send_error:
            error = send_error

        if isinstance(error, messaging.UnregisteredError):
            await repository.remove_unregistered_token(delivery.device_id, token, session)
            delivery.status = "unregistered"
        elif delivery.attempts < MAX_ATTEMPTS and (
            isinstance(error, TimeoutError) or getattr(error, "code", None) in RETRYABLE_CODES
        ):
            delivery.available_at = func.clock_timestamp() + retry_delay(error, delivery.attempts)
        else:
            delivery.status = "failed"
            logger.warning("Vacancy push delivery id=%s failed (%s)", delivery.id, type(error).__name__)
        return True


async def run_worker() -> None:
    engine.echo = False
    repository = VacancyNotificationRepository()
    logger.info("Vacancy notification worker started")
    try:
        while True:
            try:
                prepared = await repository.prepare_next_run()
                delivered = await deliver_next(repository)
                if not prepared and not delivered:
                    await asyncio.sleep(2)
            except PushConfigurationError:
                logger.warning("Vacancy push paused: Firebase service account is unavailable")
                await asyncio.sleep(60)
            except (SQLAlchemyError, OSError) as error:
                logger.warning("Vacancy notification queue unavailable (%s)", type(error).__name__)
                await asyncio.sleep(5)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_worker())
