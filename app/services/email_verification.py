import asyncio
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from math import ceil
from uuid import uuid4

from decouple import config
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import SessionFactory
from app.db.models.EmailVerificationModel import (
    EmailVerificationModel,
    EmailVerificationPurposeEnum as Purpose,
    EmailVerificationStatusEnum as Status,
)
from app.db.models.UserModel import RoleEnum, UserModel
from app.repositories.UserRepository import UserRepository
from app.schemas.email_verification import EmailCodeConfirmationSchema, EmailCodeSentSchema, EmailChangeRequestSchema
from app.schemas.user import UserCreateSchema
from app.services.email import EmailDeliveryError, send_email
from logging_config import get_logger
from security import hash_password, verify_password

logger = get_logger(__name__)

CODE_LIFETIME = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(minutes=5)
BLOCK_DURATION = timedelta(hours=1)
MAX_FAILED_VERIFICATIONS = 5
MAX_SENDS_PER_CYCLE = 3

# A send holds a DB connection until SMTP responds. Leave pool capacity for other routes.
send_slots = asyncio.Semaphore(3)


class EmailVerificationError(Exception):
    def __init__(self, status_code: int, detail: str, *, retry_after: int | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.retry_after = retry_after


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _retry_later(detail: str, until: datetime, now: datetime) -> EmailVerificationError:
    return EmailVerificationError(429, detail, retry_after=ceil((until - now).total_seconds()))


def _code_digest(verification: EmailVerificationModel, code: str) -> bytes:
    key = config("EMAIL_VERIFICATION_SECRET", default="").encode()
    if len(key) < 32:
        raise EmailVerificationError(503, "Email verification is not configured")
    return hmac.digest(key, verification.email_verification_id.bytes + code.encode("ascii"), hashlib.sha256)


async def _locked_user(session: AsyncSession, user_id: int) -> UserModel:
    user = await session.get(UserModel, user_id, with_for_update=True)
    if user is None:
        raise EmailVerificationError(401, "Authentication required")
    if user.role == RoleEnum.BLOCKED:
        raise EmailVerificationError(403, "Account is blocked")
    return user


async def _check_email_available(session: AsyncSession, email: str) -> None:
    # Check legacy addresses with mixed case. The DB unique constraint handles concurrent writes.
    taken = await session.scalar(select(select(UserModel.id).where(func.lower(UserModel.email) == email).exists()))
    if taken:
        raise EmailVerificationError(409, "Email is already registered")


async def _issue_code(
    session: AsyncSession,
    email: str,
    purpose: Purpose,
    user_id: int | None = None,
) -> EmailCodeSentSchema:
    matching = EmailVerificationModel.email == email if user_id is None else EmailVerificationModel.user_id == user_id
    verification = await session.scalar(
        select(EmailVerificationModel).where(EmailVerificationModel.purpose == purpose, matching).with_for_update()
    )
    now = _now()
    reset_cycle = False
    if verification is not None:
        if verification.blocked_until is not None:
            if now < verification.blocked_until:
                raise _retry_later("Email verification is blocked", verification.blocked_until, now)
            reset_cycle = True
        elif verification.last_sent_at is not None:
            if verification.send_count >= MAX_SENDS_PER_CYCLE:
                next_cycle = verification.last_sent_at + BLOCK_DURATION
                if now < next_cycle:
                    raise _retry_later("Email code send limit reached", next_cycle, now)
                reset_cycle = True
            else:
                resend_after = verification.last_sent_at + RESEND_COOLDOWN
                if now < resend_after:
                    raise _retry_later("Email code was sent recently", resend_after, now)

    if verification is None:
        verification = EmailVerificationModel(
            email_verification_id=uuid4(), email=email, purpose=purpose, user_id=user_id,
            status=Status.IN_PROGRESS, send_count=0, failed_verify_count=0,
        )
        session.add(verification)
    elif reset_cycle:
        verification.status = Status.IN_PROGRESS
        verification.blocked_until = None
        verification.send_count = 0
        verification.failed_verify_count = 0
        verification.email_verification_id = uuid4()
    elif verification.email != email:
        verification.email_verification_id = uuid4()

    verification.email = email
    code = f"{secrets.randbelow(1_000_000):06d}"
    digest = _code_digest(verification, code)
    while verification.code_hmac == digest:
        code = f"{secrets.randbelow(1_000_000):06d}"
        digest = _code_digest(verification, code)
    verification.code_hmac = digest
    verification.expires_at = now + CODE_LIFETIME
    await session.flush()

    subject = "Код регистрации FindJob" if purpose == Purpose.REGISTRATION else "Код смены почты FindJob"
    await send_email(
        email, subject,
        f"Код FindJob: {code}\n\nОн действует 10 минут. Если вы не запрашивали код, проигнорируйте письмо.",
    )
    sent_at = _now()
    verification.expires_at = sent_at + CODE_LIFETIME
    verification.last_sent_at = sent_at
    verification.send_count += 1
    verification.updated_at = sent_at
    cooldown = BLOCK_DURATION if verification.send_count >= MAX_SENDS_PER_CYCLE else RESEND_COOLDOWN
    return EmailCodeSentSchema(
        email_verification_id=verification.email_verification_id,
        expires_at=verification.expires_at,
        resend_after=sent_at + cooldown,
    )


def _verify_code(
    verification: EmailVerificationModel | None, code: str, now: datetime,
) -> EmailVerificationError | None:
    if verification is None:
        return EmailVerificationError(400, "Invalid email verification or code")
    if verification.blocked_until is not None:
        if now < verification.blocked_until:
            return _retry_later("Email verification is blocked", verification.blocked_until, now)
        return EmailVerificationError(400, "Email code expired")
    if verification.last_sent_at is None or now >= verification.expires_at:
        return EmailVerificationError(400, "Email code expired")
    if hmac.compare_digest(_code_digest(verification, code), verification.code_hmac):
        return None

    verification.failed_verify_count += 1
    verification.updated_at = now
    if verification.failed_verify_count >= MAX_FAILED_VERIFICATIONS:
        verification.status = Status.BLOCKED
        verification.blocked_until = now + BLOCK_DURATION
        return _retry_later("Email verification is blocked", verification.blocked_until, now)
    return EmailVerificationError(400, "Invalid email verification or code")


async def request_registration_code(email: str) -> EmailCodeSentSchema:
    async with send_slots, SessionFactory.begin() as session:
        # A first request has no verification row to lock yet.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"findjob:registration:{email}"))))
        return await _issue_code(session, email, Purpose.REGISTRATION)


async def register_user(payload: UserCreateSchema, user_repository: UserRepository) -> UserModel:
    async with SessionFactory.begin() as session:
        verification = await session.scalar(
            select(EmailVerificationModel).where(
                EmailVerificationModel.email_verification_id == payload.email_verification_id,
                EmailVerificationModel.purpose == Purpose.REGISTRATION,
                EmailVerificationModel.email == payload.email,
            ).with_for_update()
        )
        now = _now()
        error = _verify_code(verification, payload.code, now)
        if error is None:
            await _check_email_available(session, payload.email)
            user = await user_repository.create_with_profile_in_session(
                user_data={
                    "email": payload.email, "phone": payload.phone, "email_verified_at": now,
                    "hashed_password": await hash_password(payload.password.get_secret_value()),
                },
                profile_data=payload.profile.model_dump(),
                session=session,
            )
            await session.delete(verification)
            return user

    # Failed attempts count even when the response is an error.
    raise error


async def request_email_change(current_user: UserModel, payload: EmailChangeRequestSchema) -> EmailCodeSentSchema:
    if not await verify_password(payload.current_password.get_secret_value(), current_user.hashed_password):
        raise EmailVerificationError(403, "Incorrect current password")

    async with send_slots, SessionFactory.begin() as session:
        user = await _locked_user(session, current_user.id)
        if user.hashed_password != current_user.hashed_password:
            raise EmailVerificationError(403, "Incorrect current password")
        if user.email.lower() == payload.new_email:
            raise EmailVerificationError(409, "Email is already set on this account")
        await _check_email_available(session, payload.new_email)
        return await _issue_code(session, payload.new_email, Purpose.EMAIL_CHANGE, user.id)


async def confirm_email_change(user_id: int, payload: EmailCodeConfirmationSchema) -> UserModel:
    async with SessionFactory.begin() as session:
        user = await _locked_user(session, user_id)
        verification = await session.scalar(
            select(EmailVerificationModel).where(
                EmailVerificationModel.email_verification_id == payload.email_verification_id,
                EmailVerificationModel.purpose == Purpose.EMAIL_CHANGE,
                EmailVerificationModel.user_id == user_id,
            ).with_for_update()
        )
        now = _now()
        error = _verify_code(verification, payload.code, now)
        if error is None:
            await _check_email_available(session, verification.email)
            previous_email = user.email
            user.email = verification.email
            user.email_verified_at = now
            await session.delete(verification)
            await session.flush()
            await session.refresh(user)

    if error is not None:
        raise error
    try:
        await send_email(
            previous_email, "Почта аккаунта FindJob изменена",
            "Адрес электронной почты аккаунта FindJob изменён. Если это сделали не вы, обратитесь в поддержку FindJob.",
        )
    except EmailDeliveryError:
        logger.warning("Could not notify user %s of an email change", user_id)
    return user
