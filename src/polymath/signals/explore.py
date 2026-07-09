"""Named betting strategies scored against one researched bet row.

Research is the expensive step, so each market is researched once and its single
estimate is scored against every strategy here; each matching strategy logs its
own paper bet. Thresholds live here (not config) so the whole slate reads at once.
Props/weather are excluded up front — the cheap-longshot test is on real match
outcomes, not exact-score props.
"""
from __future__ import annotations

from polymath.signals.confident import is_prop_or_weather

# Each strategy: name + gates. Missing gate = not enforced (0 / False).
STRATEGIES: list[dict] = [
    {"name": "control",       "min_price": 0.35, "max_price": 0.90, "min_conf": 0.60, "min_sources": 0, "grounded": False, "min_ev": 0.0},
    {"name": "conviction",    "min_price": 0.35, "max_price": 0.90, "min_conf": 0.80, "min_sources": 3, "grounded": True,  "min_ev": 0.0},
    {"name": "value",         "min_price": 0.10, "max_price": 0.90, "min_conf": 0.70, "min_sources": 0, "grounded": False, "min_ev": 0.25},
    {"name": "safe-longshot", "min_price": 0.10, "max_price": 0.35, "min_conf": 0.75, "min_sources": 3, "grounded": True,  "min_ev": 0.15},
    {"name": "consensus",     "min_price": 0.35, "max_price": 0.90, "min_conf": 0.70, "min_sources": 5, "grounded": True,  "min_ev": 0.0},
]


def strategies_matching(row: dict) -> list[str]:
    """Names of every strategy this built bet row satisfies (can be several)."""
    if is_prop_or_weather(row.get("question", "") or ""):
        return []
    p = row.get("entry_price") or 0.0
    conf = row.get("confidence") or 0.0
    edge = row.get("edge") or 0.0
    sig = row.get("signals") or {}
    grounded = bool(sig.get("grounded"))
    sources = sig.get("source_count") or 0
    ev = (edge / p) if p else 0.0
    out = []
    for s in STRATEGIES:
        if not (s["min_price"] <= p <= s["max_price"]):
            continue
        if conf < s["min_conf"] or sources < s["min_sources"] or ev < s["min_ev"]:
            continue
        if s["grounded"] and not grounded:
            continue
        out.append(s["name"])
    return out
