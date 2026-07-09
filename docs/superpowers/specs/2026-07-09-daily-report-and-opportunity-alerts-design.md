# Daily Report + Real-Time Opportunity Alerts

**Date:** 2026-07-09
**Status:** Design approved, pending spec review

## 1. Overview

Two distinct phone notifications, both via ntfy topic `betit`:

1. **Daily report** — one guaranteed buzz per day (the 1pm run) summarizing the
   real-money sports picture: bets to take today, running P&L, yesterday's
   results, open positions, and a one-line paper-experiment status.
2. **Opportunity alert** — a separate buzz whenever a genuinely good sports bet
   appears, checked **every 8 hours** and de-duped so each opportunity buzzes
   once.

Today the pilot only pushes per-bet alerts + a "sitting out" heartbeat, once a
day. This adds the daily digest, moves opportunity detection to a 3×/day cadence,
and retires the heartbeat (the daily report is now the "you're covered" signal).

Real-money isolation and the paper `explore` track are unchanged.

## 2. Goals & non-goals

**Goals**
- A daily digest push from real-money ledger data (no new research needed for it).
- Opportunity detection every 8 hours, each new confident sports bet buzzed once.
- A `settled_at` timestamp so the report can show "what settled since yesterday."
- Retire the heartbeat; the report replaces it.

**Non-goals**
- No change to which bets qualify (the confident bar / real-money floor are as-is).
- No real money on non-sport / longshots (unchanged).
- No email/Slack (headless cron can't use them); ntfy only.
- Delivery stays a push; no web dashboard.

## 3. Design

### 3.1 `settled_at` timestamp

`settle` (signals/cli.py) currently transitions open bets to won/lost via
`score_bet` and rewrites the ledger. Add: when a row newly transitions from
`open` to `won`/`lost`, stamp `settled_at` = now (ISO). Rows already settled keep
their existing `settled_at`. This is the only field added; existing behavior
otherwise unchanged. Powers the report's "yesterday" section.

### 3.2 `daily_report` formatter (pure, testable)

New `daily_report(real_rows, explore_rows, now) -> tuple[str, str]` in
`signals/report.py` returns `(title, body)`:

- **Take today:** real_rows with `timestamp` date == today's date and
  `status=="open"` — the newly-recommended bets. Each line: question, side @
  price, edge, EV, `bet $stake`, and the Polymarket URL (`_pm_url`). Empty →
  "No new bets today."
- **Real P&L:** over settled real_rows — `net` P&L, `staked`, `ROI %`, `W–L`.
- **Yesterday:** real_rows with `settled_at` within the last 24h — each won/lost
  with pnl, plus the net. Empty → "nothing settled".
- **Open:** all `status=="open"` real_rows — count + short question list.
- **Explore:** from `build_report_by_strategy(explore_rows,
  min_settled=...)` — the leading *rankable* strategy (highest ROI with
  `rankable=True`), else "gathering data (no strategy ≥N settled yet)".

Title: ASCII, e.g. `Polymath daily - 2 bets to take` (count of take-today). Body
is UTF-8 (emoji section markers allowed). Priority: `high` when take-today is
non-empty, else `low`.

### 3.3 `report` command

`polymath report` (signals/cli.py):
- Options: `--topic` (default `betit`), `--real-ledger`, `--explore-ledger`,
  `--min-settled` (default `cfg.explore_min_settled_to_rank`), `--dry-run`.
- Reads the real + explore ledgers, filters to `module=="news_directional"`,
  calls `daily_report`, and (unless `--dry-run`) pushes to ntfy with the computed
  title/priority (ASCII title; `Tags: bar_chart`).
- Reads only; never writes a ledger or triggers a bet. Prints the title it sent.

### 3.4 Retire the heartbeat

`notify` already has `always: bool = typer.Option(True)`. All scheduled `notify`
invocations pass `--no-always`, so the "sitting out" heartbeat never fires. The
report is the daily coverage signal. No code change to `notify` itself — only the
wiring flags.

### 3.5 Cadence / wiring

- **Opportunity engine — `com.polymath.sweep`, `StartInterval` 3600 → `28800`
  (8h):** `run_sweep.sh` becomes: `settle` (pilot, real, shadow) → `bet` →
  `notify --no-always ... --real-ledger ... --shadow-ledger ...` → `explore` →
  `settle` explore. `bet` dedups against pilot.jsonl and `notify` dedups against
  `notified.json`, so each opportunity is buzzed once and only newly-listed
  markets are researched each run. Stays fail-loud (`set -euo pipefail`).
- **Daily report — `com.polymath.pilot`, 1pm:** `run_daily.sh` keeps its full run
  (settle/bet/notify --no-always/explore) as a safety net and adds a final
  `report` step → the daily digest buzz. Its `notify` also uses `--no-always`.

Both jobs settle and detect; dedup makes the overlap safe. Net user experience:
one report buzz/day at 1pm, plus an opportunity buzz within ~8h of a good bet.

## 4. Components & interfaces

| Unit | Responsibility | Interface |
|------|----------------|-----------|
| `settle` (+settled_at) | stamp resolution time | writes `settled_at` on new won/lost |
| `daily_report(real_rows, explore_rows, now)` | format the digest | pure fn → (title, body) |
| `report` command | read ledgers, push digest | ntfy push, read-only |
| `run_sweep.sh` @ 8h | opportunity engine | settle+bet+notify+explore |
| `run_daily.sh` @ 1pm | daily report (+safety full run) | adds `report` |

## 5. Config / no new fields

No new config fields required. `--min-settled` defaults to the existing
`explore_min_settled_to_rank`. Cadence lives in the plist (`StartInterval`).

## 6. Testing

- `settle` settled_at: a bet transitioning open→won gets a `settled_at`; an
  already-settled row is not re-stamped; an unresolved row gets none.
- `daily_report`: take-today lists only today's open real rows with URL/stake;
  P&L/ROI/W-L correct over settled; yesterday lists only rows with `settled_at`
  in the last 24h; open lists all open; explore line shows leading rankable
  strategy or the "gathering" fallback; title priority is high iff take-today
  non-empty; title is ASCII.
- `report` command (fake ledgers, monkeypatched httpx): pushes the right
  title/body; `--dry-run` pushes nothing; writes no ledger.
- Regression: `notify --no-always` sends no heartbeat when nothing qualifies;
  real/shadow/explore isolation unchanged.

## 7. Risks & honesty notes

- **The report is data-driven, not judgment.** "Take today" = the confident-bar
  sports bets (the same ones the opportunity alert fires on). It reflects the
  filter, not a fresh human read; when we're in a session I still sanity-check
  thin/obscure markets. The report should not be mistaken for me personally
  vetting each bet.
- **8-hour polling means up to ~8h latency** on a new opportunity — a fast price
  move could be gone by the time we check. That's the accepted compute trade-off.
- **`settled_at` is set going forward only** — bets already settled before this
  ships won't have it, so early "yesterday" sections may undercount until the
  ledger turns over. Acceptable.
- **Isolation still load-bearing:** `report` is read-only and the engine's
  real/paper split is unchanged; nothing here routes paper into real money.
