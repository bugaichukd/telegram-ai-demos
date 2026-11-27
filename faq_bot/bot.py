"""Run the AI FAQ bot with long polling.

    export BOT_TOKEN=123:ABC
    export ANTHROPIC_API_KEY=...       # or LLM_PROVIDER=openai + OPENAI_API_KEY
    export TEAM_CHAT_ID=-1001234567    # optional: unanswered questions go here
    python -m faq_bot.bot
"""
import os
import sys
import time
from pathlib import Path

from common import llm
from common.telegram_api import TelegramAPI, TelegramError
from faq_bot.answering import answer_question
from faq_bot.retrieval import Index, load_entries

KB = Path(__file__).with_name("knowledge.md")


def handle(api, update, index, team_chat, ask):
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    if not text:
        return
    chat_id = msg["chat"]["id"]
    if text.startswith("/start"):
        api.send_message(chat_id, "Hi! Ask me anything about our studio: hours, booking, payments.")
        return
    result = answer_question(text[:500], index, ask)
    api.send_message(chat_id, result.text)
    if result.handoff and team_chat:
        who = msg.get("from", {})
        api.send_message(
            team_chat,
            f"Unanswered question from {who.get('first_name', 'a customer')} "
            f"(chat {chat_id}):\n{text[:500]}",
        )


def main() -> int:
    token = os.environ.get("BOT_TOKEN", "")
    if not token:
        print("Set BOT_TOKEN first (get one from @BotFather).", file=sys.stderr)
        return 1
    index = Index(load_entries(os.environ.get("KB_FILE", KB)))
    ask = llm.ask if llm.is_configured() else None
    if ask is None:
        print("No LLM key found: running in offline mode (best matching FAQ entry).")
    api, team = TelegramAPI(token), os.environ.get("TEAM_CHAT_ID") or None

    offset = None
    print("FAQ bot is running. Press Ctrl+C to stop.")
    while True:
        try:
            for update in api.get_updates(offset=offset, timeout=30):
                offset = update["update_id"] + 1
                try:
                    handle(api, update, index, team, ask)
                except TelegramError as exc:
                    print(f"Handler error: {exc}", file=sys.stderr)
        except TelegramError as exc:
            print(f"Polling error: {exc}; retrying in 5s", file=sys.stderr)
            time.sleep(5)
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
