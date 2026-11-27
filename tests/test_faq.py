from pathlib import Path

import pytest

from common import llm
from faq_bot.answering import HANDOFF, answer_question
from faq_bot.bot import handle
from faq_bot.retrieval import Index, load_entries, tokenize

KB = Path(__file__).parent.parent / "faq_bot" / "knowledge.md"


@pytest.fixture(scope="module")
def index():
    return Index(load_entries(KB))


def test_loads_all_entries(index):
    titles = [e.title for e in index.entries]
    assert "Opening hours" in titles and len(titles) == 7


@pytest.mark.parametrize(
    "question,expected",
    [
        ("What are your opening hours?", "Opening hours"),
        ("when are you open on saturday", "Opening hours"),
        ("can I cancel my appointment?", "Cancellation and rescheduling"),
        ("do you take credit cards", "Payment methods"),
        ("I have an allergy, is that ok?", "Allergies and sensitive skin"),
        ("how do I buy a gift card", "Gift cards"),
    ],
)
def test_retrieval_finds_right_entry(index, question, expected):
    hits = index.search(question)
    assert hits and hits[0][0].title == expected


def test_irrelevant_question_returns_nothing(index):
    assert index.search("what is the capital of Australia") == []


def test_offline_mode_returns_best_entry(index):
    a = answer_question("when are you open?", index, ask=None)
    assert "Tuesday to Saturday" in a.text and not a.handoff


def test_unknown_question_hands_off(index):
    a = answer_question("do you sell parking permits", index, ask=lambda s, u: "should not be called")
    assert a.handoff and a.text == HANDOFF


def test_model_gets_only_retrieved_context(index):
    seen = {}

    def fake_ask(system, user):
        seen["user"] = user
        return "We open at 10:00."

    a = answer_question("what time do you open", index, ask=fake_ask)
    assert a.text == "We open at 10:00." and not a.handoff
    assert "Opening hours" in seen["user"] and "Gift cards" not in seen["user"]


def test_model_saying_no_answer_hands_off(index):
    a = answer_question("is there parking near opening hours", index, ask=lambda s, u: "NO_ANSWER")
    assert a.handoff


def test_model_failure_falls_back_to_faq(index):
    def broken(system, user):
        raise llm.LLMError("down")

    a = answer_question("opening hours?", index, ask=broken)
    assert "Tuesday" in a.text and not a.handoff


def test_tokenize_drops_stopwords():
    assert tokenize("What are your opening hours?") == ["opening", "hour"]


class FakeAPI:
    def __init__(self):
        self.sent = []

    def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


def update(text, chat=1):
    return {"message": {"chat": {"id": chat}, "text": text, "from": {"first_name": "Anna"}}}


def test_bot_forwards_unanswered_to_team(index):
    api = FakeAPI()
    handle(api, update("do you sell parking permits"), index, team_chat=-9, ask=None)
    assert api.sent[0] == (1, HANDOFF)
    assert api.sent[1][0] == -9 and "parking permits" in api.sent[1][1]


def test_bot_answers_without_team_message(index):
    api = FakeAPI()
    handle(api, update("opening hours?"), index, team_chat=-9, ask=None)
    assert len(api.sent) == 1


# ---- LLM client request shapes (offline) ----
def test_llm_anthropic_request_and_parse():
    captured = {}

    def post(url, headers, payload, timeout):
        captured.update(url=url, headers=headers, payload=payload)
        return {"content": [{"type": "text", "text": " hi "}]}

    out = llm.ask("sys", "usr", env={"ANTHROPIC_API_KEY": "k"}, post=post)
    assert out == "hi" and captured["url"].endswith("/v1/messages")
    assert captured["headers"]["x-api-key"] == "k"
    assert captured["payload"]["system"] == "sys"


def test_llm_openai_request_and_parse():
    def post(url, headers, payload, timeout):
        assert "chat/completions" in url and headers["Authorization"] == "Bearer k"
        return {"choices": [{"message": {"content": "yo"}}]}

    assert llm.ask("s", "u", env={"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "k"}, post=post) == "yo"


def test_llm_gemini_request_and_parse():
    seen = {}

    def post(url, headers, payload, timeout):
        seen.update(url=url, headers=headers, payload=payload)
        return {"candidates": [{"content": {"parts": [{"text": "hi "}, {"text": "there"}]}}]}

    env = {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "k", "LLM_MODEL": "m1"}
    assert llm.ask("sys", "usr", env=env, post=post) == "hi there"
    assert seen["url"].endswith("/models/m1:generateContent")
    assert seen["headers"] == {"x-goog-api-key": "k"}
    assert seen["payload"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert llm.is_configured(env)
    assert not llm.is_configured({"LLM_PROVIDER": "gemini"})


def test_llm_missing_key_raises():
    with pytest.raises(llm.LLMError):
        llm.ask("s", "u", env={})
    assert not llm.is_configured({})
