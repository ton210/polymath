from __future__ import annotations

from datetime import datetime, timedelta

from polymath.model import Market


def select_near_term(markets: list[Market], now: datetime, *, window_hours: int,
                     min_liquidity: float, max_candidates: int,
                     max_per_event: int = 2) -> list[Market]:
    """Markets resolving within the window that are tradeable, binary, priced, and
    liquid — capped to the most-liquid ``max_candidates``.

    At most ``max_per_event`` markets per event are kept, so one event's many
    sub-markets (e.g. a match's exact-score lines) can't crowd out distinct events
    and waste research calls on near-duplicates. Markets without an event_id are
    each treated as their own event.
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
    chosen: list[Market] = []
    for m in eligible:
        key = m.event_id or f"__solo__{m.condition_id}"
        if per_event.get(key, 0) >= max_per_event:
            continue
        per_event[key] = per_event.get(key, 0) + 1
        chosen.append(m)
        if len(chosen) >= max_candidates:
            break
    return chosen


def select_diverse(markets: list[Market], now: datetime, *, window_hours: int,
                   min_liquidity: float, max_candidates: int, categories: list[str],
                   classify, max_per_event: int = 2, order_by: str = "liquidity") -> list[Market]:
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
    if order_by == "end_date":
        eligible.sort(key=lambda m: m.end_date)   # soonest-closing first
    else:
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
