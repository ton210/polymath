"""Strict 'confident bet' filter for real-money alerts.

The paper pilot bets anything with edge >= 0.05 in the price band. That pool
includes categories where the model is systematically miscalibrated — weather
(exact-temperature markets) and sports side-props (both-teams-to-score, exact
scorelines, halftime leaders). Those are fine as paper hypothesis-generation but
must never trigger a real-money alert. This filter keeps only genuine match/event
OUTCOME bets with a comfortable edge, decent model confidence, grounded research,
and enough liquidity to actually fill.
"""
from __future__ import annotations

import re

# Exact-temperature / weather markets: the model asserts "that precise temp won't
# happen" with 0.85-0.96 confidence across the whole category — one systematic
# misread, not many edges.
_WEATHER = re.compile(
    r"temperature|°\s*[cf]\b|degrees|celsius|fahrenheit|warmer|hottest|coldest|"
    r"rainfall|snow|precipitation",
    re.I)

# Sports side-props (not the match outcome) plus crypto up/down noise.
_PROP_WORDS = re.compile(
    r"both teams to score|\bbtts\b|halftime|half-time|at half|leading at half|"
    r"to score first|exact score|correct score|clean sheet|over/under|\bo/u\b|"
    r"handicap|spread|total goals|corners|booking|\bcards\b|anytime|first goal|"
    r"up or down|to win \d",
    re.I)

# A bare scoreline like "2-0" (not a date: single digits, no adjacent digit).
_SCORELINE = re.compile(r"(?<!\d)\d\s*-\s*\d(?!\d)")


def is_prop_or_weather(question: str) -> bool:
    q = question or ""
    return bool(_WEATHER.search(q) or _PROP_WORDS.search(q) or _SCORELINE.search(q))


def is_confident(row: dict, *, min_edge: float = 0.08, min_confidence: float = 0.6,
                 min_liquidity: float = 3000.0) -> bool:
    """True only for a genuine outcome bet that clears every strict gate."""
    if is_prop_or_weather(row.get("question") or ""):
        return False
    if (row.get("edge") or 0.0) < min_edge:
        return False
    if (row.get("confidence") or 0.0) < min_confidence:
        return False
    if not (row.get("signals") or {}).get("grounded"):
        return False
    if (row.get("liquidity") or 0.0) < min_liquidity:
        return False
    return True
