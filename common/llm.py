"""Tiny LLM helper (standard library only) for Anthropic, OpenAI and Gemini APIs.

Choose the provider with LLM_PROVIDER=anthropic|openai|gemini (default: anthropic)
and set ANTHROPIC_API_KEY, OPENAI_API_KEY or GEMINI_API_KEY. The model comes from
LLM_MODEL.
The HTTP layer is injectable so tests can run offline.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable

Post = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


class LLMError(RuntimeError):
    pass


def _default_post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise LLMError(f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"Network error: {exc.reason}") from exc


def is_configured(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    provider = env.get("LLM_PROVIDER", "anthropic").lower()
    key = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}.get(
        provider, "ANTHROPIC_API_KEY"
    )
    return bool(env.get(key))


def ask(
    system: str,
    user: str,
    *,
    env: dict[str, str] | None = None,
    post: Post = _default_post,
    max_tokens: int = 400,
    timeout: float = 30,
) -> str:
    """Send one system+user prompt and return the model's text answer."""
    env = os.environ if env is None else env
    provider = env.get("LLM_PROVIDER", "anthropic").lower()

    if provider == "openai":
        key = env.get("OPENAI_API_KEY")
        if not key:
            raise LLMError("OPENAI_API_KEY is not set")
        data = post(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {key}"},
            {
                "model": env.get("LLM_MODEL", "gpt-4o-mini"),
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout,
        )
        try:
            return data["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, AttributeError) as exc:
            raise LLMError(f"Unexpected OpenAI response: {data}") from exc

    if provider == "gemini":
        key = env.get("GEMINI_API_KEY")
        if not key:
            raise LLMError("GEMINI_API_KEY is not set")
        model = env.get("LLM_MODEL", "gemini-2.5-flash")
        data = post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            {"x-goog-api-key": key},
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"maxOutputTokens": max_tokens},
            },
            timeout,
        )
        try:
            return "".join(
                part.get("text", "") for part in data["candidates"][0]["content"]["parts"]
            ).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected Gemini response: {data}") from exc

    if provider != "anthropic":
        raise LLMError(f"Unknown LLM_PROVIDER: {provider}")
    key = env.get("ANTHROPIC_API_KEY")
    if not key:
        raise LLMError("ANTHROPIC_API_KEY is not set")
    data = post(
        "https://api.anthropic.com/v1/messages",
        {"x-api-key": key, "anthropic-version": "2023-06-01"},
        {
            "model": env.get("LLM_MODEL", "claude-haiku-5-5"),
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout,
    )
    try:
        return "".join(
            block["text"] for block in data["content"] if block.get("type") == "text"
        ).strip()
    except (KeyError, TypeError) as exc:
        raise LLMError(f"Unexpected Anthropic response: {data}") from exc
