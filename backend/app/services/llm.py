import json
import os
from typing import Iterator

import httpx

from .persona import build_system_prompt


DEEPSEEK_MODEL_ALIASES = {
    "flash": "deepseek-v4-flash",
    "pro": "deepseek-v4-pro",
    "deepseek-flash": "deepseek-v4-flash",
    "deepseek-pro": "deepseek-v4-pro",
}


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def resolve_model(provider: str, model: str) -> str:
    if provider == "deepseek":
        model = DEEPSEEK_MODEL_ALIASES.get(model, model)
    return model


def active_model_config() -> dict[str, str]:
    provider = os.getenv("LLM_PROVIDER", "dashscope").strip().lower()
    model = resolve_model(provider, os.getenv("LLM_MODEL", "qwen-plus").strip())
    return {"provider": provider, "model": model}


def chat_stream(messages: list[dict[str, str]], system_prompt: str) -> Iterator[str]:
    config = active_model_config()
    provider = config["provider"]
    model = config["model"]
    if provider == "dashscope":
        api_key = os.getenv("DASHSCOPE_API_KEY", "")
        if not api_key:
            raise RuntimeError("DASHSCOPE_API_KEY is not configured")
        yield from _call_dashscope_stream(api_key, model, messages, system_prompt)
        return
    if provider == "deepseek":
        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        if not api_key:
            raise RuntimeError("DEEPSEEK_API_KEY is not configured")
        yield from _call_openai_compatible_stream(
            api_key=api_key,
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            model=model,
            messages=messages,
            system_prompt=system_prompt,
        )
        return
    raise RuntimeError(f"Unsupported LLM provider: {provider}")


def _limited_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    return [{"role": m["role"], "content": m["content"]} for m in messages[-20:]]


def _call_openai_compatible_stream(
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    system_prompt: str,
) -> Iterator[str]:
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = f"{url}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, *_limited_messages(messages)],
        "stream": True,
        "temperature": _float_env("LLM_TEMPERATURE", 0.8),
        "max_tokens": _int_env("LLM_MAX_TOKENS", 512),
    }
    timeout = httpx.Timeout(
        connect=_float_env("LLM_CONNECT_TIMEOUT_SECONDS", 10.0),
        read=_float_env("LLM_READ_TIMEOUT_SECONDS", 120.0),
        write=30.0,
        pool=30.0,
    )
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=timeout) as client:
            with client.stream("POST", url, headers=headers, json=payload) as response:
                if response.status_code >= 400:
                    body = response.read().decode("utf-8", errors="replace")[:1000]
                    raise RuntimeError(f"LLM provider error: HTTP {response.status_code} {body}")
                for line in response.iter_lines():
                    if not line:
                        continue
                    if line.startswith("data: "):
                        line = line[6:].strip()
                    if line == "[DONE]":
                        break
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    choices = event.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if content:
                        yield content
    except Exception as e:
        raise RuntimeError(f"LLM call failed: {str(e)}") from e


def _call_dashscope_stream(api_key: str, model: str, messages: list[dict], system_prompt: str):
    import dashscope
    dashscope.api_key = api_key
    base_url = os.getenv("DASHSCOPE_HTTP_BASE_URL")
    if base_url:
        dashscope.base_http_api_url = base_url.rstrip("/")
    msgs = [{"role": "system", "content": system_prompt}, *_limited_messages(messages)]
    try:
        responses = dashscope.Generation.call(
            model=model,
            messages=msgs,
            result_format="message",
            stream=True,
            incremental_output=True,
            temperature=_float_env("LLM_TEMPERATURE", 0.8),
            max_tokens=_int_env("LLM_MAX_TOKENS", 512),
        )
        for resp in responses:
            if resp.status_code == 200 and resp.output and resp.output.get("choices"):
                yield resp.output["choices"][0]["message"]["content"]
            else:
                err_code = getattr(resp, "code", None) or resp.status_code
                err_msg = getattr(resp, "message", None) or ""
                req_id = getattr(resp, "request_id", None) or ""
                detail = f"{err_code} {err_msg}".strip() or "unknown"
                if req_id:
                    detail += f" (provider_request_id: {req_id})"
                raise RuntimeError(f"LLM provider error: {detail}")
    except Exception as e:
        raise RuntimeError(f"LLM call failed: {str(e)}") from e
