# Multi-Strategy Safe-Longshot Paper Exploration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run several named betting strategies (incl. a strict cheap "safe-longshot") over sports markets as paper, one research call feeding all strategies, logged to an isolated ledger and analyzed per strategy — to find the most consistent before any real money.

**Architecture:** A new `explore` command reuses the existing fetch + `select_diverse` (closing-soon ordering) + `build_bet`, admits cheap bets, scores each built row against a `STRATEGIES` slate, and logs one paper row per matching strategy to its own ledger. `analyze` gains a per-strategy scorecard with a minimum-sample gate. New hourly launchd sweep for 24h closers.

**Tech Stack:** Python 3.11, Typer, httpx, pytest. Runtime is a non-editable install at `~/.polymath/venv` — reinstall after changes: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`

## Global Constraints

- **Paper-only, isolated:** the `explore` command writes ONLY its own `--ledger` (default `explore_bets.jsonl`). It must never write `pilot.jsonl`, `real_bets.jsonl`, or `shadow_bets.jsonl`, and never call the notify/alert path. A regression test asserts this.
- **Sports only** for explore (`categories=["sports"]`); props/weather excluded via `is_prop_or_weather`.
- **Strategy thresholds live in `signals/explore.py` `STRATEGIES`** (code), not config.
- **≥ 30 distinct settled markets** before a strategy is rankable.
- **Hourly sweep must fail loudly** (propagate non-zero exit; no exit-0 masking).
- Real-money floor stays 0.35; `bet`/`notify`/real/shadow behavior unchanged.
- Tests run with `.venv/bin/python -m pytest` (suite currently 112 passing).

---

### Task 1: `select_diverse` closing-soon ordering

**Files:**
- Modify: `src/polymath/signals/nearterm.py` (add `order_by` kwarg to `select_diverse`)
- Test: `tests/signals/test_nearterm.py`

**Interfaces:**
- Produces: `select_diverse(..., order_by: str = "liquidity")` — `"end_date"` orders soonest-closing first.

- [ ] **Step 1: Write the failing test**

Add to `tests/signals/test_nearterm.py`:

```python
def test_order_by_end_date_returns_soonest_first():
    markets = [_m("late", "Team A wins", 100, days=10),
               _m("soon", "Team B wins", 1, days=1),
               _m("mid", "Team C wins", 50, days=5)]
    got = select_diverse(markets, NOW, window_hours=720, min_liquidity=1,
                         max_candidates=10, categories=["sports"], classify=_classify,
                         order_by="end_date")
    assert [m.condition_id for m in got] == ["soon", "mid", "late"]


def test_order_by_liquidity_is_default():
    markets = [_m("a", "Team A wins", 10, days=5),
               _m("b", "Team B wins", 99, days=5)]
    got = select_diverse(markets, NOW, window_hours=720, min_liquidity=1,
                         max_candidates=10, categories=["sports"], classify=_classify)
    assert [m.condition_id for m in got] == ["b", "a"]  # most-liquid first
```

(`_classify` in that file maps everything not "election"/"Fed" to "sports", so all three are "sports".)

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_nearterm.py::test_order_by_end_date_returns_soonest_first -v`
Expected: FAIL (unexpected keyword argument `order_by`)

- [ ] **Step 3: Implement**

In `src/polymath/signals/nearterm.py`, change the `select_diverse` signature to add `order_by: str = "liquidity"` (as the last param after `max_per_event: int = 2`), and replace the sort line `eligible.sort(key=lambda m: m.liquidity, reverse=True)` with:

```python
    if order_by == "end_date":
        eligible.sort(key=lambda m: m.end_date)   # soonest-closing first
    else:
        eligible.sort(key=lambda m: m.liquidity, reverse=True)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_nearterm.py -v`
Expected: PASS (all)

- [ ] **Step 5: Commit**

```bash
git add src/polymath/signals/nearterm.py tests/signals/test_nearterm.py
git commit -m "feat: select_diverse order_by end_date for closing-soon-first"
```

---

### Task 2: Strategy slate + matcher

**Files:**
- Create: `src/polymath/signals/explore.py`
- Test: `tests/signals/test_explore.py`

**Interfaces:**
- Consumes: `is_prop_or_weather` from `polymath.signals.confident`.
- Produces: `STRATEGIES: list[dict]`; `strategies_matching(row: dict) -> list[str]`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/signals/test_explore.py
from polymath.signals.explore import strategies_matching


def _row(price=0.60, edge=0.10, conf=0.8, grounded=True, sources=4,
         q="Will Team A win on 2026-07-10?"):
    return {"question": q, "entry_price": price, "edge": edge, "confidence": conf,
            "signals": {"grounded": grounded, "source_count": sources}}


def test_inband_high_conf_matches_control_and_conviction():
    m = strategies_matching(_row(price=0.60, edge=0.10, conf=0.85, sources=3))
    assert "control" in m and "conviction" in m


def test_cheap_safe_longshot_matches_but_not_control():
    # price 0.20, edge 0.06 -> EV 0.30; conf 0.8, 3 sources, grounded
    m = strategies_matching(_row(price=0.20, edge=0.06, conf=0.80, sources=3))
    assert "safe-longshot" in m and "value" in m and "control" not in m


def test_value_needs_high_ev():
    # price 0.60, edge 0.06 -> EV 0.10 < 0.25
    assert "value" not in strategies_matching(_row(price=0.60, edge=0.06, conf=0.8))


def test_consensus_needs_five_sources():
    assert "consensus" not in strategies_matching(_row(sources=4))
    assert "consensus" in strategies_matching(_row(sources=5, conf=0.75))


def test_conviction_needs_grounded_and_high_conf():
    assert "conviction" not in strategies_matching(_row(conf=0.75))       # below 0.80
    assert "conviction" not in strategies_matching(_row(conf=0.85, grounded=False))


def test_weather_prop_matches_nothing():
    assert strategies_matching(_row(q="Team A vs Team B: Both Teams to Score")) == []
    assert strategies_matching(_row(q="Will the high temperature be 90F?")) == []
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_explore.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement**

```python
# src/polymath/signals/explore.py
"""Named betting strategies scored against one researched bet row.

Research is the expensive step, so each market is researched once and its single
estimate is scored against every strategy here; each matching strategy logs its
own paper bet. Thresholds live here (not config) so the whole slate reads at once.
Props/weather are excluded up front — the cheap-longshot test is on real match
outcomes, not exact-score props.
"""
from __future__ import annotations

from polymath.signals.confident import is_prop_or_weather

# Each strategy: name + gates. Missing gate = not enforced (0 / False).
STRATEGIES: list[dict] = [
    {"name": "control",       "min_price": 0.35, "max_price": 0.90, "min_conf": 0.60, "min_sources": 0, "grounded": False, "min_ev": 0.0},
    {"name": "conviction",    "min_price": 0.35, "max_price": 0.90, "min_conf": 0.80, "min_sources": 3, "grounded": True,  "min_ev": 0.0},
    {"name": "value",         "min_price": 0.10, "max_price": 0.90, "min_conf": 0.70, "min_sources": 0, "grounded": False, "min_ev": 0.25},
    {"name": "safe-longshot", "min_price": 0.10, "max_price": 0.35, "min_conf": 0.75, "min_sources": 3, "grounded": True,  "min_ev": 0.15},
    {"name": "consensus",     "min_price": 0.35, "max_price": 0.90, "min_conf": 0.70, "min_sources": 5, "grounded": True,  "min_ev": 0.0},
]


def strategies_matching(row: dict) -> list[str]:
    """Names of every strategy this built bet row satisfies (can be several)."""
    if is_prop_or_weather(row.get("question", "") or ""):
        return []
    p = row.get("entry_price") or 0.0
    conf = row.get("confidence") or 0.0
    edge = row.get("edge") or 0.0
    sig = row.get("signals") or {}
    grounded = bool(sig.get("grounded"))
    sources = sig.get("source_count") or 0
    ev = (edge / p) if p else 0.0
    out = []
    for s in STRATEGIES:
        if not (s["min_price"] <= p <= s["max_price"]):
            continue
        if conf < s["min_conf"] or sources < s["min_sources"] or ev < s["min_ev"]:
            continue
        if s["grounded"] and not grounded:
            continue
        out.append(s["name"])
    return out
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_explore.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add src/polymath/signals/explore.py tests/signals/test_explore.py
git commit -m "feat: strategy slate + matcher for paper exploration"
```

---

### Task 3: Config fields

**Files:**
- Modify: `src/polymath/config.py`
- Test: `tests/signals/test_signals_config.py`

**Interfaces:**
- Produces: `Config.explore_max_candidates == 400`, `Config.explore_min_settled_to_rank == 30`.

- [ ] **Step 1: Update the config defaults test**

In `tests/signals/test_signals_config.py`, add before the final assert:

```python
    assert c.explore_max_candidates == 400
    assert c.explore_min_settled_to_rank == 30
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_signals_config.py -v`
Expected: FAIL (AttributeError)

- [ ] **Step 3: Edit config**

In `src/polymath/config.py`, add after the `target_categories` field:

```python
    explore_max_candidates: int = 400
    explore_min_settled_to_rank: int = 30
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_signals_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/polymath/config.py tests/signals/test_signals_config.py
git commit -m "feat: config for explore budget + min-settled-to-rank"
```

---

### Task 4: `explore` command

**Files:**
- Modify: `src/polymath/signals/cli.py`
- Test: `tests/signals/test_explore_cli.py`

**Interfaces:**
- Consumes: `select_diverse(..., order_by=)` (Task 1), `strategies_matching` (Task 2), `classify_category`, `build_bet`, `cfg.explore_max_candidates`.
- Produces: `polymath explore` command writing rows tagged `strategy`, `hours_to_close`, `track="explore"` to its ledger only.

- [ ] **Step 1: Write the failing test**

```python
# tests/signals/test_explore_cli.py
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_explore_cli.py -v`
Expected: FAIL (No such command 'explore')

- [ ] **Step 3: Implement the command**

In `src/polymath/signals/cli.py`, add import near the others:

```python
from polymath.signals.explore import strategies_matching
```

Append this command (after `analyze`):

```python
@app.command()
def explore(window_hours: int = typer.Option(720), max_candidates: int = typer.Option(None),
            ledger: str = typer.Option("explore_bets.jsonl"),
            profile: str = typer.Option("default"), config: str = typer.Option(None)):
    """Paper-only multi-strategy scan over SPORTS markets. Research each market
    once, score it against every strategy, and log one paper row per match to
    ``ledger`` (and nowhere else)."""
    cfg = _cfg(config, profile)
    led = Ledger(ledger)
    researcher = _make_researcher(cfg)
    already = {r.get("condition_id") for r in led.read_all()
               if r.get("module") == "news_directional"}

    now = _now()
    horizon = now + timedelta(hours=window_hours)
    iso = "%Y-%m-%dT%H:%M:%SZ"
    maxc = max_candidates if max_candidates is not None else cfg.explore_max_candidates

    async def _markets():
        async with GammaClient(cfg.gamma_base) as g:
            return await g.fetch_active_markets(
                min_liquidity=cfg.bet_min_liquidity, min_volume=0,
                end_date_min=now.strftime(iso), end_date_max=horizon.strftime(iso))

    markets = asyncio.run(_markets())
    candidates = select_diverse(
        markets, now, window_hours=window_hours, min_liquidity=cfg.bet_min_liquidity,
        max_candidates=maxc, categories=["sports"], classify=classify_category,
        max_per_event=cfg.max_per_event, order_by="end_date")
    candidates = [m for m in candidates if m.condition_id not in already]

    logged = 0
    names: set[str] = set()
    for m in candidates:
        try:
            est = researcher.research(m)
        except Exception as exc:
            console.print(f"[yellow]skip {m.condition_id}: {exc}[/yellow]")
            continue
        # Admit the widest band [0.10, 0.90]; each strategy enforces its own band.
        row = build_bet(m, est, min_edge=cfg.min_edge, max_edge=cfg.max_edge,
                        min_price=0.10, max_price=0.90, stake=cfg.bet_stake,
                        profile=profile, timestamp=_now())
        if not row:
            continue
        matches = strategies_matching(row)
        if not matches:
            continue
        hours = (round((m.end_date - now).total_seconds() / 3600, 1)
                 if m.end_date else None)
        for name in matches:
            led.append({**row, "strategy": name, "hours_to_close": hours,
                        "track": "explore"})
            logged += 1
            names.add(name)
    console.print(f"[green]explore: logged {logged} rows across {len(names)} "
                  f"strategies (from {len(candidates)} candidates) to {led.path}[/green]")
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_explore_cli.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add src/polymath/signals/cli.py tests/signals/test_explore_cli.py
git commit -m "feat: explore command — paper multi-strategy sports scan, isolated"
```

---

### Task 5: Per-strategy analysis + sample gate

**Files:**
- Modify: `src/polymath/signals/analyze.py` (add `build_report_by_strategy`)
- Modify: `src/polymath/signals/cli.py` (`analyze` prints per-strategy when present)
- Test: `tests/signals/test_analyze_by_strategy.py`

**Interfaces:**
- Consumes: existing `build_report`.
- Produces: `build_report_by_strategy(rows: list[dict], *, min_settled: int = 30) -> dict[str, dict]` — each value is a `build_report` dict plus `distinct_settled`, `rankable`, `profit_per_bet`.

- [ ] **Step 1: Write the failing test**

```python
# tests/signals/test_analyze_by_strategy.py
from polymath.signals.analyze import build_report_by_strategy


def _r(strategy, cid, status, pnl, prob=0.5, stake=100.0):
    return {"module": "news_directional", "strategy": strategy, "condition_id": cid,
            "status": status, "realized_pnl": pnl, "our_prob": prob, "stake": stake}


def test_groups_by_strategy_independently():
    rows = [_r("control", "a", "won", 50), _r("control", "b", "lost", -100),
            _r("value", "a", "won", 200)]
    rep = build_report_by_strategy(rows, min_settled=1)
    assert rep["control"]["settled"] == 2 and rep["value"]["settled"] == 1
    assert rep["control"]["total_pnl"] == -50 and rep["value"]["total_pnl"] == 200
    assert rep["value"]["profit_per_bet"] == 200


def test_rankable_gate_on_distinct_settled():
    rows = [_r("control", f"c{i}", "won", 10) for i in range(5)]
    rep = build_report_by_strategy(rows, min_settled=30)
    assert rep["control"]["distinct_settled"] == 5
    assert rep["control"]["rankable"] is False
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_analyze_by_strategy.py -v`
Expected: FAIL (cannot import name)

- [ ] **Step 3: Implement**

In `src/polymath/signals/analyze.py`, add at the end:

```python
def build_report_by_strategy(rows: list[dict], *, min_settled: int = 30) -> dict:
    """Per-strategy scorecards (independent), each a build_report plus a distinct-
    settled count, a rankable flag (>= min_settled distinct settled markets), and
    profit-per-bet. Rows without a 'strategy' key are ignored."""
    groups: dict[str, list] = {}
    for r in rows:
        s = r.get("strategy")
        if s:
            groups.setdefault(s, []).append(r)
    out = {}
    for name, grp in groups.items():
        rep = build_report(grp)
        settled = [r for r in grp if r.get("status") in ("won", "lost")]
        distinct = len({r.get("condition_id") for r in settled})
        rep["distinct_settled"] = distinct
        rep["rankable"] = distinct >= min_settled
        rep["profit_per_bet"] = (rep["total_pnl"] / rep["settled"]) if rep["settled"] else 0.0
        out[name] = rep
    return out
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_analyze_by_strategy.py -v`
Expected: PASS

- [ ] **Step 5: Wire into the `analyze` command**

In `src/polymath/signals/cli.py`, add the import:

```python
from polymath.signals.analyze import build_report, build_report_by_strategy
```

(Replace the existing `from polymath.signals.analyze import build_report` line.)

At the end of the `analyze` function body (after the existing calibration table print), add:

```python
    by_strat = build_report_by_strategy(rows, min_settled=cfg.explore_min_settled_to_rank)
    if by_strat:
        st = Table(title="Per-strategy (explore)")
        for col in ("strategy", "settled", "distinct", "win %", "P&L", "ROI %",
                    "$/bet", "rankable"):
            st.add_column(col)
        for name, rep in sorted(by_strat.items()):
            st.add_row(name, str(rep["settled"]), str(rep["distinct_settled"]),
                       f"{rep['win_rate'] * 100:.0f}", f"{rep['total_pnl']:.0f}",
                       f"{rep['roi'] * 100:.1f}", f"{rep['profit_per_bet']:.1f}",
                       "yes" if rep["rankable"] else "no")
        console.print(st)
```

- [ ] **Step 6: Run full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all)

- [ ] **Step 7: Commit**

```bash
git add src/polymath/signals/analyze.py src/polymath/signals/cli.py tests/signals/test_analyze_by_strategy.py
git commit -m "feat: per-strategy analyze with >=30-distinct-settled rank gate"
```

---

### Task 6: Wire daily + hourly sweep, reinstall, smoke test

**Files:**
- Modify: `/Users/tomernahumi/.polymath/run_daily.sh` and repo `run_daily.sh`
- Create: `/Users/tomernahumi/.polymath/run_sweep.sh` and repo `run_sweep.sh`
- Create: `~/Library/LaunchAgents/com.polymath.sweep.plist` and repo `com.polymath.sweep.plist`

- [ ] **Step 1: Add explore to the daily driver**

Edit `/Users/tomernahumi/.polymath/run_daily.sh`: add `EXPLORE_LEDGER="/Users/tomernahumi/.polymath/explore_bets.jsonl"` with the other vars, and inside the `{ ... }` block after the `notify` line add:

```bash
  echo "--- explore (paper, sports) ---"
  "$BIN" explore --window-hours 720 --max-candidates 400 --ledger "$EXPLORE_LEDGER"
  echo "--- settle explore ---"
  "$BIN" settle --ledger "$EXPLORE_LEDGER"
```

- [ ] **Step 2: Create the hourly sweep script (fail-loud)**

Write `/Users/tomernahumi/.polymath/run_sweep.sh`:

```bash
#!/bin/bash
# Hourly 24h-closer paper sweep. Fails loudly (no exit-0 masking) so a silent
# breakage is visible in launchd's StandardErrorPath.
set -euo pipefail
export PATH="/Users/tomernahumi/.local/bin:$PATH"
BIN="/Users/tomernahumi/.polymath/venv/bin/polymath"
EXPLORE_LEDGER="/Users/tomernahumi/.polymath/explore_bets.jsonl"
echo "===== $(date -u +%Y-%m-%dT%H:%M:%SZ) sweep ====="
"$BIN" explore --window-hours 24 --max-candidates 150 --ledger "$EXPLORE_LEDGER"
"$BIN" settle --ledger "$EXPLORE_LEDGER"
```

Then `chmod +x /Users/tomernahumi/.polymath/run_sweep.sh`.

- [ ] **Step 3: Create the launchd agent**

Write `~/Library/LaunchAgents/com.polymath.sweep.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.polymath.sweep</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>/Users/tomernahumi/.polymath/run_sweep.sh</string>
  </array>
  <key>StartInterval</key>
  <integer>3600</integer>
  <key>StandardOutPath</key>
  <string>/Users/tomernahumi/.polymath/sweep.out.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/tomernahumi/.polymath/sweep.err.log</string>
</dict>
</plist>
```

- [ ] **Step 4: Reinstall runtime**

Run: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`
Expected: no error.

- [ ] **Step 5: Smoke test `explore` on real sports (small budget)**

Run: `~/.polymath/venv/bin/polymath explore --window-hours 24 --max-candidates 4 --ledger /tmp/explore_smoke.jsonl`
Expected: prints "explore: logged N rows across S strategies (from M candidates)"; `/tmp/explore_smoke.jsonl` contains rows each with a `strategy` and `track":"explore"`. Report the strategy names seen. (Then remove `/tmp/explore_smoke.jsonl`.)

- [ ] **Step 6: Load the hourly agent + verify**

Run: `launchctl load ~/Library/LaunchAgents/com.polymath.sweep.plist && launchctl list | grep polymath.sweep`
Expected: `com.polymath.sweep` listed.

- [ ] **Step 7: Sync repo copies + commit**

```bash
cp /Users/tomernahumi/.polymath/run_daily.sh ./run_daily.sh
cp /Users/tomernahumi/.polymath/run_sweep.sh ./run_sweep.sh
cp ~/Library/LaunchAgents/com.polymath.sweep.plist ./com.polymath.sweep.plist
git add run_daily.sh run_sweep.sh com.polymath.sweep.plist
git commit -m "chore: wire daily explore + hourly 24h sweep (fail-loud)"
```

---

## Self-Review

- **Spec coverage:** strategy slate (Task 2) ✓; closing-soon ordering (Task 1) ✓; explore command sports-only, admit-cheap, log-per-match, isolated (Task 4) ✓; config (Task 3) ✓; per-strategy analyze + ≥30-distinct gate (Task 5) ✓; daily + hourly fail-loud wiring (Task 6) ✓; props/weather excluded (Task 2 via `is_prop_or_weather`) ✓; isolation regression test (Task 4) ✓; confidence-calibration — the existing calibration table in `analyze` already runs on the explore ledger, covering this; out-of-sample rule is a review-process note, not code.
- **Placeholders:** none — every code step is complete.
- **Type consistency:** `strategies_matching(row) -> list[str]` used in Tasks 2/4; `build_report_by_strategy(rows, *, min_settled)` defined Task 5, called in Task 5 cli with `min_settled=cfg.explore_min_settled_to_rank`; `select_diverse(..., order_by=)` defined Task 1, called Task 4. `Market` in the Task 4 test includes `event_slug` (added earlier this session).
- **Note:** the Task 4 test's `_Est` mirrors the real `Estimate` fields (`prob`, `confidence`, `category`, `rationale`, `signals`) that `build_bet` reads.
