from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone

import httpx
import typer
from rich.console import Console
from rich.table import Table

from polymath.clients.gamma import GammaClient
from polymath.config import Config, default_config, load_config
from polymath.ledger import Ledger
from polymath.signals.analyze import build_report, build_report_by_strategy
from polymath.signals.explore import strategies_matching
from polymath.signals.confident import is_confident, suggest_stake
from polymath.signals.calibrate import fit_calibrator
from polymath.signals.directional import build_bet
from polymath.signals.categories import classify_category
from polymath.signals.nearterm import select_diverse
from polymath.signals.research import ClaudeCliResearcher, research_all
from polymath.signals.resolution import winner_from_raw
from polymath.signals.settle import score_bet
from polymath.signals.report import daily_report

app = typer.Typer(add_completion=False, help="News-signal directional pilot")
console = Console()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _make_researcher(cfg: Config):
    return ClaudeCliResearcher(cli_path=cfg.claude_cli_path, model=cfg.research_model)


def _cfg(config_path: str | None, profile: str) -> Config:
    base = load_config(config_path) if config_path else default_config()
    return base.effective(profile)


@app.command()
def bet(profile: str = typer.Option("default"), ledger: str = typer.Option(None),
        min_edge: float = typer.Option(None), config: str = typer.Option(None)):
    cfg = _cfg(config, profile)
    edge = min_edge if min_edge is not None else cfg.min_edge
    led = Ledger(ledger or cfg.ledger_path)
    researcher = _make_researcher(cfg)

    ledger_rows = led.read_all()
    # Correct the model's probability using this ledger's own settled history, so a
    # documented miscalibration stops inflating edges/stakes. Identity until enough
    # settled bets accrue (see fit_calibrator's min_samples).
    calibrator = fit_calibrator(
        [r for r in ledger_rows if r.get("module") == "news_directional"])

    # Don't re-bet a market we've already bet on an earlier day: a market resolving
    # within the window reappears in the candidate pool until it resolves.
    already_bet = {r.get("condition_id") for r in ledger_rows
                   if r.get("module") == "news_directional"}

    now = _now()
    horizon = now + timedelta(hours=cfg.bet_window_hours)
    iso = "%Y-%m-%dT%H:%M:%SZ"

    async def _markets():
        async with GammaClient(cfg.gamma_base) as g:
            return await g.fetch_active_markets(
                min_liquidity=cfg.bet_min_liquidity, min_volume=0,
                end_date_min=now.strftime(iso), end_date_max=horizon.strftime(iso))

    markets = asyncio.run(_markets())
    candidates = select_diverse(
        markets, now, window_hours=cfg.bet_window_hours,
        min_liquidity=cfg.bet_min_liquidity, max_candidates=cfg.max_candidates,
        categories=cfg.target_categories, classify=classify_category,
        max_per_event=cfg.max_per_event)
    candidates = [m for m in candidates if m.condition_id not in already_bet]

    rows = []
    for m, est, exc in research_all(researcher, candidates,
                                     max_workers=cfg.research_concurrency):
        if exc is not None:   # research failures skip one market, never abort
            console.print(f"[yellow]skip {m.condition_id}: {exc}[/yellow]")
            continue
        row = build_bet(m, est, min_edge=edge, max_edge=cfg.max_edge,
                        min_price=cfg.min_price, max_price=cfg.max_price,
                        stake=cfg.bet_stake, profile=profile, timestamp=_now(),
                        calibrator=calibrator, fee_bps=cfg.fee_bps,
                        slippage=cfg.assumed_slippage)
        if row:
            rows.append(row)

    for row in rows:
        led.append(row)
    console.print(f"[green]logged {len(rows)} bets (from {len(candidates)} "
                  f"candidates) to {led.path}[/green]")


@app.command()
def settle(profile: str = typer.Option("default"), ledger: str = typer.Option(None),
           config: str = typer.Option(None)):
    cfg = _cfg(config, profile)
    led = Ledger(ledger or cfg.ledger_path)
    rows = led.read_all()
    directional = [r for r in rows if r.get("module") == "news_directional"]
    open_ids = [r["gamma_id"] for r in directional
                if r.get("status") == "open" and r.get("gamma_id")]

    async def _resolve_all(ids: list[str]) -> dict:
        uniq = [i for i in dict.fromkeys(ids)]   # de-dup, preserve order
        async with GammaClient(cfg.gamma_base) as g:
            raws = await asyncio.gather(*(g.fetch_market_raw(i) for i in uniq))
        return dict(zip(uniq, raws))

    resolved = asyncio.run(_resolve_all(open_ids)) if open_ids else {}

    settled = 0
    updated = []
    for r in rows:
        if r.get("module") == "news_directional" and r.get("status") == "open":
            raw = resolved.get(r.get("gamma_id"))
            winner = winner_from_raw(raw) if raw else None
            new = score_bet(r, winner)
            if new.get("status") != "open":
                settled += 1
                if not new.get("settled_at"):
                    new["settled_at"] = _now().isoformat()
            updated.append(new)
        else:
            updated.append(r)

    # Atomic write: serialize to a temp file in the same dir, then rename, so an
    # interrupted settle can never truncate the ledger (which holds arb rows too).
    tmp = led.path.with_name(led.path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in updated))
    os.replace(tmp, led.path)
    console.print(f"[green]settled {settled} of {len(directional)} directional bets[/green]")


@app.command()
def analyze(profile: str = typer.Option("default"), ledger: str = typer.Option(None),
            config: str = typer.Option(None)):
    cfg = _cfg(config, profile)
    led = Ledger(ledger or cfg.ledger_path)
    rows = [r for r in led.read_all() if r.get("module") == "news_directional"]
    rep = build_report(rows)

    t = Table(title="Directional pilot")
    for col in ("settled", "win rate", "total $", "ROI %"):
        t.add_column(col)
    t.add_row(str(rep["settled"]), f"{rep['win_rate'] * 100:.0f}%",
              f"{rep['total_pnl']:.2f}", f"{rep['roi'] * 100:.1f}")
    console.print(t)

    cal = Table(title="Calibration (predicted vs actual win rate)")
    for col in ("our prob", "n", "predicted", "actual"):
        cal.add_column(col)
    for b in rep["calibration"]:
        if b["n"]:
            cal.add_row(b["bucket"], str(b["n"]),
                        f"{b['predicted']:.2f}", f"{b['actual']:.2f}")
    console.print(cal)
    console.print("[dim]Note: a 7-day, 35-70 bet sample cannot prove edge; "
                  "treat as hypothesis generation.[/dim]")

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
    for m, est, exc in research_all(researcher, candidates,
                                     max_workers=cfg.research_concurrency):
        if exc is not None:
            console.print(f"[yellow]skip {m.condition_id}: {exc}[/yellow]")
            continue
        # Wide band so loose strategies see props/low-edge/wide-price bets; each
        # strategy re-gates its own band. max_edge (0.25) misread guard retained.
        row = build_bet(m, est, min_edge=0.03, max_edge=cfg.max_edge,
                        min_price=0.05, max_price=0.95, stake=cfg.bet_stake,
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


def _split_confident(rows, real_categories, shadow_categories, classify):
    real, shadow = [], []
    for r in rows:
        cat = classify(r.get("question", ""), r.get("slug", "") or "")
        if cat in real_categories:
            real.append(r)
        elif cat in shadow_categories:
            shadow.append(r)
    return real, shadow


def _pm_url(row: dict) -> str | None:
    """Polymarket event page URL for the bet, or None if we lack the event slug."""
    slug = row.get("event_slug")
    return f"https://polymarket.com/event/{slug}" if slug else None


def _format_shadow(rows):
    lines = []
    for r in rows:
        p = r.get("entry_price") or 0.0
        ev = (r["edge"] / p) if p else 0.0
        url = _pm_url(r)
        line = (f"PAPER - not a real bet\n{r.get('question', '?')}\n"
                f"  {r.get('side')} @ {p:.2f} | edge {r['edge']:+.3f} | "
                f"EV {ev:+.0%} | paper ${r.get('suggested_stake', 0):.0f}")
        if url:
            line += f"\n  {url}"
        lines.append(line)
    return f"{len(rows)} paper bet(s) logged for learning", "\n\n".join(lines)


def _format_alert(rows: list[dict]) -> tuple[str, str]:
    lines = []
    total = 0.0
    for r in rows:
        p = r.get("entry_price") or 0.0
        ev = (r["edge"] / p) if p else 0.0
        stake = r.get("suggested_stake") or 0.0
        total += stake
        url = _pm_url(r)
        line = (f"{r.get('question', '?')}\n"
                f"  {r.get('side')} @ {p:.2f} | edge {r['edge']:+.3f} | "
                f"EV {ev:+.0%} | conf {r.get('confidence')}\n"
                f"  \U0001f4b5 bet ${stake:.0f}")
        if url:
            line += f"\n  {url}"
        lines.append(line)
    n = len(rows)
    # ntfy Title header must be ASCII; the die emoji comes from the Tags header.
    title = f"{n} confident bet{'s' if n != 1 else ''} today (${total:.0f} total)"
    return title, "\n\n".join(lines)


@app.command()
def notify(topic: str = typer.Option("betit"), ledger: str = typer.Option(None),
           profile: str = typer.Option("default"), config: str = typer.Option(None),
           min_edge: float = typer.Option(0.08), min_confidence: float = typer.Option(0.6),
           min_liquidity: float = typer.Option(3000.0), since_hours: int = typer.Option(20),
           bankroll: float = typer.Option(726.0), real_ledger: str = typer.Option(None),
           shadow_ledger: str = typer.Option(None),
           real_categories: str = typer.Option("sports"),
           shadow_categories: str = typer.Option("politics,economics,geopolitics"),
           state: str = typer.Option(None), always: bool = typer.Option(True),
           dry_run: bool = typer.Option(False)):
    """Push a phone alert (ntfy) for genuine outcome bets that clear the strict bar.

    Reuses today's freshly-logged pilot bets (no extra research): keeps only rows
    from the last ``since_hours`` that pass ``is_confident``, sizes each with a
    fractional-Kelly stake off ``bankroll``, de-dups against a JSON ``state`` file
    so a multi-day market alerts once, and (if ``real_ledger`` is given) records the
    alerted bets there at the suggested stake so their real-world P&L can be settled.

    With ``always`` (default), a low-priority "sitting out" ping is sent on days when
    nothing clears, so a silent phone always means the job ran and found no bet.
    """
    cfg = _cfg(config, profile)
    led = Ledger(ledger or cfg.ledger_path)
    cutoff = _now() - timedelta(hours=since_hours)

    def _recent(r: dict) -> bool:
        ts = r.get("timestamp")
        if not ts:
            return False
        return datetime.fromisoformat(ts) >= cutoff

    fresh = [r for r in led.read_all()
             if r.get("module") == "news_directional" and _recent(r)
             and is_confident(r, min_edge=min_edge, min_confidence=min_confidence,
                              min_liquidity=min_liquidity)]

    seen: set[str] = set()
    if state and os.path.exists(state):
        seen = set(json.loads(open(state).read()))
    fresh = [r for r in fresh if r.get("condition_id") not in seen]

    for r in fresh:
        r["suggested_stake"] = suggest_stake(r.get("entry_price") or 0.0,
                                             r.get("edge") or 0.0, bankroll=bankroll)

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
