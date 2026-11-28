"""Request ID + request logging middleware."""
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.context import request_id_ctx
from app.core.exceptions import REQUEST_ID_HEADER

logger = logging.getLogger(__name__)

# Only accept safe client-supplied IDs; anything else could be used for log injection.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Health probes fire constantly; keep them out of INFO logs.
_QUIET_PATHS = {"/health"}


def resolve_request_id(incoming: str | None) -> str:
    if incoming and _VALID_REQUEST_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id  # for code that has the Request (e.g. handlers)
        token = request_id_ctx.set(request_id)  # for code that only logs (via RequestIDFilter)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers[REQUEST_ID_HEADER] = request_id
            level = logging.DEBUG if request.url.path in _QUIET_PATHS else logging.INFO
            # Path only: never log the query string or body (they may hold personal data).
            logger.log(
                level,
                "request_completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)
