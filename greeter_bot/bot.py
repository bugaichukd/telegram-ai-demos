"""Run the greeter bot with long polling.

    export BOT_TOKEN=123:ABC          # from @BotFather
    export TEAM_CHAT_ID=-1001234567   # chat where requests are forwarded
    python -m greeter_bot.bot
"""
import os
import sys
import time

from common.telegram_api import TelegramAPI, TelegramError
from greeter_bot.flow import Config, Greeter


def main() -> int:
    token = os.environ.get("BOT_TOKEN", "")
    if not token:
        print("Set BOT_TOKEN first (get one from @BotFather).", file=sys.stderr)
        return 1
    team = os.environ.get("TEAM_CHAT_ID") or None
    if team is None:
        print("TEAM_CHAT_ID is not set: leads will only be saved to leads.jsonl. "
              "Send /id to the bot in your team chat to find the ID.")
    cfg = Config(team_chat_id=team, company=os.environ.get("COMPANY_NAME", "Northwind Studio"))
    bot = Greeter(TelegramAPI(token), cfg)

    offset = None
    print("Greeter bot is running. Press Ctrl+C to stop.")
    while True:
        try:
            for update in bot.api.get_updates(offset=offset, timeout=30):
                offset = update["update_id"] + 1
                try:
                    bot.handle_update(update)
                except TelegramError as exc:  # one bad update must not stop the bot
                    print(f"Handler error: {exc}", file=sys.stderr)
        except TelegramError as exc:
            print(f"Polling error: {exc}; retrying in 5s", file=sys.stderr)
            time.sleep(5)
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
