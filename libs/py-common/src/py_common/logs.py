"""One log line per protocol step, named `<protocol>.<action>`, all carrying the same trace_id.

Example:  12:02:11 [info] a2a.send  service=orchestrator trace_id=r_7f to=data-agent
"""

import logging
import sys

import structlog

from py_common.config import settings


def setup_logging(service: str) -> None:
    renderer = (
        structlog.processors.JSONRenderer()
        if settings.log_format == "json"
        else structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="%H:%M:%S.%f" if settings.log_format == "console" else "iso"),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(settings.log_level)),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
    )
    structlog.contextvars.bind_contextvars(service=service)
    # Keep third-party chatter (httpx, uvicorn access, ADK internals) at WARNING so our steps stay readable.
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    logging.getLogger("google_adk.google.adk.telemetry").setLevel(logging.ERROR)  # "missing token usage" in replay


def bind_trace(trace_id: str | None) -> None:
    """Attach the trace id to every following log line of this request (contextvars are task-local)."""
    if trace_id:
        structlog.contextvars.bind_contextvars(trace_id=trace_id)


def get_logger():
    return structlog.get_logger()
