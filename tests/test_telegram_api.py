import pytest

from common.telegram_api import TelegramAPI, TelegramError


def test_send_message_builds_request_and_drops_none():
    calls = []

    def post(url, payload, timeout):
        calls.append((url, payload, timeout))
        return {"ok": True, "result": {"message_id": 1}}

    api = TelegramAPI("123:ABC", post=post)
    api.send_message(5, "hi")
    url, payload, _ = calls[0]
    assert url == "https://api.telegram.org/bot123:ABC/sendMessage"
    assert payload == {"chat_id": 5, "text": "hi"}  # None fields are not sent


def test_get_updates_uses_long_poll_timeout():
    calls = []

    def post(url, payload, timeout):
        calls.append((payload, timeout))
        return {"ok": True, "result": [{"update_id": 9}]}

    out = TelegramAPI("t", post=post).get_updates(offset=10, timeout=30)
    assert out == [{"update_id": 9}]
    assert calls[0] == ({"timeout": 30, "offset": 10}, 40)  # HTTP timeout > poll timeout


def test_api_error_raises():
    api = TelegramAPI("t", post=lambda *a: {"ok": False, "description": "Bad Request: chat not found"})
    with pytest.raises(TelegramError, match="chat not found"):
        api.send_message(1, "x")


def test_empty_token_rejected():
    with pytest.raises(ValueError):
        TelegramAPI("")
