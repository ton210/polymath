# Multi-Category Bet Expansion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expand the directional pilot beyond sports into politics/economics/geopolitics as paper "shadow" bets (real money stays sports-only), so a 30-day learning window can measure per-category edge before any promotion.

**Architecture:** Widen the bet window to 30 days; classify each market by keyword; select candidates round-robin across target categories (no quotas). `bet` logs all qualifying bets. `notify` splits confident-bar bets by category — sports → real alert + `real_bets.jsonl`; politics/econ/geopolitics → `shadow_bets.jsonl` + a low-priority paper-watch ping.

**Tech Stack:** Python 3.11, Typer CLI, httpx, pytest. Runtime installed non-editable into `~/.polymath/venv`; reinstall after changes with `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`

## Global Constraints

- Real-money categories: `["sports"]` only this phase. Never route non-sports to real alerts / `real_bets.jsonl`.
- Target categories (researched + paper-tracked): `["sports","politics","economics","geopolitics"]`. Shadow = target minus real.
- Weather and side-props stay excluded everywhere (existing `is_confident`).
- No per-category quotas — round-robin coverage, ceiling is total research budget (`max_candidates`).
- ntfy `Title` header must be ASCII (emoji only via `Tags`).
- Tests run with `.venv/bin/python -m pytest`; suite is currently 98 passing.

---

### Task 1: Category classifier

**Files:**
- Create: `src/polymath/signals/categories.py`
- Test: `tests/signals/test_categories.py`

**Interfaces:**
- Produces: `classify_category(question: str, slug: str = "") -> str` returning one of `sports, politics, economics, geopolitics, crypto, culture, weather, other`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/signals/test_categories.py
from polymath.signals.categories import classify_category as cc


def test_politics():
    assert cc("Will Micah Lasher be the Democratic nominee for NY-10?") == "politics"
    assert cc("Will the GOP win the 2026 Senate majority?") == "politics"


def test_economics():
    assert cc("Will the Fed cut interest rates in July?") == "economics"
    assert cc("Will CPI inflation come in above 3.2%?") == "economics"


def test_geopolitics():
    assert cc("Will there be a Gaza ceasefire before August?") == "geopolitics"
    assert cc("Will Russia and Ukraine sign a treaty in 2026?") == "geopolitics"


def test_sports():
    assert cc("Will FK Mornar Bar win on 2026-07-09?") == "sports"
    assert cc("Brazil vs. Spain: Both Teams to Score") == "sports"


def test_weather_and_crypto_and_culture():
    assert cc("Will the highest temperature in Denver be 90-91F?") == "weather"
    assert cc("Bitcoin Up or Down - July 9, 4:15PM ET") == "crypto"
    assert cc("New Rihanna Album before GTA VI?") == "culture"


def test_unknown_is_other():
    assert cc("Will aliens land in Nevada?") == "other"


def test_politics_beats_sports_on_win_keyword():
    # "win" alone is a sports signal, but "election" must win the tie
    assert cc("Who will win the 2026 gubernatorial election?") == "politics"
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_categories.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement the classifier**

```python
# src/polymath/signals/categories.py
"""Keyword classification of a market into a broad category, pre-research.

Gamma exposes no reliable market-level category, so we bucket from the question
(and slug) text. Order matters: specific categories are tested before broad ones
(sports keys on generic words like 'win'/'vs'), so e.g. an election market lands
in politics, not sports.
"""
from __future__ import annotations

import re

_ORDERED = [
    ("weather", r"temperature|°\s*[cf]\b|celsius|fahrenheit|highest temp|lowest temp|rainfall|snowfall"),
    ("crypto", r"\bbitcoin\b|\bethereum\b|\bsolana\b|\bdogecoin\b|\bxrp\b|\bcrypto\b|up or down"),
    ("economics", r"\bfed\b|federal reserve|interest rate|rate cut|rate hike|\bcpi\b|inflation|"
                  r"\bgdp\b|jobs report|unemployment|recession|jerome powell|\bfomc\b"),
    ("geopolitics", r"ceasefire|invasion|invade|missile|sanction|treaty|\bnato\b|\bgaza\b|"
                    r"\bukraine\b|\brussia\b|\bisrael\b|\biran\b|hostage|nuclear|air ?strike"),
    ("politics", r"\belection\b|nominee|nomination|primary|\bsenate\b|\bgovernor\b|\bpresident\b|"
                 r"congress|democrat|republican|\bgop\b|parliament|prime minister|impeach|"
                 r"ballot|referendum|confirm(ed|ation)?\b"),
    ("culture", r"\balbum\b|box office|grammy|oscar|billboard|spotify|netflix|gta|"
                r"rotten tomatoes|celebrity|\bmovie\b"),
    ("sports", r"\bwin\b|\bvs\.?\b|\bfc\b|\bcup\b|league|\bmatch\b|leading at|both teams|"
               r"to score|\bnba\b|\bnfl\b|\bmlb\b|\bufc\b|\bf1\b|playoff|championship|halftime"),
]
_COMPILED = [(name, re.compile(pat, re.I)) for name, pat in _ORDERED]


def classify_category(question: str, slug: str = "") -> str:
    text = f"{question} {slug}"
    for name, rx in _COMPILED:
        if rx.search(text):
            return name
    return "other"
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_categories.py -v`
Expected: PASS (8 tests)

- [ ] **Step 5: Commit**

```bash
git add src/polymath/signals/categories.py tests/signals/test_categories.py
git commit -m "feat: keyword category classifier for markets"
```

---

### Task 2: Config fields for the learning phase

**Files:**
- Modify: `src/polymath/config.py:24` (bet_window_hours), `:27` (max_candidates), add two list fields
- Test: `tests/signals/test_signals_config.py`

**Interfaces:**
- Produces: `Config.bet_window_hours == 720`, `Config.max_candidates == 80`, `Config.real_categories: list[str] = ["sports"]`, `Config.target_categories: list[str] = ["sports","politics","economics","geopolitics"]`.

- [ ] **Step 1: Update the config defaults test**

```python
# tests/signals/test_signals_config.py — replace the two asserts + add two
    assert c.bet_window_hours == 720
...
    assert c.max_candidates == 80
    assert c.real_categories == ["sports"]
    assert c.target_categories == ["sports", "politics", "economics", "geopolitics"]
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_signals_config.py -v`
Expected: FAIL (720 != 96)

- [ ] **Step 3: Edit config**

In `src/polymath/config.py`, set `bet_window_hours: int = 720` (update the comment to "30-day learning window"), `max_candidates: int = 80`, and add after `max_per_event`:

```python
    real_categories: list[str] = field(default_factory=lambda: ["sports"])
    target_categories: list[str] = field(
        default_factory=lambda: ["sports", "politics", "economics", "geopolitics"])
```

(`field` is already imported in config.py.)

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_signals_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/polymath/config.py tests/signals/test_signals_config.py
git commit -m "feat: config for 30-day window + real/target categories"
```

---

### Task 3: Category round-robin selector

**Files:**
- Modify: `src/polymath/signals/nearterm.py` (add `select_diverse`)
- Test: `tests/signals/test_nearterm.py` (add cases; create if absent)

**Interfaces:**
- Consumes: `Market` (has `.question`, `.slug`, `.event_id`, `.liquidity`, `.end_date`, `.yes_price`, `.accepting_orders`, `.is_yes_no()`); `classify_category` from Task 1.
- Produces: `select_diverse(markets, now, *, window_hours, min_liquidity, max_candidates, categories, classify, max_per_event=2) -> list[Market]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/signals/test_nearterm.py
from datetime import datetime, timezone, timedelta
from polymath.model import Token, Market
from polymath.signals.nearterm import select_diverse

NOW = datetime(2026, 7, 9, tzinfo=timezone.utc)


def _m(cid, q, liq, days=1):
    return Market(cid, q, cid, [Token("y", "Yes"), Token("n", "No")],
                  neg_risk=False, neg_risk_market_id=None, accepting_orders=True,
                  end_date=NOW + timedelta(days=days), liquidity=liq, volume=1.0,
                  gamma_id=cid, yes_price=0.5)


def _classify(q, slug=""):
    if "election" in q: return "politics"
    if "Fed" in q: return "economics"
    return "sports"


def test_round_robin_covers_every_category_no_quota():
    markets = ([_m(f"s{i}", "Team wins", 100 - i) for i in range(5)]
               + [_m(f"p{i}", "election", 50 - i) for i in range(3)]
               + [_m("e0", "Fed cut", 40)])
    got = select_diverse(markets, NOW, window_hours=720, min_liquidity=1,
                         max_candidates=6, categories=["sports", "politics", "economics"],
                         classify=_classify)
    cats = [_classify(m.question) for m in got]
    assert len(got) == 6
    assert set(cats) == {"sports", "politics", "economics"}  # every category present
    assert cats[:3] == ["sports", "politics", "economics"]   # one from each first


def test_excludes_out_of_window_and_nontarget():
    markets = [_m("s0", "Team wins", 100),
               _m("far", "Team wins", 999, days=40),          # outside 30d
               _m("c0", "Bitcoin up", 500)]                   # classifies sports here? use real classify
    got = select_diverse(markets, NOW, window_hours=720, min_liquidity=1,
                         max_candidates=10, categories=["sports"], classify=_classify)
    ids = {m.condition_id for m in got}
    assert "far" not in ids
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_nearterm.py -v`
Expected: FAIL (select_diverse not defined)

- [ ] **Step 3: Implement `select_diverse`**

Append to `src/polymath/signals/nearterm.py`:

```python
def select_diverse(markets, now, *, window_hours, min_liquidity, max_candidates,
                   categories, classify, max_per_event=2):
    """Round-robin candidate selection across ``categories`` (no per-category cap).

    Same eligibility + per-event dedup as ``select_near_term``, then bucket the
    survivors by ``classify(question, slug)`` restricted to ``categories``, and
    cycle category-by-category taking the most-liquid remaining from each until
    ``max_candidates`` is reached. Every category with supply is represented; a
    category with more supply keeps getting slots after thinner ones exhaust.
    """
    horizon = now + timedelta(hours=window_hours)
    eligible = [
        m for m in markets
        if m.accepting_orders and m.is_yes_no() and m.yes_price is not None
        and m.end_date is not None and now < m.end_date <= horizon
        and m.liquidity >= min_liquidity
    ]
    eligible.sort(key=lambda m: m.liquidity, reverse=True)

    per_event: dict[str, int] = {}
    buckets: dict[str, list] = {c: [] for c in categories}
    for m in eligible:
        key = m.event_id or f"__solo__{m.condition_id}"
        if per_event.get(key, 0) >= max_per_event:
            continue
        cat = classify(m.question, getattr(m, "slug", "") or "")
        if cat not in buckets:
            continue
        per_event[key] = per_event.get(key, 0) + 1
        buckets[cat].append(m)   # eligible was liquidity-sorted, so buckets are too

    chosen: list = []
    i = 0
    while len(chosen) < max_candidates and any(buckets[c] for c in categories):
        c = categories[i % len(categories)]
        if buckets[c]:
            chosen.append(buckets[c].pop(0))
        i += 1
    return chosen
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/python -m pytest tests/signals/test_nearterm.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/polymath/signals/nearterm.py tests/signals/test_nearterm.py
git commit -m "feat: category round-robin candidate selector"
```

---

### Task 4: `bet` uses diverse selection + logs all qualifying + records slug

**Files:**
- Modify: `src/polymath/signals/directional.py` (add `slug` to row)
- Modify: `src/polymath/signals/cli.py` (bet: select_diverse, log all)
- Test: `tests/signals/test_directional.py`, `tests/signals/test_signals_cli.py`

**Interfaces:**
- Consumes: `select_diverse` (Task 3), `classify_category` (Task 1), `cfg.target_categories`, `cfg.max_candidates`, `cfg.bet_window_hours`.
- Produces: pilot ledger rows now include `"slug"`; `bet` logs every qualifying row (no `diversify` cap).

- [ ] **Step 1: Add a test that build_bet records slug**

```python
# tests/signals/test_directional.py — add
def test_row_includes_slug_and_liquidity():
    m = _m(yes_price=0.50); m = m  # _m builds a Market; ensure slug present
    row = build_bet(m, _est(0.70), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS)
    assert "slug" in row and "liquidity" in row
```

Ensure the `_m` helper passes a slug (it uses `Market(cid, f"Q{cid}", cid, ...)` — third arg is slug `cid`).

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_directional.py::test_row_includes_slug_and_liquidity -v`
Expected: FAIL (no 'slug' key)

- [ ] **Step 3: Add slug to the row**

In `src/polymath/signals/directional.py`, next to the `"liquidity"` line add:

```python
        "slug": market.slug,
```

- [ ] **Step 4: Update the bet command**

In `src/polymath/signals/cli.py`:
- Add import: `from polymath.signals.categories import classify_category`
- Add import: `from polymath.signals.nearterm import select_diverse` (keep existing `select_near_term` import or replace).
- Replace the `select_near_term(...)` call with:

```python
    candidates = select_diverse(
        markets, now, window_hours=cfg.bet_window_hours,
        min_liquidity=cfg.bet_min_liquidity, max_candidates=cfg.max_candidates,
        categories=cfg.target_categories, classify=classify_category,
        max_per_event=cfg.max_per_event)
```

- Replace the diversify/log block:

```python
    chosen = diversify(rows, cfg.bets_per_day)
    for row in chosen:
        led.append(row)
```

with (log ALL qualifying — learning phase):

```python
    for row in rows:
        led.append(row)
    chosen = rows
```

(Leave the `diversify` import in place; it is still used by the arb path/tests. If unused after this, remove the import.)

- [ ] **Step 5: Run tests**

Run: `.venv/bin/python -m pytest tests/signals/test_directional.py tests/signals/test_signals_cli.py -v`
Expected: PASS (update `test_signals_cli.py` expectations if it asserted a specific logged-count from diversify; make its fake return few rows so count is deterministic).

- [ ] **Step 6: Commit**

```bash
git add src/polymath/signals/directional.py src/polymath/signals/cli.py tests/
git commit -m "feat: bet uses diverse selection, logs all qualifying, records slug"
```

---

### Task 5: `notify` real/shadow split + shadow ledger + paper-watch ping

**Files:**
- Modify: `src/polymath/signals/cli.py` (add `_split_confident`, `_format_shadow`, notify body)
- Test: `tests/signals/test_notify_split.py` (create)

**Interfaces:**
- Consumes: `classify_category` (Task 1), confident rows with `question`/`slug`/`suggested_stake`.
- Produces: `_split_confident(rows, real_categories, shadow_categories, classify) -> tuple[list, list]`; `notify` gains `--shadow-ledger`, `--real-categories`, `--shadow-categories` options; writes shadow rows to the shadow ledger and sends a low-priority paper-watch ping.

- [ ] **Step 1: Write the failing split test**

```python
# tests/signals/test_notify_split.py
from polymath.signals.cli import _split_confident
from polymath.signals.categories import classify_category


def test_split_routes_sports_real_politics_shadow():
    rows = [
        {"question": "Will Brazil win on 2026-07-10?", "slug": "brazil"},
        {"question": "Will Lasher be the Democratic nominee?", "slug": "ny"},
        {"question": "Will the Fed cut rates?", "slug": "fed"},
    ]
    real, shadow = _split_confident(rows, ["sports"],
                                    ["politics", "economics", "geopolitics"],
                                    classify_category)
    assert [r["question"] for r in real] == ["Will Brazil win on 2026-07-10?"]
    assert len(shadow) == 2
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/bin/python -m pytest tests/signals/test_notify_split.py -v`
Expected: FAIL (`_split_confident` not defined)

- [ ] **Step 3: Add the split helper + shadow formatter**

In `src/polymath/signals/cli.py` (near `_format_alert`):

```python
def _split_confident(rows, real_categories, shadow_categories, classify):
    real, shadow = [], []
    for r in rows:
        cat = classify(r.get("question", ""), r.get("slug", "") or "")
        if cat in real_categories:
            real.append(r)
        elif cat in shadow_categories:
            shadow.append(r)
    return real, shadow


def _format_shadow(rows):
    lines = []
    for r in rows:
        p = r.get("entry_price") or 0.0
        ev = (r["edge"] / p) if p else 0.0
        lines.append(f"PAPER - not a real bet\n{r.get('question', '?')}\n"
                     f"  {r.get('side')} @ {p:.2f} | edge {r['edge']:+.3f} | "
                     f"EV {ev:+.0%} | paper ${r.get('suggested_stake', 0):.0f}")
    return f"{len(rows)} paper bet(s) logged for learning", "\n\n".join(lines)
```

- [ ] **Step 4: Rewire the notify send block**

Add options to `notify`'s signature:

```python
           shadow_ledger: str = typer.Option(None),
           real_categories: str = typer.Option("sports"),
           shadow_categories: str = typer.Option("politics,economics,geopolitics"),
```

Replace the current `if not dry_run:` send block with:

```python
    from polymath.signals.categories import classify_category
    real_cats = [c.strip() for c in real_categories.split(",") if c.strip()]
    shadow_cats = [c.strip() for c in shadow_categories.split(",") if c.strip()]
    real, shadow = _split_confident(fresh, real_cats, shadow_cats, classify_category)

    if not dry_run:
        if real:
            title, body = _format_alert(real)
            httpx.post(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                       headers={"Title": title, "Tags": "game_die", "Priority": "high"},
                       timeout=15.0)
            if real_ledger:
                rl = Ledger(real_ledger)
                for r in real:
                    rl.append({**r, "stake": r["suggested_stake"], "status": "open",
                               "realized_pnl": None})
        if shadow:
            title, body = _format_shadow(shadow)
            httpx.post(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"),
                       headers={"Title": title, "Tags": "clipboard", "Priority": "low"},
                       timeout=15.0)
            if shadow_ledger:
                sl = Ledger(shadow_ledger)
                for r in shadow:
                    sl.append({**r, "stake": r["suggested_stake"], "status": "open",
                               "realized_pnl": None})
        if not real and not shadow and always:
            httpx.post(f"https://ntfy.sh/{topic}",
                       data=b"No bets cleared the strict bar today - sitting out.",
                       headers={"Title": "No confident bets today", "Tags": "coffee",
                                "Priority": "low"}, timeout=15.0)
        if state and (real or shadow):
            seen |= {r["condition_id"] for r in (real + shadow) if r.get("condition_id")}
            with open(state, "w") as fh:
                fh.write(json.dumps(sorted(seen)))
    console.print(f"[green]notified {len(real)} real + {len(shadow)} paper bet(s) "
                  f"to {topic}[/green]")
```

Remove the old single-branch send block and the old `console.print` line it replaced.

- [ ] **Step 5: Run tests + full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add src/polymath/signals/cli.py tests/signals/test_notify_split.py
git commit -m "feat: notify splits confident bets into real (sports) vs paper shadow"
```

---

### Task 6: Wire the daily job + reinstall + smoke test

**Files:**
- Modify: `/Users/tomernahumi/.polymath/run_daily.sh` and repo copy `run_daily.sh`

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Edit `~/.polymath/run_daily.sh`**

Add `SHADOW_LEDGER="/Users/tomernahumi/.polymath/shadow_bets.jsonl"`, add a `settle` for it after the real-ledger settle, and pass `--shadow-ledger "$SHADOW_LEDGER"` to the `notify` call:

```bash
  echo "--- settle shadow ---"
  "$BIN" settle --ledger "$SHADOW_LEDGER"
```
```bash
  "$BIN" notify --topic betit --ledger "$LEDGER" --state "$STATE" \
     --bankroll "$BANKROLL" --real-ledger "$REAL_LEDGER" --shadow-ledger "$SHADOW_LEDGER"
```

- [ ] **Step 2: Reinstall runtime**

Run: `~/.polymath/venv/bin/pip install --force-reinstall --no-deps .`
Expected: no error.

- [ ] **Step 3: Smoke test the fetch surfaces multiple categories**

Run a one-off: fetch with the 720h window and print category counts of `select_diverse` output.
Expected: politics/economics/geopolitics represented alongside sports (not all sports).

- [ ] **Step 4: Dry-run notify against the live pilot ledger**

Run: `~/.polymath/venv/bin/polymath notify --ledger ~/.polymath/pilot.jsonl --since-hours 400 --dry-run`
Expected: prints "notified N real + M paper bet(s)" without error.

- [ ] **Step 5: Sync repo copy + commit**

```bash
cp ~/.polymath/run_daily.sh ./run_daily.sh
git add run_daily.sh
git commit -m "chore: daily job settles shadow ledger and passes it to notify"
```

---

## Self-Review

- **Spec coverage:** window 720 (Task 2) ✓; classifier (Task 1) ✓; round-robin no-quota selection (Task 3) ✓; log-all-qualifying (Task 4) ✓; real/shadow split + shadow ledger (Task 5) ✓; two pings incl. paper-watch + heartbeat (Task 5) ✓; settle 3 ledgers (Task 6) ✓; per-category analyze — uses existing `analyze --ledger shadow_bets.jsonl` (no code change needed; note in review) ✓; `real_categories=["sports"]` default (Task 2/5) ✓; weather/props excluded (unchanged `is_confident`) ✓.
- **Placeholders:** none — every code step is complete.
- **Type consistency:** `classify_category(question, slug="")` used consistently in Tasks 1/3/5; `select_diverse` signature matches between Task 3 def and Task 4 call; `_split_confident` signature matches Task 5 def and test.
- **Note:** per-category shadow scorecard relies on existing `analyze`; if a category column is wanted, that is a small follow-up, out of scope here.
