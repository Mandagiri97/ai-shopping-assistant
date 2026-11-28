"""Per-request context shared across the app without passing arguments around."""
from contextvars import ContextVar

# "-" means "no request in progress" (e.g. startup logs).
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
