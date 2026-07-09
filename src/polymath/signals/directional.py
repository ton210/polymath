from __future__ import annotations

from datetime import datetime

from polymath.model import Market
from polymath.signals.estimate import Estimate


def build_bet(market: Market, estimate: Estimate, *, min_edge: float, stake: float,
              profile: str, timestamp: datetime, max_edge: float = 1.0,
              min_price: float = 0.0, max_price: float = 1.0) -> dict | None:
    """Return a ledger row for a directional bet, or None if no qualifying edge.

    Bets YES when our prob exceeds the YES price, else NO. entry_price is the price
    of the chosen side; our_prob is our probability for that same side.

    Edges above ``max_edge`` are skipped: on a liquid market a 25+ point disagreement
    almost always means the model misread the resolution rule, not a real opportunity
    (e.g. estimating 0.97 on a market priced 0.04).

    Bets whose CHOSEN-side price is outside ``[min_price, max_price]`` are skipped: at
    extreme prices a small edge is a several-multiple relative call where the model
    is poorly calibrated and a flat stake is a high-variance lottery ticket. The band
    gates the side we actually buy — a NO bet at 0.12 is just as much a longshot as a
    YES bet at 0.12, so gating only the YES price would let cheap NO longshots through.
    """
    if market.yes_price is None:
        return None
    yes_price = market.yes_price
    edge_yes = estimate.prob - yes_price
    magnitude = abs(edge_yes)
    if magnitude < min_edge or magnitude > max_edge:
        return None
    if edge_yes > 0:
        side, entry_price, our_prob = "Yes", yes_price, estimate.prob
    else:
        # round to shed float noise (1.0 - 0.80 == 0.19999...) before it reaches PnL
        side = "No"
        entry_price = round(1.0 - yes_price, 6)
        our_prob = round(1.0 - estimate.prob, 6)
    if entry_price < min_price or entry_price > max_price:
        return None
    return {
        "timestamp": timestamp.isoformat(),
        "module": "news_directional",
        "profile": profile,
        "condition_id": market.condition_id,
        "gamma_id": market.gamma_id,
        "question": market.question,
        "category": estimate.category,
        "side": side,
        "entry_price": entry_price,
        "our_prob": our_prob,
        "market_prob": entry_price,
        "slug": market.slug,
        "event_slug": market.event_slug,        # for the Polymarket bet URL
        "liquidity": market.liquidity,          # for the confident-alert filter
        "edge": magnitude,
        "confidence": estimate.confidence,
        "rationale": estimate.rationale,        # the model's reasoning, for auditing
        "signals": dict(estimate.signals),      # includes grounded, tool_turns, sources
        "stake": stake,
        "status": "open",
        "realized_pnl": None,
    }
