import json

from greeter_bot.flow import Config, Greeter, format_lead


class FakeAPI:
    def __init__(self):
        self.sent = []
        self.callbacks = []

    def send_message(self, chat_id, text, reply_markup=None, parse_mode=None):
        self.sent.append({"chat_id": chat_id, "text": text, "markup": reply_markup, "mode": parse_mode})

    def answer_callback_query(self, cb_id, text=None):
        self.callbacks.append(cb_id)


def msg(chat_id, text, user_id=7, username="anna"):
    return {"message": {"chat": {"id": chat_id}, "text": text, "from": {"id": user_id, "username": username}}}


def make(tmp_path, team=-100):
    api = FakeAPI()
    return api, Greeter(api, Config(team_chat_id=team, leads_file=tmp_path / "leads.jsonl"))


def test_full_flow_forwards_lead_and_saves_it(tmp_path):
    api, bot = make(tmp_path)
    bot.handle_update(msg(1, "/start"))
    assert api.sent[-1]["markup"]["inline_keyboard"][0][0]["callback_data"] == "svc:0"

    bot.handle_update({"callback_query": {"id": "cb1", "data": "svc:1", "message": {"chat": {"id": 1}}}})
    assert api.callbacks == ["cb1"]
    for text in ["Anna", "anna@example.com", "I need a shop bot"]:
        bot.handle_update(msg(1, text))

    team_msgs = [m for m in api.sent if m["chat_id"] == -100]
    assert len(team_msgs) == 1
    assert "Telegram bot" in team_msgs[0]["text"] and "anna@example.com" in team_msgs[0]["text"]
    assert team_msgs[0]["mode"] == "HTML"
    assert "Thank you, Anna" in api.sent[-1]["text"]

    saved = json.loads((tmp_path / "leads.jsonl").read_text().splitlines()[0])
    assert saved["service"] == "Telegram bot" and saved["telegram_username"] == "anna"
    assert 1 not in bot.sessions  # session cleaned up


def test_text_outside_flow_gets_hint(tmp_path):
    api, bot = make(tmp_path)
    bot.handle_update(msg(1, "hello"))
    assert "/start" in api.sent[-1]["text"]


def test_cancel_resets_session(tmp_path):
    api, bot = make(tmp_path)
    bot.handle_update(msg(1, "/start"))
    bot.handle_update({"callback_query": {"id": "c", "data": "svc:0", "message": {"chat": {"id": 1}}}})
    bot.handle_update(msg(1, "/cancel"))
    bot.handle_update(msg(1, "Anna"))
    assert "/start" in api.sent[-1]["text"]


def test_long_name_is_rejected_and_step_kept(tmp_path):
    api, bot = make(tmp_path)
    bot.handle_update(msg(1, "/start"))
    bot.handle_update({"callback_query": {"id": "c", "data": "svc:0", "message": {"chat": {"id": 1}}}})
    bot.handle_update(msg(1, "x" * 200))
    assert bot.sessions[1].step == "name"


def test_bad_callback_data_is_ignored(tmp_path):
    api, bot = make(tmp_path)
    bot.handle_update({"callback_query": {"id": "c", "data": "svc:99", "message": {"chat": {"id": 1}}}})
    bot.handle_update({"callback_query": {"id": "c", "data": "evil", "message": {"chat": {"id": 1}}}})
    assert api.sent == []


def test_id_command_works_anywhere(tmp_path):
    api, bot = make(tmp_path)
    bot.handle_update(msg(-555, "/id@my_bot"))
    assert "-555" in api.sent[-1]["text"]


def test_user_text_is_html_escaped():
    out = format_lead({"name": "<b>x</b>", "message": "<script>", "service": "S", "contact": "c"})
    assert "<script>" not in out and "&lt;script&gt;" in out


def test_no_team_chat_only_saves(tmp_path):
    api, bot = make(tmp_path, team=None)
    bot.handle_update(msg(1, "/start"))
    bot.handle_update({"callback_query": {"id": "c", "data": "svc:0", "message": {"chat": {"id": 1}}}})
    for t in ["A", "a@b.c", "hi"]:
        bot.handle_update(msg(1, t))
    assert all(m["chat_id"] == 1 for m in api.sent)
    assert (tmp_path / "leads.jsonl").exists()
