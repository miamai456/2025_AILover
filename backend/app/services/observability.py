import json
import logging
import os
import time
from contextlib import contextmanager
from typing import Any, Iterator

_logger = logging.getLogger("ailover")
if not _logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(handler)
_logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())


def log_event(event: str, **fields: Any) -> None:
    payload = {
        "event": event,
        "ts": round(time.time(), 3),
        **fields,
    }
    _logger.info(json.dumps(payload, ensure_ascii=False, default=str))


@contextmanager
def timed_event(event: str, **fields: Any) -> Iterator[dict[str, Any]]:
    started = time.perf_counter()
    context = dict(fields)
    try:
        yield context
        log_event(event, status="ok", duration_ms=round((time.perf_counter() - started) * 1000, 2), **context)
    except Exception as exc:
        log_event(event, status="error", error=str(exc), duration_ms=round((time.perf_counter() - started) * 1000, 2), **context)
        raise
