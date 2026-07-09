# Multi-Strategy Safe-Longshot Paper Exploration (sports)

**Date:** 2026-07-09
**Status:** Design approved (pivoted to sports after a live data check), pending spec review

## 1. Overview

We wanted to test many betting strategies — especially cheap "safe longshots" —
to see which is most consistent, as paper, before risking real money. The plan
was to run it on non-sport categories. **A live data check killed that: markets
resolving within 30 days are `0` politics / econ / geopolitics** (they resolve
months out). Comparing strategies needs lots of settled bets *fast*, and that
data only exists in **sports** (hundreds of near-term markets, including many
cheap underdogs).

So this feature runs a **paper-only, multi-strategy exploration over SPORTS
markets.** Each market is researched once; that estimate is scored against a slate
of named strategies; every strategy that qualifies logs its own paper bet tagged
with the strategy name. After enough *distinct settled markets*, `analyze` ranks
strategies by profitability (with variance shown), and only a strategy that also
survives **out-of-sample** validation is a candidate for real money later.

**Critical:** sports is also where the real money runs. So this track's isolation
is **not** category-based — it is purely the separate ledger + the fact that it
never emits alerts. The existing real path (`bet` → `pilot.jsonl` → `notify` →
`real_bets.jsonl`) is untouched and never reads the explore ledger.

## 2. Goals & non-goals

**Goals**
- Compare multiple sports betting strategies on the same researched markets,
  cheaply (one research call feeds all strategies), as paper.
- Include a strict "safe + well-paying" cheap-longshot strategy in the slate.
- Wide, closing-soon-first coverage (daily ~400 + hourly 24h sweep) so each
  strategy accumulates enough distinct settled markets to judge.
- Rigorous per-strategy measurement with a minimum-sample gate and out-of-sample
  validation, so we don't promote noise (winner's curse).
- Zero coupling to real money.

**Non-goals**
- No real-money bets from this track this phase (paper-only; any promotion is a
  later, separate decision requiring out-of-sample confirmation).
- No change to `bet`/`notify`/real/shadow behavior or the 0.35 real-money floor.
- No per-bet phone alerts for exploration bets — daily count + on-demand review.
- Non-sport is deferred (handled later by slowly widening the category-shadow
  window as those markets appear); not built here.
- Props/weather stay excluded (`is_prop_or_weather`) — the cheap-longshot test is
  on real match outcomes (underdog moneylines), not exact-score props.

## 3. Design

### 3.1 The strategy slate

`signals/explore.py` defines `STRATEGIES`, each a named parameter profile scored
against a built bet row (carrying `entry_price`, `edge`, `confidence`,
`signals.grounded`, `signals.source_count`; `EV = edge / entry_price`). A
weather/prop market (`is_prop_or_weather`) is excluded before any strategy runs.

| Strategy | Gate | Hypothesis |
|----------|------|-----------|
| `control` | price 0.35–0.90, edge ≥ 0.05, conf ≥ 0.6 | baseline to beat |
| `conviction` | price 0.35–0.90, conf ≥ 0.80, grounded, sources ≥ 3 | "only when very sure" |
| `value` | price ≥ 0.10, conf ≥ 0.70, EV ≥ 0.25 | "chase payoff, allow cheap" |
| `safe-longshot` | price 0.10–0.35, conf ≥ 0.75, grounded, sources ≥ 3, EV ≥ 0.15 | cheap-but-safe |
| `consensus` | price 0.35–0.90, conf ≥ 0.70, grounded, sources ≥ 5 | "only on strong agreement" |

`strategies_matching(row) -> list[str]` returns every strategy the row satisfies
(a market can match several). `max_edge` misread guard is enforced upstream by
`build_bet`. Thresholds live in code, not config, so the slate reads in one place.

### 3.2 Wider, closing-soon-first selection

`select_diverse` gains `order_by: str = "liquidity"`; with `"end_date"` each
category bucket is ordered soonest-closing first. Default preserves `bet`
behavior. Exploration passes `order_by="end_date"`, `categories=["sports"]`.

### 3.3 New `explore` command

`polymath explore` (signals/cli.py):
- Options: `--window-hours` (720 daily / 24 sweep), `--max-candidates`,
  `--ledger` (default `explore_bets.jsonl`), `--config`/`--profile`.
- Fetch date-bounded markets (now → now+window), like `bet`.
- `select_diverse(..., order_by="end_date", categories=["sports"],
  max_candidates=cfg.explore_max_candidates)`.
- Dedup: skip any market whose `condition_id` already appears in the explore
  ledger (research each once; all strategies scored at that time).
- Research each; `build_bet(..., min_edge=0.05, min_price=0.10, max_price=0.90)`
  so cheap bets reach scoring.
- For each built row, for every name in `strategies_matching(row)`, append a
  ledger row = the bet row **plus** `strategy=<name>`, `hours_to_close`,
  `track="explore"`. No match → skip.
- **Isolation guard:** `explore` only ever writes its own `--ledger`. It must not
  import or call the notify/real/shadow path. A regression test asserts an explore
  run leaves `real_bets.jsonl`/`shadow_bets.jsonl` untouched.
- Print one line: logged N rows across S strategies from M candidates.

### 3.4 Cadence

- **Daily broad** (existing `com.polymath.pilot` script): append
  `explore --window-hours 720 --max-candidates 400` and `settle --ledger
  explore_bets.jsonl`.
- **Hourly 24h sweep** (NEW launchd agent `com.polymath.sweep`, `StartInterval
  3600`): script runs `explore --window-hours 24 --max-candidates 150` then
  `settle --ledger explore_bets.jsonl`. Dedup keeps steady-state cheap. The script
  must fail loudly (propagate non-zero exit) so a silent breakage is visible —
  the original pilot masked a crash behind exit 0.

### 3.5 Measurement (the rigor #2–#4 fixes)

- `build_report` gains grouping by `strategy`; `analyze --ledger
  explore_bets.jsonl` prints, per strategy: **distinct settled markets, win rate,
  avg entry price, total P&L, ROI, and profit-per-bet** — so a low-variance
  favorite strategy and a lumpy longshot strategy are read on their own terms
  (profitability + variance, not raw "steadiness").
- **Minimum-sample gate:** a strategy is not *rankable* until it has **≥ 30
  distinct settled markets** (`analyze` marks under-sampled strategies
  "insufficient" rather than ranking them). Guards against small-sample flukes and
  the fact that overlapping strategies share correlated outcomes.
- **Confidence calibration:** because conviction/consensus lean on the AI's
  self-reported confidence (which we've seen miscalibrated on sports at 0.5–0.6),
  `analyze` also reports a per-confidence-bucket predicted-vs-actual table for the
  explore ledger, so we can see whether an 0.8 call actually hits ~80%.
- **Out-of-sample rule (promotion):** the apparent best strategy must then be
  re-validated on a *fresh* period before any real-money consideration. Written
  here so it can't be rationalized away at review (~2026-08-08 first look).

## 4. Components & interfaces

| Unit | Responsibility | Interface |
|------|----------------|-----------|
| `STRATEGIES` + `strategies_matching(row)` | Strategy slate + matcher | list + pure fn → list[str] |
| `select_diverse(..., order_by=)` | Closing-soon ordering | existing + new kwarg |
| `explore` command | Wide sports scan, score all strategies, log per match, isolated | writes explore ledger only |
| `com.polymath.sweep` + sweep script | Hourly 24h run, fail-loud | launchd glue |
| `build_report` per-strategy + calibration | strategy scorecards, sample gate | grouped metrics |

## 5. Config changes (new fields)

- `explore_max_candidates: int = 400`
- `explore_min_settled_to_rank: int = 30`
- (sweep budget via CLI flag `--max-candidates 150`; explore category fixed to
  sports in the command)
- Strategy thresholds live in `signals/explore.py` `STRATEGIES`, not config.

## 6. Testing

- `strategies_matching`: table — a cheap high-conviction bet matches
  `safe-longshot` (and `value` if EV ≥ 0.25) but not `control`; a high-conf
  in-band bet matches `control`+`conviction`; 4 sources fails `consensus`, 5
  passes; low-EV fails `value`; weather/prop matches nothing. Threshold boundaries.
- `select_diverse(order_by="end_date")`: buckets ordered by soonest end_date;
  default `"liquidity"` unchanged; round-robin/no-quota preserved.
- `explore` command (fake researcher + markets): a market matching two strategies
  logs two rows with correct `strategy` + `hours_to_close`; dedups against ledger;
  uses only sports; **writes nothing to real/shadow/pilot ledgers** (isolation).
- `build_report`: per-strategy independent metrics; under-30-settled strategy
  flagged "insufficient"; confidence-bucket calibration table populated.
- Regression: `bet`/`notify`/real/shadow unchanged; real-money floor still 0.35.

## 7. Risks & honesty notes

- **Highest-risk experiment.** "Safe + well-paying + cheap" is also what a
  confident misread looks like. Conviction gates, `max_edge` guard, the sample
  gate, out-of-sample rule, and paper-only isolation are the safety net. Judge by
  *settled outcomes*, never paper optimism.
- **Correlated strategies:** they bet overlapping markets and share outcomes, so
  the per-strategy results are not independent samples and the "winner" is upward-
  biased by selection. Hence the ≥30-distinct-settled gate AND out-of-sample
  re-validation before any real money.
- **Consistency vs. variance:** cheap-longshot returns are lumpy by nature and may
  never look "steady" even when profitable; read profit-per-bet with its variance,
  not smoothness.
- **Isolation is load-bearing and category-blind now** — sports is both the real
  and the explore domain, so only the ledger + no-alerts boundary separates them.
  The isolation regression test is not optional.
- **Compute:** daily ~400 + hourly sweeps is heavy; caps + dedup contain it;
  monitor runtime, dial back if needed. Hourly job must fail loudly.
