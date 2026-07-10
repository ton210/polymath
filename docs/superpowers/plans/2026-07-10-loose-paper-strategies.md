# Loose Paper Strategies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add 3 graduated "loose" strategies (loose-conf/loose-props/loose-all) to the explore paper track so props, low-confidence, low-edge and wide-price bets get logged and measured as dry-run — without touching real money or the 5 strict strategies.

**Architecture:** Give each `STRATEGIES` entry per-strategy `allow_props` + `min_edge` fields, restructure `strategies_matching` to gate props/min_edge per strategy, add the 3 loose strategies, and widen the `explore` command's `build_bet` band so wide-price/low-edge candidates are built.

**Tech Stack:** Python 3.11, Typer, pytest. Runtime non-editable install at `~/.polymath/venv` — reinstall after changes: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`

## Global Constraints

- **Dry-run only.** Loose bets log to `explore_bets.jsonl` (paper); nothing here touches real money, `notify`, `real_bets.jsonl`, `pilot.jsonl`, or the confident bar.
- **Strict strategies unchanged in effect** — the existing 5 keep `allow_props=False, min_edge=0.05` (a prop must still match none of them).
- **`max_edge` 0.25 misread guard stays** — retained via `cfg.max_edge` in the explore build call; not relaxed.
- Strategy thresholds live in `signals/explore.py` `STRATEGIES` (code, not config).
- Tests run with `.venv/bin/python -m pytest` (suite currently 134 passing).

---

### Task 1: Loose strategies + per-strategy prop/edge gating

**Files:**
- Modify: `src/polymath/signals/explore.py`
- Test: `tests/signals/test_explore.py`

**Interfaces:**
- Produces: `STRATEGIES` with 8 entries (5 strict + `loose-conf`/`loose-props`/`loose-all`), each with `allow_props: bool` and `min_edge: float`; `strategies_matching(row) -> list[str]` gates props and min_edge per strategy.

- [ ] **Step 1: Update tests**

In `tests/signals/test_explore.py`, replace `test_weather_prop_matches_nothing` and add loose-strategy tests:

```python
STRICT = {"control", "conviction", "value", "safe-longshot", "consensus"}


def test_prop_excluded_from_strict_but_matches_loose():
    # a BTTS prop with good numbers: no strict strategy, but loose-props/loose-all
    m = strategies_matching(_row(q="Team A vs Team B: Both Teams to Score",
                                 price=0.60, edge=0.10, conf=0.80, sources=4))
    assert STRICT.isdisjoint(m)
    assert "loose-props" in m and "loose-all" in m
    assert "loose-conf" not in m   # loose-conf does NOT allow props


def test_low_conf_match_matches_loose_conf_not_strict():
    m = strategies_matching(_row(price=0.60, edge=0.10, conf=0.45, sources=2))
    assert "loose-conf" in m and "loose-all" in m
    assert "control" not in m and "conviction" not in m


def test_tiny_edge_matches_only_loose_all():
    m = strategies_matching(_row(price=0.60, edge=0.03, conf=0.80, sources=4))
    assert m == ["loose-all"]


def test_wide_price_matches_only_loose_all():
    m = strategies_matching(_row(price=0.93, edge=0.10, conf=0.80, sources=4))
    assert m == ["loose-all"]
```

(The existing tests `test_inband_high_conf_matches_control_and_conviction`,
`test_cheap_safe_longshot_matches_but_not_control`, `test_value_needs_high_ev`,
`test_consensus_needs_five_sources`, `test_conviction_needs_grounded_and_high_conf`
must still pass unchanged — they use non-prop questions with edge ≥ 0.05.)

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_explore.py -v`
Expected: FAIL (the new prop test: current code returns `[]` for props)

- [ ] **Step 3: Rewrite `explore.py`**

Replace `STRATEGIES` and `strategies_matching` in `src/polymath/signals/explore.py`
(update the module docstring line "Props/weather are excluded up front" to note it's
per-strategy now):

```python
# Each strategy: name + gates. `allow_props` lets a strategy take exact-score/BTTS/
# halftime (and weather) markets that strict strategies exclude. `min_edge` is the
# per-strategy edge floor. Missing numeric gate = 0 (not enforced).
STRATEGIES: list[dict] = [
    {"name": "control",       "allow_props": False, "min_price": 0.35, "max_price": 0.90, "min_edge": 0.05, "min_conf": 0.60, "min_sources": 0, "grounded": False, "min_ev": 0.0},
    {"name": "conviction",    "allow_props": False, "min_price": 0.35, "max_price": 0.90, "min_edge": 0.05, "min_conf": 0.80, "min_sources": 3, "grounded": True,  "min_ev": 0.0},
    {"name": "value",         "allow_props": False, "min_price": 0.10, "max_price": 0.90, "min_edge": 0.05, "min_conf": 0.70, "min_sources": 0, "grounded": False, "min_ev": 0.25},
    {"name": "safe-longshot", "allow_props": False, "min_price": 0.10, "max_price": 0.35, "min_edge": 0.05, "min_conf": 0.75, "min_sources": 3, "grounded": True,  "min_ev": 0.15},
    {"name": "consensus",     "allow_props": False, "min_price": 0.35, "max_price": 0.90, "min_edge": 0.05, "min_conf": 0.70, "min_sources": 5, "grounded": True,  "min_ev": 0.0},
    {"name": "loose-conf",    "allow_props": False, "min_price": 0.10, "max_price": 0.90, "min_edge": 0.05, "min_conf": 0.40, "min_sources": 0, "grounded": False, "min_ev": 0.05},
    {"name": "loose-props",   "allow_props": True,  "min_price": 0.10, "max_price": 0.90, "min_edge": 0.05, "min_conf": 0.50, "min_sources": 0, "grounded": False, "min_ev": 0.10},
    {"name": "loose-all",     "allow_props": True,  "min_price": 0.05, "max_price": 0.95, "min_edge": 0.03, "min_conf": 0.00, "min_sources": 0, "grounded": False, "min_ev": 0.0},
]


def strategies_matching(row: dict) -> list[str]:
    """Names of every strategy this built bet row satisfies (can be several)."""
    prop = is_prop_or_weather(row.get("question", "") or "")
    p = row.get("entry_price") or 0.0
    conf = row.get("confidence") or 0.0
    edge = row.get("edge") or 0.0
    sig = row.get("signals") or {}
    grounded = bool(sig.get("grounded"))
    sources = sig.get("source_count") or 0
    ev = (edge / p) if p else 0.0
    out = []
    for s in STRATEGIES:
        if prop and not s.get("allow_props", False):
            continue
        if not (s["min_price"] <= p <= s["max_price"]):
            continue
        if edge < s.get("min_edge", 0.0):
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
Expected: PASS (existing 5 kept + 4 new)

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add src/polymath/signals/explore.py tests/signals/test_explore.py
git commit -m "feat: 3 loose paper strategies + per-strategy prop/min_edge gating"
```

---

### Task 2: Widen the explore build band + reinstall/smoke

**Files:**
- Modify: `src/polymath/signals/cli.py` (the `explore` command's `build_bet` call, ~line 215)
- Test: `tests/signals/test_explore_cli.py`

**Interfaces:**
- Consumes: `strategies_matching` with loose strategies (Task 1).
- Produces: the `explore` command builds bets with `min_edge=0.03, min_price=0.05, max_price=0.95` so loose bets are logged; `max_edge=cfg.max_edge` (0.25) retained.

- [ ] **Step 1: Write the failing test**

In `tests/signals/test_explore_cli.py`, add a test that a prop market now logs loose rows. Reuse the file's existing `_mk`, `_Est`, `_FakeGamma`, `_FakeResearcher` helpers (add a prop variant):

```python
class _FakeGammaProp:
    def __init__(self, *a, **k): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def fetch_active_markets(self, **k):
        return [_mk("p1", "Team A vs Team B: Both Teams to Score", 0.60)]


class _FakeResearcherModerate:
    def research(self, m):
        return _Est(prob=0.70, conf=0.55, sources=4)   # prop, moderate conf


def test_explore_logs_loose_prop_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(climod, "GammaClient", _FakeGammaProp)
    monkeypatch.setattr(climod, "_make_researcher", lambda cfg: _FakeResearcherModerate())
    led = tmp_path / "explore_bets.jsonl"
    res = runner.invoke(app, ["explore", "--window-hours", "720",
                              "--max-candidates", "5", "--ledger", str(led)])
    assert res.exit_code == 0, res.output
    rows = [json.loads(l) for l in led.read_text().splitlines() if l.strip()]
    strategies = {r["strategy"] for r in rows}
    assert "loose-props" in strategies or "loose-all" in strategies
    assert strategies.isdisjoint({"control", "conviction", "value",
                                  "safe-longshot", "consensus"})  # prop -> no strict
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_explore_cli.py::test_explore_logs_loose_prop_rows -v`
Expected: FAIL (current build band min_price=0.10 and prop excluded → no rows)

- [ ] **Step 3: Widen the build band**

In `src/polymath/signals/cli.py`, in the `explore` command, change the `build_bet` call (currently `min_edge=cfg.min_edge, max_edge=cfg.max_edge, min_price=0.10, max_price=0.90`) to:

```python
        # Wide band so loose strategies see props/low-edge/wide-price bets; each
        # strategy re-gates its own band. max_edge (0.25) misread guard retained.
        row = build_bet(m, est, min_edge=0.03, max_edge=cfg.max_edge,
                        min_price=0.05, max_price=0.95, stake=cfg.bet_stake,
                        profile=profile, timestamp=_now())
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_explore_cli.py -v`
Expected: PASS (new test + the existing explore-cli tests)

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add src/polymath/signals/cli.py tests/signals/test_explore_cli.py
git commit -m "feat: widen explore build band so loose strategies log props/wide-price"
```

- [ ] **Step 7: Reinstall runtime + smoke test**

Run: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`
Then: `~/.polymath/venv/bin/polymath explore --window-hours 24 --max-candidates 6 --ledger /tmp/loose_smoke.jsonl`
Expected: prints `explore: logged N rows across S strategies ...` with N/S larger than before (props now included); the rows include `loose-*` strategy tags. Report the strategy names seen, then remove `/tmp/loose_smoke.jsonl`.

---

## Self-Review

- **Spec coverage:** per-strategy `allow_props`+`min_edge` and matcher restructure (Task 1) ✓; 3 loose strategies with the spec's exact thresholds (Task 1) ✓; strict five unchanged via `allow_props=False,min_edge=0.05` (Task 1, existing tests still pass) ✓; wider build band 0.05–0.95/min_edge 0.03 with `max_edge` retained (Task 2) ✓; paper-only/isolation — explore writes only its ledger, unchanged (Task 2 test asserts no strict rows for a prop; isolation from prior explore test still holds) ✓; per-strategy analyze + rank gate already generic (no change) ✓.
- **Placeholders:** none — every code step is complete.
- **Type consistency:** `strategies_matching(row) -> list[str]` unchanged signature; new dict fields `allow_props`/`min_edge` read via `.get(...)` defaults so any stray dict without them is safe; `build_bet(..., min_edge, max_edge, min_price, max_price, ...)` matches its existing signature.
- **Note:** `allow_props=True` also technically permits weather (one `is_prop_or_weather` fn), but the explore feed is sports-only so weather never appears operationally — documented in the spec.
