import os
import threading
import time
from collections import defaultdict
from typing import Any

from .llm import active_model_config

_lock = threading.Lock()
_counters: dict[str, float] = defaultdict(float)
_events: list[dict[str, Any]] = []
_MAX_EVENTS = int(os.getenv("METRICS_MAX_EVENTS", "200"))


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = max(len(text) - cjk, 0)
    return max(1, cjk + other // 4)


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    input_price = float(os.getenv("LLM_INPUT_PRICE_PER_1M", "0") or 0)
    output_price = float(os.getenv("LLM_OUTPUT_PRICE_PER_1M", "0") or 0)
    return (input_tokens / 1_000_000) * input_price + (output_tokens / 1_000_000) * output_price


def record_chat_metrics(
    request_id: str,
    character_id: str,
    input_text: str,
    system_prompt: str,
    output_text: str,
    duration_ms: float,
) -> dict[str, Any]:
    config = active_model_config()
    input_tokens = estimate_tokens(system_prompt) + estimate_tokens(input_text)
    output_tokens = estimate_tokens(output_text)
    cost = estimate_cost(input_tokens, output_tokens)
    event = {
        "request_id": request_id,
        "provider": config["provider"],
        "model": config["model"],
        "character_id": character_id,
        "input_tokens_est": input_tokens,
        "output_tokens_est": output_tokens,
        "cost_est": round(cost, 8),
        "duration_ms": duration_ms,
        "ts": round(time.time(), 3),
    }
    with _lock:
        _counters["chat_requests_total"] += 1
        _counters["input_tokens_est_total"] += input_tokens
        _counters["output_tokens_est_total"] += output_tokens
        _counters["cost_est_total"] += cost
        _counters["latency_ms_total"] += duration_ms
        _events.append(event)
        del _events[:-_MAX_EVENTS]
    return event


def record_chat_error() -> None:
    with _lock:
        _counters["chat_errors_total"] += 1


def snapshot_metrics() -> dict[str, Any]:
    with _lock:
        counters = dict(_counters)
        events = list(_events)
    total = counters.get("chat_requests_total", 0) or 0
    avg_latency = counters.get("latency_ms_total", 0) / total if total else 0
    return {
        "counters": {key: round(value, 6) for key, value in counters.items()},
        "derived": {"avg_latency_ms": round(avg_latency, 2)},
        "recent_chat_events": events[-25:],
        "active_model": active_model_config(),
    }


def prometheus_text() -> str:
    snap = snapshot_metrics()
    lines = []
    for key, value in snap["counters"].items():
        metric = "ailover_" + key
        lines.append(f"# TYPE {metric} counter")
        lines.append(f"{metric} {value}")
    lines.append("# TYPE ailover_avg_latency_ms gauge")
    lines.append(f"ailover_avg_latency_ms {snap['derived']['avg_latency_ms']}")
    return "\n".join(lines) + "\n"
