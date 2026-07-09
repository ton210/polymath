import json
from typer.testing import CliRunner
import polymath.signals.cli as climod
from polymath.signals.cli import app

runner = CliRunner()


class _FakeGamma:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def fetch_market_raw(self, gid): return {"dummy": True}


def test_settle_stamps_settled_at(tmp_path, monkeypatch):
    monkeypatch.setattr(climod, "GammaClient", _FakeGamma)
    monkeypatch.setattr(climod, "winner_from_raw", lambda raw: "Yes")
    led = tmp_path / "l.jsonl"
    row = {"module": "news_directional", "gamma_id": "1", "condition_id": "c1",
           "status": "open", "side": "Yes", "entry_price": 0.5, "our_prob": 0.6,
           "stake": 100.0, "realized_pnl": None}
    led.write_text(json.dumps(row) + "\n")
    res = runner.invoke(app, ["settle", "--ledger", str(led)])
    assert res.exit_code == 0, res.output
    out = [json.loads(l) for l in led.read_text().splitlines() if l.strip()]
    assert out[0]["status"] in ("won", "lost")
    assert "settled_at" in out[0] and out[0]["settled_at"]


def test_settle_does_not_restamp(tmp_path, monkeypatch):
    monkeypatch.setattr(climod, "GammaClient", _FakeGamma)
    monkeypatch.setattr(climod, "winner_from_raw", lambda raw: "Yes")
    led = tmp_path / "l.jsonl"
    row = {"module": "news_directional", "gamma_id": "1", "condition_id": "c1",
           "status": "won", "side": "Yes", "entry_price": 0.5, "our_prob": 0.6,
           "stake": 100.0, "realized_pnl": 100.0, "settled_at": "2026-01-01T00:00:00+00:00"}
    led.write_text(json.dumps(row) + "\n")
    runner.invoke(app, ["settle", "--ledger", str(led)])
    out = [json.loads(l) for l in led.read_text().splitlines() if l.strip()]
    assert out[0]["settled_at"] == "2026-01-01T00:00:00+00:00"  # unchanged
