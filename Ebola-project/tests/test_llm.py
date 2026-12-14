"""LLM tests that need no API key: a fake client stands in for Claude.

Run with:  python -m pytest   (or plain: python tests/test_llm.py)
Build the database first: python etl/load_data.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import llm

DB = ROOT / "ebolaguard.db"


class FakeClient:
    """Mimics anthropic.Anthropic().messages.create, returning canned replies in order."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        text = self.replies.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)])


def test_ask_runs_generated_sql():
    fake = FakeClient([
        "<sql>SELECT cum_confirmed FROM national_daily ORDER BY report_date DESC LIMIT 1</sql>",
        "There are 11,680 confirmed cases.",
    ])
    out = llm.ask("How many confirmed cases are there?", DB, client=fake)
    assert out["rows"] == [{"cum_confirmed": 11680}]
    assert out["answer"].startswith("There are")
    assert "11680" in fake.calls[1]["messages"][0]["content"]   # results were passed to the model


def test_ask_retries_after_bad_sql():
    fake = FakeClient([
        "<sql>SELECT nope FROM national_daily</sql>",
        "<sql>SELECT COUNT(*) AS n FROM health_zones</sql>",
        "76 zones.",
    ])
    out = llm.ask("How many zones?", DB, client=fake)
    assert out["rows"] == [{"n": 76}]


def test_unanswerable_question():
    out = llm.ask("What's the weather?", DB, client=FakeClient(["<sql>NONE</sql>"]))
    assert out["sql"] is None


def test_writes_are_blocked():
    for bad in ["DELETE FROM alerts",
                "SELECT 1; DROP TABLE alerts",
                "WITH x AS (SELECT 1) DELETE FROM alerts",
                "SELECT * FROM pragma_table_info('alerts') WHERE 0; UPDATE alerts SET level='x'"]:
        try:
            llm.run_safe_sql(DB, bad)
        except llm.UnsafeSQL:
            continue
        raise AssertionError(f"not blocked: {bad}")


def test_cte_select_allowed():
    rows = llm.run_safe_sql(DB, "WITH t AS (SELECT province FROM health_zones) SELECT COUNT(*) AS n FROM t")
    assert rows[0]["n"] == 76


def test_alert_falls_back_without_key(monkeypatch=None):
    import os
    os.environ.pop("ANTHROPIC_API_KEY", None)
    alert = {"level": "sustained_fever", "device_id": "microbit-01", "created_at": "now"}
    msg, source = llm.explain_alert(alert, [{"adjusted_temp_c": 38.4}, {"adjusted_temp_c": 38.7}])
    assert source == "template" and "not a diagnosis" in msg


def test_alert_uses_llm_when_available():
    fake = FakeClient(["Your wearable saw a fever of 38.7 °C ..."])
    alert = {"level": "fever", "device_id": "microbit-01", "created_at": "now"}
    msg, source = llm.explain_alert(alert, [{"adjusted_temp_c": 38.7}], client=fake)
    assert source == "llm" and "38.7" in fake.calls[0]["messages"][0]["content"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
