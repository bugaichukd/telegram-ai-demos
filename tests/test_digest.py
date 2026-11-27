from datetime import date
from pathlib import Path

import pytest

from common import llm
from crm_digest.digest import Deal, add_ai_comment, load_deals, main, render, summarise

TODAY = date(2026, 11, 27)
SAMPLE = Path(__file__).parent.parent / "crm_digest" / "deals_sample.csv"


def deal(**kw):
    base = dict(id="1", company="Acme", stage="Lead", value=1000.0, owner="O",
                created=date(2026, 11, 1), last_activity=date(2026, 11, 25),
                status="open", closed=None)
    base.update(kw)
    return Deal(**base)


def test_window_counts_and_values():
    deals = [
        deal(id="a", status="won", stage="Won", value=5000, closed=date(2026, 11, 26)),
        deal(id="b", status="won", stage="Won", value=3000, closed=date(2026, 11, 10)),  # outside window
        deal(id="c", status="lost", stage="Lost", closed=date(2026, 11, 21)),  # on day 7 boundary: in
        deal(id="d", status="lost", stage="Lost", closed=date(2026, 11, 20)),  # one day too old
        deal(id="e", created=date(2026, 11, 24)),
    ]
    s = summarise(deals, TODAY)
    assert [d.id for d in s["won"]] == ["a"] and s["won_value"] == 5000
    assert [d.id for d in s["lost"]] == ["c"]
    assert [d.id for d in s["new"]] == ["e"]
    assert s["win_rate"] == 0.5


def test_win_rate_is_none_without_decisions():
    assert summarise([deal()], TODAY)["win_rate"] is None


def test_stalled_sorted_by_value_and_threshold():
    deals = [
        deal(id="x", value=100, last_activity=date(2026, 11, 1)),
        deal(id="y", value=900, last_activity=date(2026, 10, 1)),
        deal(id="z", value=5000, last_activity=date(2026, 11, 20)),  # active: not stalled
        deal(id="w", value=7000, status="won", stage="Won", closed=date(2026, 10, 1),
             last_activity=date(2026, 10, 1)),  # closed deals are never "stalled"
    ]
    assert [d.id for d in summarise(deals, TODAY)["stalled"]] == ["y", "x"]


def test_pipeline_by_stage():
    s = summarise([deal(stage="Lead", value=100), deal(stage="Lead", value=50),
                   deal(stage="Proposal", value=900)], TODAY)
    assert s["pipeline_value"] == 1050
    assert s["by_stage"]["Lead"] == {"count": 2, "value": 150.0}


def test_render_contains_key_lines():
    s = summarise(load_deals(SAMPLE), TODAY)
    out = render(s, TODAY)
    assert out.startswith("CRM weekly digest, 21 Nov - 27 Nov 2026")
    assert "Open pipeline: $" in out and "Needs attention" in out


def test_sample_data_loads_and_is_sane():
    deals = load_deals(SAMPLE)
    assert len(deals) >= 25
    assert all(d.created <= d.last_activity <= TODAY for d in deals)
    assert all((d.closed is None) == (d.status == "open") for d in deals)


def test_bad_row_reports_line_number(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("id,company,stage,value,owner,created,last_activity,status,closed\n"
                 "1,A,Lead,abc,O,2026-01-01,2026-01-02,open,\n")
    with pytest.raises(ValueError, match="line 2"):
        load_deals(p)


def test_ai_comment_is_appended_and_gets_digest_text():
    seen = {}
    out = add_ai_comment("DIGEST", ask=lambda s, u: seen.setdefault("u", u) and "Follow up on Ridge.")
    assert seen["u"] == "DIGEST" and out.endswith("Follow up on Ridge.")


def test_ai_failure_keeps_plain_digest():
    def broken(s, u):
        raise llm.LLMError("no key")

    assert add_ai_comment("DIGEST", ask=broken) == "DIGEST"


def test_cli_prints_and_send_requires_env(capsys, monkeypatch):
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("TEAM_CHAT_ID", raising=False)
    assert main([str(SAMPLE), "--today", "2026-11-27"]) == 0
    assert "CRM weekly digest" in capsys.readouterr().out
    assert main([str(SAMPLE), "--today", "2026-11-27", "--send"]) == 1
