import asyncio
import smtplib
import ssl
from contextlib import closing
from email.message import EmailMessage

from decouple import config

from logging_config import get_logger

logger = get_logger(__name__)


class EmailDeliveryError(Exception):
    pass


def _send_email(recipient: str, subject: str, body: str) -> None:
    host = config("SMTP_HOST", default="")
    sender = config("SMTP_FROM", default="")
    mode = config("SMTP_TLS_MODE", default="implicit")
    username = config("SMTP_USERNAME", default="")
    password = config("SMTP_PASSWORD", default="")
    if not host or not sender or mode not in {"implicit", "starttls", "none"}:
        raise EmailDeliveryError("SMTP is not configured")
    if bool(username) != bool(password) or (username and mode == "none"):
        raise EmailDeliveryError("SMTP credentials require TLS")

    try:
        port = config("SMTP_PORT", default=465, cast=int)
        message = EmailMessage()
        message["From"] = sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        tls = ssl.create_default_context()
        if mode == "implicit":
            smtp = smtplib.SMTP_SSL(host, port, timeout=5, context=tls)
        else:
            smtp = smtplib.SMTP(host, port, timeout=5)
        with closing(smtp):
            if mode == "starttls":
                smtp.starttls(context=tls)
            if username:
                smtp.login(username, password)
            smtp.send_message(message)
    except (OSError, ValueError, smtplib.SMTPException) as error:
        logger.warning("SMTP send failed: %s", type(error).__name__)
        raise EmailDeliveryError("Could not send email") from None


async def send_email(recipient: str, subject: str, body: str) -> None:
    await asyncio.to_thread(_send_email, recipient, subject, body)
