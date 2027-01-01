"""Request / run correlation context propagated to the model gateway."""

from contextvars import ContextVar

CURRENT_RUN_ID: ContextVar[str | None] = ContextVar("labcanvas_run_id", default=None)
CURRENT_REQUEST_ID: ContextVar[str | None] = ContextVar("labcanvas_request_id", default=None)
