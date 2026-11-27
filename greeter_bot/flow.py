"""Conversation logic for the greeter bot.

The flow is a small state machine kept separate from Telegram I/O, so it can be
unit-tested with a fake API object. Per chat it walks through:

    /start -> choose a service -> name -> contact -> short description -> done

When the client finishes, the lead is sent to the team's private chat and
appended to leads.jsonl.
"""
from __future__ import annotations

import html
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_NAME = 80
MAX_CONTACT = 120
MAX_MESSAGE = 1500


@dataclass
class Config:
    team_chat_id: int | str | None
    company: str = "Northwind Studio"
    services: list[str] = field(
        default_factory=lambda: ["Website", "Telegram bot", "Online store", "Something else"]
    )
    leads_file: Path = Path("leads.jsonl")


@dataclass
class Session:
    step: str = "idle"  # idle | name | contact | message
    service: str = ""
    name: str = ""
    contact: str = ""


class Greeter:
    def __init__(self, api: Any, config: Config) -> None:
        self.api = api
        self.cfg = config
        self.sessions: dict[int, Session] = {}

    # ---------- entry point ----------
    def handle_update(self, update: dict) -> None:
        if "callback_query" in update:
            self._on_callback(update["callback_query"])
        elif "message" in update:
            self._on_message(update["message"])

    # ---------- handlers ----------
    def _on_message(self, msg: dict) -> None:
        chat_id = msg["chat"]["id"]
        text = (msg.get("text") or "").strip()
        if not text:
            self.api.send_message(chat_id, "Please send text, I can't read other formats yet.")
            return

        command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        if command == "/id":  # handy while setting the bot up
            self.api.send_message(chat_id, f"This chat's ID: {chat_id}")
            return
        if command == "/start":
            self._start(chat_id)
            return
        if command == "/cancel":
            self.sessions.pop(chat_id, None)
            self.api.send_message(chat_id, "Cancelled. Send /start whenever you're ready.")
            return

        session = self.sessions.get(chat_id)
        if session is None or session.step == "idle":
            self.api.send_message(chat_id, "Send /start to leave a request.")
            return
        self._advance(chat_id, session, msg, text)

    def _on_callback(self, cb: dict) -> None:
        chat_id = cb["message"]["chat"]["id"]
        self.api.answer_callback_query(cb["id"])
        data = cb.get("data", "")
        if not data.startswith("svc:"):
            return
        try:
            service = self.cfg.services[int(data[4:])]
        except (ValueError, IndexError):
            return
        self.sessions[chat_id] = Session(step="name", service=service)
        self.api.send_message(chat_id, f"Great, {service}. What's your name?")

    # ---------- steps ----------
    def _start(self, chat_id: int) -> None:
        self.sessions[chat_id] = Session()
        keyboard = {
            "inline_keyboard": [
                [{"text": s, "callback_data": f"svc:{i}"}]
                for i, s in enumerate(self.cfg.services)
            ]
        }
        self.api.send_message(
            chat_id,
            f"Hi! Welcome to {self.cfg.company}. What can we help you with?",
            reply_markup=keyboard,
        )

    def _advance(self, chat_id: int, s: Session, msg: dict, text: str) -> None:
        if s.step == "name":
            if len(text) > MAX_NAME:
                self.api.send_message(chat_id, f"That's a bit long, please keep it under {MAX_NAME} characters.")
                return
            s.name = text
            s.step = "contact"
            self.api.send_message(chat_id, "Thanks! How can we reach you: email, phone or @username?")
        elif s.step == "contact":
            if len(text) > MAX_CONTACT:
                self.api.send_message(chat_id, "Please send just a short contact: email, phone or @username.")
                return
            s.contact = text
            s.step = "message"
            self.api.send_message(chat_id, "Last one: describe what you need in a few sentences.")
        elif s.step == "message":
            if len(text) > MAX_MESSAGE:
                self.api.send_message(chat_id, f"Please keep it under {MAX_MESSAGE} characters.")
                return
            self._finish(chat_id, s, msg, text)

    def _finish(self, chat_id: int, s: Session, msg: dict, text: str) -> None:
        lead = {
            "ts": int(time.time()),
            "service": s.service,
            "name": s.name,
            "contact": s.contact,
            "message": text,
            "telegram_id": msg.get("from", {}).get("id"),
            "telegram_username": msg.get("from", {}).get("username"),
        }
        self._save(lead)
        self._notify_team(lead)
        self.sessions.pop(chat_id, None)
        self.api.send_message(
            chat_id, f"Thank you, {s.name}! We've got your request and will get back to you soon."
        )

    # ---------- outputs ----------
    def _save(self, lead: dict) -> None:
        with self.cfg.leads_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(lead, ensure_ascii=False) + "\n")

    def _notify_team(self, lead: dict) -> None:
        if not self.cfg.team_chat_id:
            return
        self.api.send_message(
            self.cfg.team_chat_id, format_lead(lead), parse_mode="HTML"
        )


def format_lead(lead: dict) -> str:
    """HTML message for the team chat. All user text is escaped."""
    esc = lambda v: html.escape(str(v or "-"))
    who = esc(lead.get("name"))
    uid = lead.get("telegram_id")
    if uid:
        who = f'<a href="tg://user?id={int(uid)}">{who}</a>'
    username = f" (@{esc(lead['telegram_username'])})" if lead.get("telegram_username") else ""
    return (
        "<b>New request</b>\n"
        f"Service: {esc(lead.get('service'))}\n"
        f"Client: {who}{username}\n"
        f"Contact: {esc(lead.get('contact'))}\n\n"
        f"{esc(lead.get('message'))}"
    )
