# Daily Report + Opportunity Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a once-daily ntfy report digest (built from the real + explore ledgers) plus a separate 8-hourly opportunity-alert cadence, and stamp `settled_at` so the report can show yesterday's results.

**Architecture:** A pure `daily_report()` formatter turns the real-bets + explore ledgers into a title/body/priority; a read-only `report` command pushes it via ntfy. `settle` gains a `settled_at` stamp. Wiring moves opportunity detection to an 8-hour engine and adds the report to the daily job; the "sitting out" heartbeat is retired via `notify --no-always`.

**Tech Stack:** Python 3.11, Typer, httpx, pytest. Runtime is a non-editable install at `~/.polymath/venv` — reinstall after changes: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`

## Global Constraints

- **`report` is READ-ONLY** — reads `real_bets.jsonl` + `explore_bets.jsonl`, writes no ledger, triggers no bet.
- ntfy **Title header must be ASCII**; body is UTF-8. Report **priority = "high" iff take-today is non-empty**, else "low".
- `settled_at` is stamped **only** when a row newly transitions open→won/lost; never re-stamped on an already-settled row.
- All scheduled `notify` invocations pass **`--no-always`** (no heartbeat).
- Opportunity engine cadence = **8 hours** (`StartInterval` 28800); daily report at 1pm.
- Real-money isolation unchanged; nothing here routes paper into real money.
- Tests run with `.venv/bin/python -m pytest` (suite currently 123 passing).

---

### Task 1: `settle` stamps `settled_at`

**Files:**
- Modify: `src/polymath/signals/cli.py` (the `settle` command loop)
- Test: `tests/signals/test_settle_settled_at.py`

**Interfaces:**
- Produces: rows that newly resolve gain `"settled_at"` (ISO string).

- [ ] **Step 1: Write the failing test**

```python
# tests/signals/test_settle_settled_at.py
import json
from typer.testing import CliRunner
import polymath.signals.cli as climod
from polymath.signals.cli import app

runner = CliRunner()


class _FakeGamma:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def fetch_market_raw(self, gid): return {}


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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_settle_settled_at.py -v`
Expected: FAIL (`settled_at` not present)

- [ ] **Step 3: Implement**

In `src/polymath/signals/cli.py`, in the `settle` command, replace:

```python
            new = score_bet(r, winner)
            if new.get("status") != "open":
                settled += 1
            updated.append(new)
```

with:

```python
            new = score_bet(r, winner)
            if new.get("status") != "open":
                settled += 1
                if not new.get("settled_at"):
                    new["settled_at"] = _now().isoformat()
            updated.append(new)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_settle_settled_at.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add src/polymath/signals/cli.py tests/signals/test_settle_settled_at.py
git commit -m "feat: settle stamps settled_at on newly-resolved bets"
```

---

### Task 2: `daily_report` formatter

**Files:**
- Create: `src/polymath/signals/report.py`
- Test: `tests/signals/test_daily_report.py`

**Interfaces:**
- Consumes: `build_report_by_strategy` from `polymath.signals.analyze`.
- Produces: `daily_report(real_rows, explore_rows, now, *, min_settled=30) -> tuple[str, str, str]` returning `(title, body, priority)` where `priority` is `"high"` or `"low"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/signals/test_daily_report.py
from datetime import datetime, timezone, timedelta
from polymath.signals.report import daily_report

NOW = datetime(2026, 7, 9, 18, 0, tzinfo=timezone.utc)


def _bet(status="open", pnl=None, ts=NOW, settled_at=None, q="Team A wins",
         price=0.40, edge=0.08, stake=30.0, slug="ev1"):
    return {"module": "news_directional", "question": q, "side": "Yes",
            "entry_price": price, "edge": edge, "stake": stake, "status": status,
            "realized_pnl": pnl, "timestamp": ts.isoformat(), "event_slug": slug,
            "settled_at": settled_at}


def test_take_today_high_priority_with_url():
    title, body, prio = daily_report([_bet(status="open", ts=NOW)], [], NOW)
    assert prio == "high"
    assert "1 bet to take" in title
    assert "TAKE TODAY (1)" in body
    assert "https://polymarket.com/event/ev1" in body
    assert "bet $30" in body


def test_no_take_low_priority():
    old = _bet(status="open", ts=NOW - timedelta(days=3))
    title, body, prio = daily_report([old], [], NOW)
    assert prio == "low" and "0 bets to take" in title
    assert "no new bets today" in body.lower()


def test_pnl_and_record():
    rows = [_bet(status="won", pnl=120.0), _bet(status="lost", pnl=-100.0)]
    _, body, _ = daily_report(rows, [], NOW)
    assert "REAL P&L: +20 on $60" in body and "1-1" in body


def test_yesterday_lists_recent_settled_only():
    fresh = _bet(status="won", pnl=50.0, q="Fresh", settled_at=(NOW - timedelta(hours=3)).isoformat())
    old = _bet(status="lost", pnl=-100.0, q="Old", settled_at=(NOW - timedelta(days=5)).isoformat())
    _, body, _ = daily_report([fresh, old], [], NOW)
    assert "Fresh" in body.split("YESTERDAY")[1].split("OPEN")[0]
    assert "Old" not in body.split("YESTERDAY")[1].split("OPEN")[0]


def test_explore_gathering_then_leading():
    _, body, _ = daily_report([], [], NOW, min_settled=30)
    assert "gathering data" in body
    settled = [{"module": "news_directional", "strategy": "value",
                "condition_id": f"c{i}", "status": "won", "realized_pnl": 10.0,
                "stake": 100.0, "our_prob": 0.5} for i in range(30)]
    _, body2, _ = daily_report([], settled, NOW, min_settled=30)
    assert "leading 'value'" in body2
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_daily_report.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement**

```python
# src/polymath/signals/report.py
"""Pure formatter for the daily ntfy digest, built from the real-bets and
explore ledgers. Read-only: it computes strings, never touches a ledger."""
from __future__ import annotations

from datetime import datetime, timedelta

from polymath.signals.analyze import build_report_by_strategy


def _pm_url(row: dict) -> str | None:
    slug = row.get("event_slug")
    return f"https://polymarket.com/event/{slug}" if slug else None


def _parse(ts: str | None):
    try:
        return datetime.fromisoformat(ts) if ts else None
    except (TypeError, ValueError):
        return None


def daily_report(real_rows: list[dict], explore_rows: list[dict], now: datetime,
                 *, min_settled: int = 30) -> tuple[str, str, str]:
    real = [r for r in real_rows if r.get("module") == "news_directional"]
    settled = [r for r in real if r.get("status") in ("won", "lost")]
    open_rows = [r for r in real if r.get("status") == "open"]
    take = [r for r in open_rows
            if (_parse(r.get("timestamp")) or now).date() == now.date()
            and _parse(r.get("timestamp")) is not None]

    lines: list[str] = []
    if take:
        lines.append(f"TAKE TODAY ({len(take)})")
        for r in take:
            p = r.get("entry_price") or 0.0
            ev = (r.get("edge", 0.0) / p) if p else 0.0
            line = (f"  {r.get('question', '?')} | {r.get('side')} @ {p:.2f} | "
                    f"edge {r.get('edge', 0.0):+.3f} | EV {ev:+.0%} | "
                    f"bet ${r.get('stake', 0) or 0:.0f}")
            url = _pm_url(r)
            if url:
                line += f"\n  {url}"
            lines.append(line)
    else:
        lines.append("TAKE TODAY: no new bets today")

    net = sum(float(r.get("realized_pnl") or 0) for r in settled)
    staked = sum(float(r.get("stake") or 0) for r in settled)
    wins = sum(1 for r in settled if (r.get("realized_pnl") or 0) > 0)
    losses = len(settled) - wins
    roi = (net / staked * 100) if staked else 0.0
    lines.append(f"REAL P&L: {net:+.0f} on ${staked:.0f} ({roi:+.1f}%) | {wins}-{losses}")

    cutoff = now - timedelta(hours=24)
    yday = [r for r in settled
            if (_parse(r.get("settled_at")) or datetime.min.replace(tzinfo=now.tzinfo)) >= cutoff]
    if yday:
        ynet = sum(float(r.get("realized_pnl") or 0) for r in yday)
        parts = [f"{(r.get('question', '?'))[:20]} "
                 f"{'WON' if (r.get('realized_pnl') or 0) > 0 else 'LOST'} "
                 f"{float(r.get('realized_pnl') or 0):+.0f}" for r in yday]
        lines.append(f"YESTERDAY: {'; '.join(parts)} (net {ynet:+.0f})")
    else:
        lines.append("YESTERDAY: nothing settled")

    if open_rows:
        names = ", ".join((r.get("question", "?"))[:18] for r in open_rows[:6])
        lines.append(f"OPEN: {len(open_rows)} live - {names}")
    else:
        lines.append("OPEN: none")

    by = build_report_by_strategy(explore_rows, min_settled=min_settled)
    rankable = {k: v for k, v in by.items() if v.get("rankable")}
    if rankable:
        name, rep = max(rankable.items(), key=lambda kv: kv[1]["roi"])
        lines.append(f"EXPLORE: leading '{name}' ROI {rep['roi'] * 100:+.1f}% "
                     f"({rep['distinct_settled']} settled)")
    else:
        lines.append(f"EXPLORE: gathering data (no strategy >={min_settled} settled yet)")

    n = len(take)
    title = f"Polymath daily - {n} bet{'s' if n != 1 else ''} to take"
    priority = "high" if take else "low"
    return title, "\n".join(lines), priority
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_daily_report.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add src/polymath/signals/report.py tests/signals/test_daily_report.py
git commit -m "feat: daily_report digest formatter"
```

---

### Task 3: `report` command

**Files:**
- Modify: `src/polymath/signals/cli.py` (add `report` command + import)
- Test: `tests/signals/test_report_cli.py`

**Interfaces:**
- Consumes: `daily_report` (Task 2), `Ledger`, `cfg.explore_min_settled_to_rank`.
- Produces: `polymath report` command pushing the digest via ntfy (read-only).

- [ ] **Step 1: Write the failing test**

```python
# tests/signals/test_report_cli.py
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_report_cli.py -v`
Expected: FAIL (No such command 'report')

- [ ] **Step 3: Implement**

In `src/polymath/signals/cli.py`, add the import near the others:

```python
from polymath.signals.report import daily_report
```

Append the command (after `explore`):

```python
@app.command()
def report(topic: str = typer.Option("betit"),
           real_ledger: str = typer.Option("real_bets.jsonl"),
           explore_ledger: str = typer.Option("explore_bets.jsonl"),
           min_settled: int = typer.Option(None),
           profile: str = typer.Option("default"), config: str = typer.Option(None),
           dry_run: bool = typer.Option(False)):
    """Push the once-daily digest (read-only) built from the real + explore ledgers."""
    cfg = _cfg(config, profile)
    real = [r for r in Ledger(real_ledger).read_all() if r.get("module") == "news_directional"]
    expl = [r for r in Ledger(explore_ledger).read_all() if r.get("module") == "news_directional"]
    ms = min_settled if min_settled is not None else cfg.explore_min_settled_to_rank
    title, body, priority = daily_report(real, expl, _now(), min_settled=ms)
    if not dry_run:
        httpx.post(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                   headers={"Title": title, "Tags": "bar_chart", "Priority": priority},
                   timeout=15.0)
    console.print(f"[green]report: {title} ({priority})[/green]")
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_report_cli.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add src/polymath/signals/cli.py tests/signals/test_report_cli.py
git commit -m "feat: report command pushes the daily ntfy digest"
```

---

### Task 4: Wire the 8h engine + daily report

**Files:**
- Modify: `/Users/tomernahumi/.polymath/run_sweep.sh` and repo `run_sweep.sh`
- Modify: `/Users/tomernahumi/.polymath/run_daily.sh` and repo `run_daily.sh`
- Modify: `~/Library/LaunchAgents/com.polymath.sweep.plist` and repo `com.polymath.sweep.plist`

- [ ] **Step 1: Make the sweep the 8h opportunity engine**

Edit `/Users/tomernahumi/.polymath/run_sweep.sh` so its body (before the explore lines) settles and detects. It should read (vars `BIN`, `EXPLORE_LEDGER` already defined; add `LEDGER`, `REAL_LEDGER`, `SHADOW_LEDGER`, `STATE`, `BANKROLL`):

```bash
LEDGER="/Users/tomernahumi/.polymath/pilot.jsonl"
REAL_LEDGER="/Users/tomernahumi/.polymath/real_bets.jsonl"
SHADOW_LEDGER="/Users/tomernahumi/.polymath/shadow_bets.jsonl"
STATE="/Users/tomernahumi/.polymath/notified.json"
BANKROLL=726
```

and, before the existing `explore`/`settle explore` lines, add:

```bash
"$BIN" settle --ledger "$LEDGER"
"$BIN" settle --ledger "$REAL_LEDGER"
"$BIN" settle --ledger "$SHADOW_LEDGER"
"$BIN" bet --ledger "$LEDGER"
"$BIN" notify --topic betit --ledger "$LEDGER" --state "$STATE" --no-always \
   --bankroll "$BANKROLL" --real-ledger "$REAL_LEDGER" --shadow-ledger "$SHADOW_LEDGER"
```

(Keep `set -euo pipefail` at the top — fail-loud.)

- [ ] **Step 2: Move the sweep to every 8 hours**

Edit `~/Library/LaunchAgents/com.polymath.sweep.plist`: change `<key>StartInterval</key><integer>3600</integer>` to `<integer>28800</integer>`. Then reload:

```bash
launchctl unload ~/Library/LaunchAgents/com.polymath.sweep.plist
launchctl load ~/Library/LaunchAgents/com.polymath.sweep.plist
```

- [ ] **Step 3: Add the report to the daily job + drop the heartbeat**

Edit `/Users/tomernahumi/.polymath/run_daily.sh`: in the existing `notify` line add `--no-always`, and after the explore/settle-explore lines add a final report step:

```bash
  echo "--- report ---"
  "$BIN" report --topic betit --real-ledger "$REAL_LEDGER" --explore-ledger "$EXPLORE_LEDGER"
```

- [ ] **Step 4: Reinstall runtime**

Run: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`
Expected: no error.

- [ ] **Step 5: Smoke test the report (dry-run then real push)**

Run: `~/.polymath/venv/bin/polymath report --real-ledger ~/.polymath/real_bets.jsonl --explore-ledger ~/.polymath/explore_bets.jsonl --dry-run`
Expected: prints `report: Polymath daily - N bet(s) to take (high|low)` and no error. Then run once without `--dry-run` and confirm a `betit` push arrives (report the title). Verify `com.polymath.sweep` interval: `launchctl list | grep polymath.sweep`.

- [ ] **Step 6: Sync repo copies + commit**

```bash
cp /Users/tomernahumi/.polymath/run_sweep.sh ./run_sweep.sh
cp /Users/tomernahumi/.polymath/run_daily.sh ./run_daily.sh
cp ~/Library/LaunchAgents/com.polymath.sweep.plist ./com.polymath.sweep.plist
git add run_sweep.sh run_daily.sh com.polymath.sweep.plist
git commit -m "chore: 8h opportunity engine + daily report, drop heartbeat"
```

---

## Self-Review

- **Spec coverage:** settled_at stamp (Task 1) ✓; daily_report sections take-today/P&L/yesterday/open/explore (Task 2) ✓; report command read-only push (Task 3) ✓; ASCII title + priority-by-take-today (Task 2/3) ✓; heartbeat retired via `--no-always` (Task 4) ✓; 8h engine + daily report wiring (Task 4) ✓; isolation unchanged (report read-only, Task 3) ✓.
- **Placeholders:** none — every code step is complete.
- **Type consistency:** `daily_report(real_rows, explore_rows, now, *, min_settled) -> (title, body, priority)` defined Task 2, called Task 3; `build_report_by_strategy(rows, *, min_settled)` (existing) returns dicts with `roi`/`rankable`/`distinct_settled` used in Task 2; `_pm_url` uses `event_slug` (added earlier this session); `settled_at` written Task 1, read Task 2.
- **Note:** `_pm_url` is duplicated in report.py (a one-liner) rather than imported from cli.py, to avoid a cli→report / report→cli circular import. Intentional.
