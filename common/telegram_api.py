"""Minimal Telegram Bot API client built on the standard library only.

No third-party packages are needed, which keeps the demo bots easy to run and
easy to test: the HTTP layer is injectable, so tests never touch the network.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable

API_ROOT = "https://api.telegram.org"


class TelegramError(RuntimeError):
    """Raised when the Bot API returns ok=false or the request fails."""


def _default_post(url: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # Telegram puts details in the body
        body = exc.read().decode("utf-8", "replace")
        raise TelegramError(f"HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise TelegramError(f"Network error: {exc.reason}") from exc


class TelegramAPI:
    def __init__(
        self,
        token: str,
        post: Callable[[str, dict[str, Any], float], dict[str, Any]] = _default_post,
    ) -> None:
        if not token:
            raise ValueError("Bot token is empty")
        self._base = f"{API_ROOT}/bot{token}"
        self._post = post

    def call(self, method: str, timeout: float = 15, **params: Any) -> Any:
        body = {k: v for k, v in params.items() if v is not None}
        result = self._post(f"{self._base}/{method}", body, timeout)
        if not result.get("ok"):
            raise TelegramError(result.get("description", "unknown Telegram error"))
        return result["result"]

    def get_updates(self, offset: int | None = None, timeout: int = 30) -> list[dict]:
        # Telegram's own "timeout" parameter is the long-poll length in seconds,
        # so it is sent in the body while the HTTP timeout is a little longer.
        body = {"timeout": timeout}
        if offset is not None:
            body["offset"] = offset
        result = self._post(f"{self._base}/getUpdates", body, timeout + 10)
        if not result.get("ok"):
            raise TelegramError(result.get("description", "getUpdates failed"))
        return result["result"]

    def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> dict:
        return self.call(
            "sendMessage",
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
        )

    def answer_callback_query(self, callback_query_id: str, text: str | None = None) -> bool:
        return self.call(
            "answerCallbackQuery", callback_query_id=callback_query_id, text=text
        )
