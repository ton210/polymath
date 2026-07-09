# Multi-Strategy High-Volume Paper Exploration (non-sport)

**Date:** 2026-07-09
**Status:** Design approved, pending spec review

## 1. Overview

The pilot researches only ~80 markets/day and rejects every bet below 0.35,
because week 1 proved the model *systematically overvalues cheap longshots*. That
discipline protects the real-money path (sports, in-band, confident bar) — and it
stays exactly as is. **Sports is the one category we consider dialed in; it is not
part of this experiment.**

This feature adds a **separate, paper-only exploration track for NON-SPORT
categories** (politics, economics, geopolitics) that does two things at once:

1. **Casts a much wider net** — ~400 markets/day, soonest-closing first, plus an
   hourly sweep of everything closing within 24h.
2. **Runs several betting strategies in parallel.** Each market is researched
   *once*; that single estimate is then scored against a slate of named
   strategies. Every strategy that qualifies logs its own paper bet tagged with
   the strategy name. After enough bets, `analyze` shows which strategy is most
   *consistent* — the candidate we'd later consider promoting toward real money.

Everything here is **paper**, in its own ledger, fully isolated from real money.

## 2. Goals & non-goals

**Goals**
- Compare multiple non-sport betting strategies on the same researched markets,
  cheaply (one research call feeds all strategies).
- Include a "safe + well-paying" longshot strategy among them (cheap bets that
  clear a strict conviction + payoff bar).
- Wide, closing-soon-first coverage (daily ~400 + hourly 24h sweep) so each
  strategy accumulates enough bets to judge.
- Per-strategy scorecard (win rate, ROI, consistency) to pick a winner.
- Zero coupling to real money.

**Non-goals**
- No sports in this track (sports stays on the current real + confident-bar flow).
- No real-money non-sport bets this phase (paper-only; promotion is a later,
  separate decision informed by the per-strategy results).
- No per-bet phone alerts for exploration bets — daily count + on-demand review.
- No change to `bet`/`notify`/real/shadow behavior or the 0.35 real-money floor.

## 3. Design

### 3.1 The strategy slate

`signals/explore.py` defines an ordered list `STRATEGIES`, each a named parameter
profile evaluated against a built bet row (which carries `entry_price`, `edge`,
`confidence`, and `signals.grounded` / `signals.source_count`; `EV = edge /
entry_price`). A market that is weather/prop (`is_prop_or_weather`) is excluded
before any strategy is considered.

| Strategy | Gate |
|----------|------|
| `control` | price 0.35–0.90, edge ≥ 0.05, conf ≥ 0.6 |
| `conviction` | price 0.35–0.90, conf ≥ 0.80, grounded, sources ≥ 3 |
| `value` | price ≥ 0.10, conf ≥ 0.70, EV ≥ 0.25 |
| `safe-longshot` | price 0.10–0.35, conf ≥ 0.75, grounded, sources ≥ 3, EV ≥ 0.15 |
| `consensus` | price 0.35–0.90, conf ≥ 0.70, grounded, sources ≥ 5 |

`strategies_matching(row) -> list[str]` returns the names of every strategy the
row satisfies (a market can match several). The `max_edge` misread guard is
already enforced upstream by `build_bet`, so an implausibly large edge never
reaches any strategy. Strategy thresholds live in code (data), not config, so the
slate is easy to read and extend in one place.

### 3.2 Wider, closing-soon-first selection

`select_diverse` gains `order_by: str = "liquidity"`. When `order_by ==
"end_date"`, each category bucket is ordered soonest-closing first. Default
preserves existing `bet` behavior; exploration uses `"end_date"`.

### 3.3 New `explore` command

`polymath explore` (signals/cli.py):
- Options: `--window-hours` (720 daily / 24 sweep), `--max-candidates`,
  `--ledger` (default `explore_bets.jsonl`), `--config`/`--profile`.
- Fetch date-bounded markets (now → now+window), like `bet`.
- `select_diverse(..., order_by="end_date", categories=cfg.explore_categories,
  max_candidates=cfg.explore_max_candidates)` — **non-sport only**
  (`explore_categories = ["politics","economics","geopolitics"]`).
- Dedup: skip any market whose `condition_id` already appears in the explore
  ledger (research each market once; strategies are all scored at that time).
- Research each; `build_bet(..., min_edge=0.05, min_price=0.10, max_price=0.90)`
  so cheap bets are admitted to scoring.
- For each built row, compute `strategies_matching(row)`. For every matching
  strategy, append a ledger row = the bet row **plus** `strategy=<name>`,
  `hours_to_close` (from `end_date - now`), `track="explore"`. No match → skip.
- Print one line: logged N rows across S strategies from M candidates.

Logging one row per (market, strategy) keeps each strategy's P&L independent;
`settle` scores them all by `gamma_id`, so every strategy that took a market gets
the same win/loss outcome.

### 3.4 Cadence

- **Daily broad** (existing `com.polymath.pilot` run script): append
  `explore --window-hours 720 --max-candidates 400` and a `settle` of
  `explore_bets.jsonl`.
- **Hourly 24h sweep** (NEW launchd agent `com.polymath.sweep`, `StartInterval
  3600`): a small script running `explore --window-hours 24 --max-candidates 150`
  then `settle --ledger explore_bets.jsonl`. Dedup keeps steady-state cheap — only
  markets newly within 24h get researched each hour.

### 3.5 Measurement

- Extend `build_report`/`analyze` to group by the `strategy` field: a per-strategy
  scorecard (settled, win rate, total P&L, ROI) so strategies are judged
  independently. `analyze --ledger explore_bets.jsonl` prints one row per strategy.
- "Most consistent" = steady positive ROI across a meaningful settled sample, not
  a single lucky spike — read the per-strategy win rate and ROI together, and
  watch that a strategy's edge holds as its bet count grows.
- **Review ~2026-08-08:** rank strategies; if one clears a bar convincingly,
  discuss promoting *that strategy* for non-sport real money (separate decision).

## 4. Components & interfaces

| Unit | Responsibility | Interface |
|------|----------------|-----------|
| `STRATEGIES` + `strategies_matching(row)` | The strategy slate + matcher | list + pure fn → list[str] |
| `select_diverse(..., order_by=)` | Closing-soon ordering option | existing + new kwarg |
| `explore` command | Wide non-sport scan, score all strategies, log per match | writes explore ledger |
| `com.polymath.sweep` + sweep script | Hourly 24h-closer run | launchd glue |
| `build_report` per-strategy | strategy scorecards | grouped metrics |

## 5. Config changes (new fields)

- `explore_max_candidates: int = 400`
- `explore_categories: list[str] = ["politics", "economics", "geopolitics"]`
- (sweep budget passed as a CLI flag: `--max-candidates 150`)
- Strategy thresholds are defined in `signals/explore.py` `STRATEGIES`, not config.

## 6. Testing

- `strategies_matching`: table — a safe cheap conviction bet matches
  `safe-longshot` (and `value` if EV high enough) but not `control` (price too
  low); a high-conf in-band bet matches `control`+`conviction`; a 4-source bet
  fails `consensus` but a 5-source passes; low-EV fails `value`; weather/prop
  matches nothing. Boundary cases on each threshold.
- `select_diverse(order_by="end_date")`: buckets ordered by soonest end_date;
  default `"liquidity"` unchanged; round-robin/no-quota preserved.
- `explore` command (fake researcher + markets): a market matching two strategies
  logs two rows with correct `strategy` tags and `hours_to_close`; dedups against
  ledger; uses only `explore_categories`; never writes real/shadow ledgers.
- `build_report` per-strategy: independent metrics per strategy tag.
- Regression: `bet`/`notify`/real/shadow unchanged; real-money floor still 0.35;
  sports never enters the explore track.

## 7. Risks & honesty notes

- **Highest-risk experiment.** "Safe + well-paying + cheap" is also what a
  confident misread looks like. The conviction gates, the `max_edge` misread
  guard, and paper-only isolation are the safety net. At review, judge by
  *settled outcomes*, and beware a strategy that looks great on a handful of bets.
- **Multiple strategies over the same markets share outcomes** — their results are
  correlated, not independent samples. Consistency must be read over many distinct
  markets, and a strategy's apparent edge can be one lucky cluster; require a
  healthy settled count before trusting any ranking.
- **Compute:** daily ~400 + hourly sweeps is a lot of research calls;
  `max_candidates` caps each run and dedup makes the hourly steady-state cheap.
  Monitor runtime; dial back budget/cadence if heavy.
- **Isolation is load-bearing:** `notify`'s real path reads only `pilot.jsonl`;
  the explore track must never be wired into it. Coupling is a real-money
  decision, not a refactor.
- Weather/props stay excluded; sports stays out of this track entirely.
