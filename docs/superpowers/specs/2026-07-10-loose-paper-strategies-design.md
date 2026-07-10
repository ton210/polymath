# Loose Paper Strategies (dry-run only)

**Date:** 2026-07-10
**Status:** Design approved, pending spec review

## 1. Overview

The `explore` paper track currently tests 5 strict strategies on sports markets and
**discards props entirely** (`is_prop_or_weather`) while gating on confidence 0.6–0.8.
Today's live scan showed the model is producing lots of prop bets (exact-score,
BTTS, halftime) at confidence 0.4–0.55 that we throw away without ever learning
whether they'd have paid.

This adds a set of **graduated "loose" strategies** to the same paper track so we
can measure — as dry-run only — whether the model has any edge on the bet types
we currently exclude. It relaxes all four dimensions the user asked for (props,
confidence, edge/EV floor, price band), split into three strategies so `analyze`
shows *which* loosening pays and where the model falls apart.

Purely additive paper. Real money, the `notify` confident bar, and the 5 strict
strategies are unchanged and untouched.

## 2. Goals & non-goals

**Goals**
- Log (as paper) the looser bet types currently discarded, tagged by strategy.
- Graduate the loosening so the per-strategy scorecard isolates which relaxation
  helps: low-confidence match bets, props, or "anything with an edge".
- Keep the one guard that blocks garbage: the `max_edge` (0.25) misread cap.
- Zero new research cost (the props are already researched; we just stop
  discarding them).

**Non-goals**
- No real money on any of this (dry-run only, `explore_bets.jsonl`).
- No change to `notify`/real path, the confident bar, or the 5 strict strategies'
  effective behavior.
- No new schedule — `explore` already runs in the 8h engine + daily job.

## 3. Design

### 3.1 Per-strategy prop handling + min_edge

Each entry in `STRATEGIES` (signals/explore.py) gains two fields:
- `allow_props: bool` (default `False`) — when `False`, a market flagged by
  `is_prop_or_weather` is excluded *for that strategy*; when `True`, props are
  allowed. (Within the sports-only explore feed, `is_prop_or_weather` effectively
  gates sports props; weather markets don't appear in the sports category.)
- `min_edge: float` — the per-strategy edge floor (previously enforced globally by
  `build_bet`; now per-strategy so loose can go lower without changing strict).

`strategies_matching` is restructured: the prop check moves from a **global early
return** to **per-strategy** (`if prop and not s["allow_props"]: continue`), and
each strategy enforces its own `min_edge`. All existing gates (price band, conf,
sources, grounded, EV) stay.

### 3.2 The strategy slate

Existing 5 strict strategies keep their exact current behavior via explicit
`allow_props=False, min_edge=0.05`:

| Strategy | props | price | min_edge | conf | src | grounded | min_ev |
|----------|-------|-------|----------|------|-----|----------|--------|
| control | no | 0.35–0.90 | 0.05 | 0.60 | 0 | no | 0.0 |
| conviction | no | 0.35–0.90 | 0.05 | 0.80 | 3 | yes | 0.0 |
| value | no | 0.10–0.90 | 0.05 | 0.70 | 0 | no | 0.25 |
| safe-longshot | no | 0.10–0.35 | 0.05 | 0.75 | 3 | yes | 0.15 |
| consensus | no | 0.35–0.90 | 0.05 | 0.70 | 5 | yes | 0.0 |

Three new **loose** strategies:

| Strategy | props | price | min_edge | conf | src | grounded | min_ev |
|----------|-------|-------|----------|------|-----|----------|--------|
| `loose-conf` | no | 0.10–0.90 | 0.05 | 0.40 | 0 | no | 0.05 |
| `loose-props` | **yes** | 0.10–0.90 | 0.05 | 0.50 | 0 | no | 0.10 |
| `loose-all` | **yes** | 0.05–0.95 | 0.03 | 0.00 | 0 | no | 0.00 |

- `loose-conf`: low-confidence *match* bets (no props) — do the model's unsure
  non-prop calls pay?
- `loose-props`: props allowed at moderate confidence — can it pick props at all?
- `loose-all`: the kitchen sink — any edge ≥ 0.03, any confidence, widest price.

### 3.3 Wider build band

The `explore` command's `build_bet(...)` call widens to `min_edge=0.03,
min_price=0.05, max_price=0.95` (from `min_edge=cfg.min_edge`, `0.10`, `0.90`) so
the wide-price / low-edge loose bets are built. `max_edge` stays `cfg.max_edge`
(0.25) — the misread guard is retained in loose mode. Strict strategies re-gate
their own narrower bands and `min_edge=0.05`, so their results are unchanged.

### 3.4 Tracking & isolation

- Loose bets log to `explore_bets.jsonl` like every explore bet, tagged with the
  strategy name; `analyze --ledger explore_bets.jsonl` already breaks down
  per-strategy with the ≥30-distinct-settled rank gate. No analyze change needed.
- **Isolation unchanged:** `explore` writes only its ledger; `notify`'s real path
  reads `pilot.jsonl` and applies `is_confident` (which still excludes props and
  requires conf ≥ 0.6) — so no loose/prop bet can ever reach real money.

## 4. Components & interfaces

| Unit | Responsibility | Interface |
|------|----------------|-----------|
| `STRATEGIES` (+`allow_props`,`min_edge`) | strategy slate incl. 3 loose | list of dicts |
| `strategies_matching(row)` | per-strategy prop + min_edge gating | pure fn → list[str] |
| `explore` command build call | widen band to admit loose bets | `build_bet(min_edge=0.03, min_price=0.05, max_price=0.95)` |

## 5. Config / no new fields

No new config. Strategy thresholds stay in `signals/explore.py` `STRATEGIES`.

## 6. Testing

- `strategies_matching`: a prop row matches `loose-props`/`loose-all` but NOT any
  strict strategy nor `loose-conf`; a conf-0.45 non-prop match bet matches
  `loose-conf` (and `loose-all`) but not `control`/`conviction`; a 0.03-edge bet
  matches only `loose-all`; a 0.92-price bet matches only `loose-all`. Strict
  strategies' behavior is unchanged (existing tests still pass; a prop still
  matches none of the strict five).
- Regression: the existing `test_explore.py` cases still pass (strict strategies
  keep `allow_props=False`, `min_edge=0.05`).
- `explore` command: with the wider band, a prop candidate now produces
  `loose-props`/`loose-all` rows; a strict-only market still logs strict tags;
  isolation (no real/shadow/pilot writes) still holds.

## 7. Risks & honesty notes

- **This is the loosest net yet — expect a lot of noise.** Props and
  low-confidence bets are exactly where the model is weakest; many loose strategies
  will likely lose. That's the point: measure it as paper. Judge by *settled*
  outcomes past the ≥30 gate, and beware a loose strategy looking good on a small
  lucky cluster.
- **The `max_edge` 0.25 guard is the only thing standing between "loose" and
  logging obvious misreads** (the weather-market failure mode). It stays.
- **Isolation is still load-bearing:** none of this touches the real-money path;
  the confident bar still excludes props and low confidence.
- **`loose-all` will dominate row volume** — it logs nearly everything. Its
  scorecard is the baseline "does the model beat random on sports at all" check.
