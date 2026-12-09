from collections.abc import Awaitable, Callable
from time import monotonic

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import IntegrityError

from app.services.email import EmailDeliveryError
from app.services.email_verification import EmailVerificationError


class EmailVerificationRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as error:
                details = [
                    {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                    for item in error.errors()
                ]
                return JSONResponse(status_code=422, content={"detail": details})
            except EmailVerificationError as error:
                headers = None if error.retry_after is None else {"Retry-After": str(error.retry_after)}
                raise HTTPException(error.status_code, detail=str(error), headers=headers) from None
            except EmailDeliveryError:
                raise HTTPException(503, detail="Could not send email. Try again later.") from None
            except IntegrityError as error:
                if getattr(error.orig, "sqlstate", None) != "23505":
                    raise
                raise HTTPException(409, detail="Email or username is already registered") from None

        return handle


class EmailRequestLimit:
    """Keep a bounded, per-process limit on requests to send verification emails."""

    def __init__(self) -> None:
        self.window = -1
        self.requests: dict[str, int] = {}

    async def __call__(self, request: Request) -> None:
        now = int(monotonic())
        window, elapsed = divmod(now, 60)
        if self.window != window:
            self.window = window
            self.requests.clear()

        # Use the address resolved by the ASGI server with its trusted proxy configuration.
        client = request.client.host if request.client else "unknown"
        count = self.requests.get(client, 0)
        if count >= 10 or (not count and len(self.requests) >= 4096):
            raise HTTPException(429, detail="Too many email code requests", headers={"Retry-After": str(60 - elapsed)})
        self.requests[client] = count + 1


limit_email_requests = EmailRequestLimit()
