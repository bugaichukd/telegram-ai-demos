"""Turn a customer question into an answer grounded in the FAQ.

Rules that make this safe for a business bot:
  * the model only sees retrieved FAQ entries and is told to answer from them;
  * if nothing relevant is found, the bot does NOT guess: it hands over to a human;
  * without an API key it still works, replying with the best matching entry.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from common import llm
from faq_bot.retrieval import Index

SYSTEM_PROMPT = (
    "You are the support assistant of a small business. Answer the customer's "
    "question using ONLY the FAQ excerpts provided. Be brief and friendly (2-4 sentences). "
    "If the excerpts do not contain the answer, reply with exactly: NO_ANSWER. "
    "Never invent prices, times or policies. Reply in the customer's language."
)

HANDOFF = "I'm not sure about that one, so I've passed your question to our team. They'll reply here soon."


@dataclass
class Answer:
    text: str
    handoff: bool  # True when a human should take over


def answer_question(
    question: str,
    index: Index,
    ask: Callable[[str, str], str] | None = None,
) -> Answer:
    hits = index.search(question)
    if not hits:
        return Answer(HANDOFF, True)

    if ask is None:  # offline mode: no model, return the best entry as is
        return Answer(hits[0][0].body, False)

    context = "\n\n".join(f"[{e.title}]\n{e.body}" for e, _ in hits)
    prompt = f"FAQ excerpts:\n{context}\n\nCustomer question: {question}"
    try:
        reply = ask(SYSTEM_PROMPT, prompt)
    except llm.LLMError:
        return Answer(hits[0][0].body, False)  # model down: degrade gracefully
    if "NO_ANSWER" in reply:
        return Answer(HANDOFF, True)
    return Answer(reply, False)
