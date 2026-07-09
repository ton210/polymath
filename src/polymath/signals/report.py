"""Pure formatter for the daily ntfy digest, built from the real-bets and
explore ledgers. Read-only: it computes strings, never touches a ledger."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from polymath.signals.analyze import build_report_by_strategy


def _pm_url(row: dict) -> str | None:
    slug = row.get("event_slug")
    return f"https://polymarket.com/event/{slug}" if slug else None


def _parse(ts: str | None):
    try:
        dt = datetime.fromisoformat(ts) if ts else None
    except (TypeError, ValueError):
        return None
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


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
    wins = sum(1 for r in settled if r.get("status") == "won")
    losses = sum(1 for r in settled if r.get("status") == "lost")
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
        name, rep = max(rankable.items(), key=lambda kv: kv[1].get("roi", 0.0))
        lines.append(f"EXPLORE: leading '{name}' ROI {rep.get('roi', 0.0) * 100:+.1f}% "
                     f"({rep['distinct_settled']} settled)")
    else:
        lines.append(f"EXPLORE: gathering data (no strategy >={min_settled} settled yet)")

    n = len(take)
    title = f"Polymath daily - {n} bet{'s' if n != 1 else ''} to take"
    priority = "high" if take else "low"
    return title, "\n".join(lines), priority
