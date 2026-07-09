# Safe-Longshot High-Volume Paper Exploration

**Date:** 2026-07-09
**Status:** Design approved, pending spec review

## 1. Overview

The pilot deliberately researches only ~80 markets/day and rejects every bet
priced below 0.35, because week 1 proved the model *systematically overvalues
cheap longshots* (confidently calls a true-10% event 19%, then loses). That
discipline protects the real-money (sports, in-band) path — and it stays.

This feature adds a **separate, paper-only exploration track** that casts a much
wider net to answer one question: *can we reliably pick cheap longshots that are
both safe and well-paying?* It researches far more markets (daily + an hourly
24h-closer sweep), admits sub-0.35 bets, but only keeps ones that clear **two
gates at once** — the AI is genuinely convinced (safe) AND the payoff is real
(well-paying). Everything it produces is **paper**, logged to its own ledger and
settled, so its edge can be measured before a dollar is risked.

Real money and the existing real/shadow alert flow are **completely untouched and
isolated** from this track.

## 2. Goals & non-goals

**Goals**
- Research a lot more markets/day, soonest-closing first, incl. an hourly 24h sweep.
- Admit cheap bets (0.10–0.35) that pass a strict *safe + well-paying* filter.
- Log everything to a dedicated `explore_bets.jsonl`, tagged by track, settled,
  so `analyze` can tell us which cheap bets actually win.
- Zero coupling to real money — the exploration path never feeds real alerts.

**Non-goals**
- No real-money longshots this phase (paper-only; promotion is a later decision).
- No per-bet phone alerts for exploration bets (volume too high) — daily count +
  on-demand review only.
- No change to `bet`/`notify`/real/shadow behavior or the 0.35 real-money floor.

## 3. Design

### 3.1 The exploration filter (two gates)

New `signals/explore.py` with `is_explore_worthy(row, *, min_price, min_confidence,
min_sources, min_ev) -> bool`, True only when ALL hold:

- **Not weather/prop** — reuse `is_prop_or_weather` (confident.py). Those traps
  stay excluded everywhere.
- **Price floor** — `entry_price >= min_price` (default **0.10**; no sub-dime dust).
  Upper bound stays 0.90 via `build_bet`'s `max_price`.
- **Safe (AI convinced):** `confidence >= min_confidence` (default **0.75**),
  `signals.grounded is True`, `signals.source_count >= min_sources` (default **3**).
- **Well-paying:** `EV = edge / entry_price >= min_ev` (default **0.15**). Cheap
  bets clear this only when the edge is genuinely large relative to price.
- The misread guard (`edge <= max_edge`) is already enforced by `build_bet`; a
  10¢ candy called 40% never reaches this filter.

`track = "longshot" if entry_price < 0.35 else "core"`. The same two gates apply
to both — the whole track is uniformly safe + well-paying; `track` only labels
which price regime, for analysis.

### 3.2 Wider, closing-soon-first selection

`select_diverse` gains `order_by: str = "liquidity"`. When `order_by == "end_date"`,
each category bucket is ordered soonest-closing first instead of most-liquid.
Default preserves existing behavior for `bet`. Exploration uses `"end_date"`.

### 3.3 New `explore` command

`polymath explore` (in signals/cli.py):
- Options: `--window-hours` (720 daily / 24 sweep), `--max-candidates`,
  `--ledger` (default `explore_bets.jsonl`), plus the four filter thresholds and
  `--config`/`--profile`.
- Fetch date-bounded markets (now → now+window), like `bet`.
- `select_diverse(..., order_by="end_date", categories=cfg.target_categories,
  max_candidates=cfg.explore_max_candidates)`.
- Dedup against the explore ledger's `condition_id`s (research each market once;
  new entrants get picked up on later runs).
- Research each; `build_bet(..., min_price=cfg.explore_min_price, max_price=0.90)`
  so cheap bets are admitted to scoring.
- Keep rows passing `is_explore_worthy`; stamp `track` and `hours_to_close`
  (from `end_date - now`); append to the explore ledger.
- Print a one-line summary: logged N (core C / longshot L) from M candidates.

### 3.4 Cadence

- **Daily broad** (existing `com.polymath.pilot` run script): after the current
  steps, add `explore --window-hours 720 --max-candidates 400` and a `settle` of
  `explore_bets.jsonl`.
- **Hourly 24h sweep** (NEW launchd agent `com.polymath.sweep`, `StartInterval
  3600`): a small script that runs `explore --window-hours 24 --max-candidates 150`
  then `settle --ledger explore_bets.jsonl`. Dedup keeps steady-state cheap — only
  markets newly within 24h are researched each hour.

### 3.5 Measurement

- `analyze --ledger explore_bets.jsonl` gives the overall paper scorecard.
- Add a **per-track breakdown** so core vs longshot are judged separately: extend
  `build_report`/`analyze` to group by the `track` field (a small grouping over
  existing metrics — settled, win rate, ROI per track).
- **Review ~2026-08-08:** does `longshot` actually pay? If yes, discuss promoting
  safe longshots toward real money (separate decision, like category promotion).

## 4. Components & interfaces

| Unit | Responsibility | Interface |
|------|----------------|-----------|
| `is_explore_worthy(row, *, min_price, min_confidence, min_sources, min_ev)` | The two-gate filter | pure fn → bool |
| `select_diverse(..., order_by=)` | Add closing-soon ordering | existing + new kwarg |
| `explore` command | Wide scan, admit-cheap, filter, tag, log | writes explore ledger |
| `com.polymath.sweep` + sweep script | Hourly 24h-closer run | launchd glue |
| `build_report` per-track | core vs longshot scorecards | grouped metrics |

## 5. Config changes (new fields)

- `explore_max_candidates: int = 400`
- `explore_min_price: float = 0.10`
- `explore_min_confidence: float = 0.75`
- `explore_min_sources: int = 3`
- `explore_min_ev: float = 0.15`
- (sweep budget passed as a CLI flag: `--max-candidates 150`)

## 6. Testing

- `is_explore_worthy`: table — safe+well-paying cheap bet passes; low confidence
  rejected; ungrounded rejected; too-few-sources rejected; low-EV rejected;
  sub-0.10 rejected; weather/prop rejected; in-band high-conviction passes as
  `core`. EV boundary case.
- `select_diverse(order_by="end_date")`: buckets ordered by soonest end_date;
  `order_by="liquidity"` (default) unchanged; round-robin/no-quota preserved.
- `explore` command (fake researcher + markets): admits a cheap conviction bet,
  tags `track` correctly, stamps `hours_to_close`, dedups against ledger, never
  writes to real/shadow ledgers.
- `build_report` per-track: core and longshot metrics computed independently.
- Regression: `bet`/`notify`/real/shadow unchanged; real-money floor still 0.35.

## 7. Risks & honesty notes

- **This is the highest-risk experiment** — "safe + well-paying + cheap" is
  exactly what a confident misread looks like. The two gates + misread guard +
  paper-only isolation are the safety net. At review, judge by *settled outcomes*,
  not paper optimism.
- **Compute:** daily ~400 + hourly sweeps is a lot of research calls. `max_candidates`
  caps each run; dedup makes the hourly steady-state cheap; monitor runtime and
  dial back cadence/budget if heavy.
- **Isolation is load-bearing:** `notify`'s real path reads only `pilot.jsonl`;
  the explore track must never be wired into it. Any future coupling is a
  real-money decision, not a refactor.
- **Classifier/prop-weather exclusions still apply** — no weather longshots.
