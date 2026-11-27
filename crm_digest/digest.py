"""Weekly CRM digest: read deals from a CSV export, summarise, send to Telegram.

CSV columns: id,company,stage,value,owner,created,last_activity,status,closed
  status: open | won | lost      dates: YYYY-MM-DD (closed is empty for open deals)

    python -m crm_digest.digest deals.csv                # print the digest
    python -m crm_digest.digest deals.csv --send         # also send via Telegram
    python -m crm_digest.digest deals.csv --today 2026-11-27 --days 7

The numbers are computed in plain Python (never by the model). The optional AI
step only turns those numbers into 2-3 sentences of commentary.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from common import llm
from common.telegram_api import TelegramAPI, TelegramError


@dataclass
class Deal:
    id: str
    company: str
    stage: str
    value: float
    owner: str
    created: date
    last_activity: date
    status: str
    closed: date | None


def load_deals(path: str | Path) -> list[Deal]:
    deals = []
    with open(path, newline="", encoding="utf-8") as fh:
        for n, row in enumerate(csv.DictReader(fh), start=2):
            try:
                deals.append(
                    Deal(
                        id=row["id"],
                        company=row["company"],
                        stage=row["stage"],
                        value=float(row["value"] or 0),
                        owner=row["owner"],
                        created=date.fromisoformat(row["created"]),
                        last_activity=date.fromisoformat(row["last_activity"]),
                        status=row["status"].strip().lower(),
                        closed=date.fromisoformat(row["closed"]) if row["closed"] else None,
                    )
                )
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{path}, line {n}: bad row ({exc})") from exc
    return deals


def summarise(deals: list[Deal], today: date, days: int = 7, stalled_after: int = 14) -> dict:
    since = today - timedelta(days=days)
    in_window = lambda d: d is not None and since < d <= today
    open_deals = [d for d in deals if d.status == "open"]
    won = [d for d in deals if d.status == "won" and in_window(d.closed)]
    lost = [d for d in deals if d.status == "lost" and in_window(d.closed)]

    by_stage: dict[str, dict] = {}
    for d in open_deals:
        s = by_stage.setdefault(d.stage, {"count": 0, "value": 0.0})
        s["count"] += 1
        s["value"] += d.value

    stalled = sorted(
        (d for d in open_deals if (today - d.last_activity).days > stalled_after),
        key=lambda d: -d.value,
    )
    decided = len(won) + len(lost)
    return {
        "period": (since + timedelta(days=1), today),
        "new": [d for d in deals if in_window(d.created)],
        "won": won,
        "lost": lost,
        "won_value": sum(d.value for d in won),
        "win_rate": (len(won) / decided) if decided else None,
        "pipeline_value": sum(d.value for d in open_deals),
        "by_stage": by_stage,
        "stalled": stalled,
        "stalled_after": stalled_after,
        "top_open": sorted(open_deals, key=lambda d: -d.value)[:3],
    }


def money(v: float) -> str:
    return f"${v:,.0f}"


def render(s: dict, today: date) -> str:
    a, b = s["period"]
    lines = [f"CRM weekly digest, {a:%d %b} - {b:%d %b %Y}", ""]
    lines.append(f"New deals: {len(s['new'])}")
    lines.append(f"Won: {len(s['won'])} ({money(s['won_value'])})")
    lines.append(f"Lost: {len(s['lost'])}")
    if s["win_rate"] is not None:
        lines.append(f"Win rate this week: {s['win_rate']:.0%}")
    lines += ["", f"Open pipeline: {money(s['pipeline_value'])}"]
    for stage, v in sorted(s["by_stage"].items(), key=lambda kv: -kv[1]["value"]):
        lines.append(f"  {stage}: {v['count']} deals, {money(v['value'])}")
    if s["stalled"]:
        lines += ["", f"Needs attention (no activity for {s['stalled_after']}+ days):"]
        for d in s["stalled"][:5]:
            lines.append(f"  {d.company}: {money(d.value)}, {d.owner}, quiet {(today - d.last_activity).days} days")
    if s["top_open"]:
        lines += ["", "Biggest open deals:"]
        lines += [f"  {d.company}: {money(d.value)} ({d.stage})" for d in s["top_open"]]
    return "\n".join(lines)


AI_SYSTEM = (
    "You are a sales operations analyst. Given a weekly CRM digest, write 2-3 short "
    "sentences: what stands out and the one action the team should take first. "
    "Use only the numbers in the digest. Do not invent facts."
)


def add_ai_comment(text: str, ask=None) -> str:
    ask = ask or llm.ask
    try:
        return f"{text}\n\nAI comment:\n{ask(AI_SYSTEM, text)}"
    except llm.LLMError as exc:
        print(f"AI comment skipped: {exc}", file=sys.stderr)
        return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv_file")
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--stalled-after", type=int, default=14)
    ap.add_argument("--ai", action="store_true", help="add a short AI comment (needs an API key)")
    ap.add_argument("--send", action="store_true", help="send to Telegram (BOT_TOKEN + TEAM_CHAT_ID)")
    args = ap.parse_args(argv)

    text = render(summarise(load_deals(args.csv_file), args.today, args.days, args.stalled_after), args.today)
    if args.ai:
        text = add_ai_comment(text)
    print(text)

    if args.send:
        token, chat = os.environ.get("BOT_TOKEN"), os.environ.get("TEAM_CHAT_ID")
        if not (token and chat):
            print("\nSet BOT_TOKEN and TEAM_CHAT_ID to use --send.", file=sys.stderr)
            return 1
        try:
            TelegramAPI(token).send_message(chat, text)
        except TelegramError as exc:
            print(f"\nCould not send: {exc}", file=sys.stderr)
            return 1
        print("\nSent to Telegram.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
