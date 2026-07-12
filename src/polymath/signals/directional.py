from __future__ import annotations

from datetime import datetime

from polymath.model import Market
from polymath.signals.calibrate import Calibrator
from polymath.signals.estimate import Estimate


def _effective(price: float, fee_bps: float, slippage: float) -> float:
    """Executable cost of a share: market price plus proportional fee and slippage."""
    return price * (1.0 + fee_bps / 10_000.0) + slippage


def build_bet(market: Market, estimate: Estimate, *, min_edge: float, stake: float,
              profile: str, timestamp: datetime, max_edge: float = 1.0,
              min_price: float = 0.0, max_price: float = 1.0,
              calibrator: Calibrator | None = None,
              yes_ask: float | None = None, no_ask: float | None = None,
              fee_bps: float = 0.0, slippage: float = 0.0) -> dict | None:
    """Return a ledger row for a directional bet, or None if no qualifying edge.

    Bets the side whose calibrated probability most exceeds what it costs to buy.
    entry_price is the executable, cost-inclusive price of the chosen side; our_prob
    is our calibrated probability for that same side; edge is the NET edge after costs.

    ``calibrator`` corrects the raw model probability before edge/side selection, so a
    documented miscalibration (e.g. overvaluing cheap Yes) stops inflating edges and
    stakes. With no calibrator the raw probability is used unchanged.

    ``yes_ask``/``no_ask`` are executable best-ask prices; when absent, the Gamma mid
    is used (``yes_price`` for Yes, ``1-yes_price`` for No), preserving prior behavior.
    ``fee_bps`` and ``slippage`` add realistic buy-side costs to each price. With the
    defaults (no calibrator, no asks, zero costs) this reduces exactly to the old
    model-vs-mid logic.

    Edges above ``max_edge`` (measured on the raw model-vs-mid disagreement) are skipped
    as probable resolution-rule misreads. Bets whose CHOSEN-side price is outside
    ``[min_price, max_price]`` are skipped as poorly-calibrated longshots; the band gates
    the executable price of the side we actually buy.
    """
    if market.yes_price is None:
        return None
    yes_price = market.yes_price
    prob = calibrator.calibrate(estimate.prob) if calibrator is not None else estimate.prob

    # Executable, cost-inclusive price for each side (fall back to the mid).
    yes_exec = yes_ask if yes_ask is not None else yes_price
    no_exec = no_ask if no_ask is not None else round(1.0 - yes_price, 6)
    yes_cost = _effective(yes_exec, fee_bps, slippage)
    no_cost = _effective(no_exec, fee_bps, slippage)

    net_yes = prob - yes_cost
    net_no = (1.0 - prob) - no_cost

    # Misread guard uses the raw model-vs-mid disagreement, independent of costs.
    if abs(prob - yes_price) > max_edge:
        return None

    if net_yes >= net_no:
        side, entry_price, our_prob, edge = "Yes", round(yes_exec, 6), round(prob, 6), net_yes
    else:
        side = "No"
        entry_price = round(no_exec, 6)
        our_prob = round(1.0 - prob, 6)
        edge = net_no
    if edge < min_edge:
        return None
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
        "raw_prob": round(estimate.prob, 6),    # pre-calibration, for auditing
        "slug": market.slug,
        "event_slug": market.event_slug,        # for the Polymarket bet URL
        "liquidity": market.liquidity,          # for the confident-alert filter
        "edge": round(edge, 6),
        "confidence": estimate.confidence,
        "rationale": estimate.rationale,        # the model's reasoning, for auditing
        "signals": dict(estimate.signals),      # includes grounded, tool_turns, sources
        "stake": stake,
        "status": "open",
        "realized_pnl": None,
    }
