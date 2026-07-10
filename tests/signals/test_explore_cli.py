import json
from datetime import datetime, timezone, timedelta
from typer.testing import CliRunner
import polymath.signals.cli as climod
from polymath.signals.cli import app
from polymath.model import Token, Market

runner = CliRunner()


def _mk(cid, q, price, end_days=1):
    return Market(cid, q, cid, [Token("y", "Yes"), Token("n", "No")],
                  neg_risk=False, neg_risk_market_id=None, accepting_orders=True,
                  end_date=datetime.now(timezone.utc) + timedelta(days=end_days),
                  liquidity=9000.0, volume=9000.0, event_id=None, event_slug=cid,
                  gamma_id=cid, yes_price=price)


class _Est:
    def __init__(self, prob, conf, sources):
        self.prob, self.confidence = prob, conf
        self.category = "sports"
        self.rationale = "r"
        self.signals = {"grounded": True, "source_count": sources}


class _FakeGamma:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def fetch_active_markets(self, **k):
        return [_mk("m1", "Will Team A win on 2026-07-10?", 0.60)]


class _FakeResearcher:
    def research(self, m):
        return _Est(prob=0.75, conf=0.85, sources=4)  # matches control + conviction


def test_explore_logs_per_strategy_and_isolates(tmp_path, monkeypatch):
    monkeypatch.setattr(climod, "GammaClient", _FakeGamma)
    monkeypatch.setattr(climod, "_make_researcher", lambda cfg: _FakeResearcher())
    led = tmp_path / "explore_bets.jsonl"
    real = tmp_path / "real_bets.jsonl"
    res = runner.invoke(app, ["explore", "--window-hours", "720",
                              "--max-candidates", "5", "--ledger", str(led)])
    assert res.exit_code == 0, res.output
    rows = [json.loads(l) for l in led.read_text().splitlines() if l.strip()]
    strategies = {r["strategy"] for r in rows}
    assert "control" in strategies and "conviction" in strategies
    assert all(r["track"] == "explore" and "hours_to_close" in r for r in rows)
    assert all(r["module"] == "news_directional" for r in rows)
    assert not real.exists()   # isolation: never wrote another ledger


class _FakeGammaProp:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def fetch_active_markets(self, **k):
        return [_mk("p1", "Team A vs Team B: Both Teams to Score", 0.93)]


class _FakeResearcherModerate:
    def research(self, m):
        return _Est(prob=0.70, conf=0.55, sources=4)   # prop, moderate conf


def test_explore_logs_loose_prop_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(climod, "GammaClient", _FakeGammaProp)
    monkeypatch.setattr(climod, "_make_researcher", lambda cfg: _FakeResearcherModerate())
    led = tmp_path / "explore_bets.jsonl"
    real = tmp_path / "real_bets.jsonl"
    res = runner.invoke(app, ["explore", "--window-hours", "720",
                              "--max-candidates", "5", "--ledger", str(led)])
    assert res.exit_code == 0, res.output
    rows = [json.loads(l) for l in led.read_text().splitlines() if l.strip()]
    strategies = {r["strategy"] for r in rows}
    assert "loose-all" in strategies                       # only loose-all allows price 0.93
    assert strategies.isdisjoint({"control", "conviction", "value",
                                  "safe-longshot", "consensus"})  # prop -> no strict
    assert not real.exists()   # isolation: never wrote another ledger
