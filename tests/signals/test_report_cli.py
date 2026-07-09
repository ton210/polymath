import json
from datetime import datetime, timezone
from typer.testing import CliRunner
import polymath.signals.cli as climod
from polymath.signals.cli import app

runner = CliRunner()


class _Resp:
    status_code = 200


def test_report_pushes_and_is_readonly(tmp_path, monkeypatch):
    calls = {}
    def _fake_post(url, data=None, headers=None, timeout=None):
        calls["url"] = url; calls["headers"] = headers; calls["data"] = data
        return _Resp()
    monkeypatch.setattr(climod.httpx, "post", _fake_post)

    real = tmp_path / "real_bets.jsonl"
    now = datetime.now(timezone.utc).isoformat()
    real.write_text(json.dumps({"module": "news_directional", "question": "Team A wins",
        "side": "Yes", "entry_price": 0.4, "edge": 0.08, "stake": 30.0,
        "status": "open", "realized_pnl": None, "timestamp": now, "event_slug": "ev1"}) + "\n")
    expl = tmp_path / "explore_bets.jsonl"; expl.write_text("")

    res = runner.invoke(app, ["report", "--real-ledger", str(real),
                              "--explore-ledger", str(expl)])
    assert res.exit_code == 0, res.output
    assert calls["url"] == "https://ntfy.sh/betit"
    assert calls["headers"]["Priority"] == "high"       # a take-today bet exists
    assert calls["headers"]["Title"].isascii()
    assert b"TAKE TODAY" in calls["data"]


def test_report_dry_run_pushes_nothing(tmp_path, monkeypatch):
    posted = {"n": 0}
    monkeypatch.setattr(climod.httpx, "post", lambda *a, **k: posted.__setitem__("n", posted["n"] + 1))
    real = tmp_path / "real_bets.jsonl"; real.write_text("")
    expl = tmp_path / "explore_bets.jsonl"; expl.write_text("")
    res = runner.invoke(app, ["report", "--real-ledger", str(real),
                              "--explore-ledger", str(expl), "--dry-run"])
    assert res.exit_code == 0 and posted["n"] == 0
