# Multi-Category Bet Expansion with Real/Shadow Split

**Date:** 2026-07-09
**Status:** Design approved, pending spec review

## 1. Overview

Today the directional pilot and its real-money `betit` alerts are effectively
**all sports**. Not by choice — the bet fetch is bounded to markets resolving
within ~4 days (`bet_window_hours=96`), and the only categories with many liquid
markets resolving that fast are sports, crypto up/down, and weather. Candidate
selection then takes the **top 40 by liquidity**, which sports always wins.

This change **expands the pilot into other categories** (politics, economics,
geopolitics) to (a) chase better edge — grounded research plausibly beats an
efficient sports market less than it beats a news-driven political/econ market —
(b) diversify, and (c) raise volume. Crucially, it does this **without risking
real money on unproven categories**: real bets stay on **sports** (the category
that is currently profitable), while the new categories run as **paper "shadow"
bets** for a ~30-day learning window. After that window their per-category paper
scorecard decides whether any category earns promotion to real alerts.

This is a **learning instrument**, not a strategy change to the money at risk.

## 2. Goals & non-goals

**Goals**
- Surface genuine outcome bets across sports, politics, economics, geopolitics —
  not just whichever category is most liquid.
- Keep real-money alerts restricted to **sports** until a category proves edge.
- Track new-category "would-have-been" confident bets as **paper** at the same
  suggested stakes, settled, so their edge is measurable apples-to-apples vs the
  real sports track.
- A daily low-priority "paper watch" ping so the user can eyeball shadow quality
  while learning; the high-priority buzz stays reserved for real, actionable bets.

**Non-goals**
- No real money on non-sports categories in this phase (explicit deferral).
- No per-category quotas/caps (user decision — collect broadly for learning).
- No change to the confident bar's exclusions (weather + props stay out
  everywhere).
- No wallet / order placement (unchanged: detect and record only).

## 3. Design

### 3.1 Wider, category-aware selection

- **Window:** `bet_window_hours` 96 → **720 (30 days)**. Sports still resolve fast;
  near-term politics/econ/geopolitics now enter the pool.
- **Classifier:** new `classify_category(question, slug) -> str` in a new module
  `signals/categories.py` (keeps `confident.py` focused). Keyword/regex based,
  returning one of: `sports, politics, economics, geopolitics, crypto, culture,
  weather, other`. Heuristic but self-contained — Gamma exposes no reliable
  market-level category (its tags are thousands of hyper-granular entities and
  `tag_slug` filtering was observed returning unrelated markets), so we classify
  from text rather than depend on the API.
- **Selection:** replace pure top-N-by-liquidity with **round-robin across
  categories** up to a total research budget (`max_candidates` ~80). Within each
  category, order by liquidity. Round-robin guarantees every category is
  represented; **no per-category cap** — a category with more supply keeps getting
  slots after thinner ones exhaust. The only ceiling is total research volume
  (~80 markets/day ≈ ~25 min background run), not any category quota.

### 3.2 Log everything qualifying

The paper pilot currently keeps only `bets_per_day=8` via `diversify()`. During
the learning phase that would discard most new-category data. **`bet` will bypass the
`diversify()` cap and log all qualifying bets** (edge ≥ `min_edge`, in price band)
to the pilot ledger for this phase.

### 3.3 Real vs shadow split (in `notify`)

`notify` already selects confident-bar bets from the day's logged bets. Add a
**category gate** using `classify_category` on each row:

- **Sports + confident → REAL** (unchanged behavior, now gated): high-priority
  `betit` push with suggested $ stake; appended to `real_bets.jsonl`.
- **Politics / Economics / Geopolitics + confident → SHADOW**: appended to
  `shadow_bets.jsonl` at the same `suggest_stake` value; **paper only, no real
  alert**.
- Categories outside the target set (crypto, culture, other) and weather/props:
  excluded from both tracks (weather/props already excluded by `is_confident`).

The set of real categories is config: `real_categories = ["sports"]`. Promotion =
adding a category to this list.

### 3.4 Notifications

- **Real sports alert** — high priority (buzzes), as today.
- **Daily "paper watch" ping** — low priority, `Tags: clipboard`, listing the
  day's shadow bets each clearly marked `PAPER — not a real bet` with market,
  side, price, edge, EV, and the paper stake. Sent whenever there is ≥1 shadow
  bet.
- **Heartbeat** — the existing "sitting out" ping still fires on days with no real
  sports bet; it should mention shadow count (e.g. "No real bet today; 3 paper
  bets logged for learning"). Net: at most one high-priority (real) + one
  low-priority (paper/heartbeat) push per day.

Dedup: both real and shadow tracks share the existing `notified.json` state keyed
by `condition_id`, so any market alerts/logs once.

### 3.5 Settlement & measurement

- `run_daily.sh` runs `settle` on **pilot + real + shadow** ledgers.
- `polymath analyze --ledger shadow_bets.jsonl` gives the paper scorecard; extend
  or rely on per-category breakdown so each learning category can be judged
  independently.
- **Review at ~30 days (≈2026-08-08):** if a category shows edge over a
  meaningful settled sample, add it to `real_categories`.

## 4. Components & interfaces

| Unit | Responsibility | Interface |
|------|----------------|-----------|
| `classify_category(question, slug)` | Bucket a market by text | pure fn → category str |
| category-aware `select_near_term` (or new selector) | Round-robin candidate pick across categories up to budget | markets → candidates |
| `bet` command | Wider window, log all qualifying | writes pilot ledger |
| `notify` command | Confident split real vs shadow, two pings | writes real+shadow ledgers, ntfy |
| `run_daily.sh` | Settle 3 ledgers, bet, notify | cron glue |

## 5. Config changes

- `bet_window_hours`: 96 → 720
- `max_candidates`: 40 → ~80
- new `real_categories`: `["sports"]`
- new `target_categories`: `["sports","politics","economics","geopolitics"]`
- learning-phase: `bet` bypasses the `diversify()` cap, logs all qualifying bets

## 6. Testing

- `classify_category`: table of representative questions per category, incl.
  tricky ones (dates not mis-bucketed, "Both Teams to Score" = sports-prop still
  excluded by confident bar, econ "Fed"/"CPI", geopolitics "ceasefire").
- Round-robin selector: given a mixed pool, every category with supply appears;
  no category cap; respects total budget; deterministic ordering.
- `notify` split: a sports confident row → real ledger + high-pri path; a politics
  confident row → shadow ledger, no real alert; shadow ping content; dedup across
  both tracks; heartbeat mentions shadow count.
- Regression: existing sports-only behavior unchanged when only sports present.

## 7. Risks & honesty notes

- **Keyword classifier is heuristic** — some markets land in `other` or are
  mis-bucketed. Acceptable for a learning phase; log misclassifications when
  spotted and refine.
- **New-category resolution can be subjective** (geopolitics especially) — the
  model may misread resolution rules. This is exactly why these are **paper**
  first. Keep the honesty bar high in review; trust market price over the model on
  thin/ambiguous markets.
- **Runtime** grows with `max_candidates`; ~80/day is the budget. If the daily job
  gets too slow, lower the budget rather than reintroduce quotas.
- **Capital note (future):** promoting a 30-day-horizon category to real ties up
  capital for weeks; revisit sizing/exposure caps at promotion time, not now.
