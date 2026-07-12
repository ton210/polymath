from datetime import datetime, timezone

from polymath.model import Token, Market
from polymath.signals.estimate import Estimate
from polymath.signals.directional import build_bet

TS = datetime(2026, 6, 16, 12, 0, tzinfo=timezone.utc)


def _m(cid="c1", yes_price=0.50):
    return Market(cid, f"Q{cid}", cid, [Token("y", "Yes"), Token("n", "No")],
                  neg_risk=False, neg_risk_market_id=None, accepting_orders=True,
                  end_date=None, liquidity=1.0, volume=1.0, gamma_id="42",
                  yes_price=yes_price)


def _est(prob, category="sports", rationale="r"):
    return Estimate(prob=prob, confidence=0.7, category=category,
                    signals={"source_count": 3}, rationale=rationale)


def test_bets_yes_when_estimate_above_price():
    row = build_bet(_m(yes_price=0.50), _est(0.70), min_edge=0.10,
                    stake=100.0, profile="default", timestamp=TS)
    assert row["side"] == "Yes"
    assert row["entry_price"] == 0.50
    assert round(row["edge"], 4) == 0.20
    assert row["our_prob"] == 0.70
    assert row["status"] == "open"
    assert row["stake"] == 100.0
    assert row["module"] == "news_directional"
    assert row["gamma_id"] == "42"
    assert row["signals"]["source_count"] == 3


def test_bets_no_when_estimate_below_price():
    row = build_bet(_m(yes_price=0.80), _est(0.55), min_edge=0.10,
                    stake=100.0, profile="default", timestamp=TS)
    assert row["side"] == "No"
    assert row["entry_price"] == 0.20
    assert round(row["our_prob"], 4) == 0.45
    assert round(row["edge"], 4) == 0.25


def test_returns_none_below_min_edge():
    assert build_bet(_m(yes_price=0.52), _est(0.55), min_edge=0.10,
                     stake=100.0, profile="default", timestamp=TS) is None


def test_returns_none_without_price():
    assert build_bet(_m(yes_price=None), _est(0.7), min_edge=0.10,
                     stake=100.0, profile="default", timestamp=TS) is None


def test_persists_rationale():
    row = build_bet(_m(yes_price=0.50), _est(0.70, rationale="home team favored"),
                    min_edge=0.10, stake=100.0, profile="default", timestamp=TS)
    assert row["rationale"] == "home team favored"


def test_skips_implausibly_large_edge_as_misread():
    # market priced 0.04, model says 0.97 -> edge 0.93: almost surely a misread.
    row = build_bet(_m(yes_price=0.04), _est(0.97), min_edge=0.05, max_edge=0.25,
                    stake=100.0, profile="default", timestamp=TS)
    assert row is None


def test_skips_extreme_price_longshots():
    # market at 4c with a small edge -> skipped (lottery ticket, poorly calibrated)
    assert build_bet(_m(yes_price=0.04), _est(0.12), min_edge=0.05, min_price=0.10,
                     max_price=0.90, stake=100.0, profile="default", timestamp=TS) is None
    # market at 96c -> also skipped
    assert build_bet(_m(yes_price=0.96), _est(0.88), min_edge=0.05, min_price=0.10,
                     max_price=0.90, stake=100.0, profile="default", timestamp=TS) is None


def test_skips_cheap_no_side_longshot():
    # YES at 0.88 is inside [0.35,0.90], but the bet is NO at 0.12 -> a cheap
    # longshot on the side we actually buy. The band must gate the chosen side.
    row = build_bet(_m(yes_price=0.88), _est(0.81), min_edge=0.05, min_price=0.35,
                    max_price=0.90, stake=100.0, profile="default", timestamp=TS)
    assert row is None


def test_keeps_mid_price_bet_within_band():
    row = build_bet(_m(yes_price=0.50), _est(0.60), min_edge=0.05, min_price=0.10,
                    max_price=0.90, stake=100.0, profile="default", timestamp=TS)
    assert row is not None and row["side"] == "Yes"


def test_keeps_edge_at_max_boundary():
    row = build_bet(_m(yes_price=0.50), _est(0.75), min_edge=0.05, max_edge=0.25,
                    stake=100.0, profile="default", timestamp=TS)
    assert row is not None and round(row["edge"], 4) == 0.25


def test_row_includes_slug_and_liquidity():
    m = _m(yes_price=0.50)  # _m builds Market(cid, f"Q{cid}", cid, ...) — slug == cid
    row = build_bet(m, _est(0.70), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS)
    assert "slug" in row and "liquidity" in row


def test_row_carries_event_slug_for_url():
    m = _m(yes_price=0.50)
    m.event_slug = "mornar-bar-vs-x"
    row = build_bet(m, _est(0.70), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS)
    assert row["event_slug"] == "mornar-bar-vs-x"


# --- calibration + executable-cost edge (backward-compatible additions) ---

from polymath.signals.calibrate import fit_calibrator, identity_calibrator


def test_identity_calibrator_leaves_behavior_unchanged():
    row = build_bet(_m(yes_price=0.50), _est(0.70), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS, calibrator=identity_calibrator())
    assert row["side"] == "Yes" and row["entry_price"] == 0.50
    assert round(row["edge"], 4) == 0.20 and row["our_prob"] == 0.70


def test_calibrator_shrinks_edge_and_can_kill_marginal_bet():
    # Fit a calibrator on data where 0.70-priced Yes bets only win ~50%.
    settled = ([{"our_prob": 0.70, "side": "Yes", "status": "won", "stake": 100.0}] * 25
               + [{"our_prob": 0.70, "side": "Yes", "status": "lost", "stake": 100.0}] * 25)
    cal = fit_calibrator(settled, min_samples=20, pseudocount=5.0)
    # Raw edge 0.70-0.55=0.15 clears min_edge=0.10; calibrated ~0.5x -> edge shrinks below.
    row = build_bet(_m(yes_price=0.55), _est(0.70), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS, calibrator=cal)
    assert row is None


def test_fee_and_slippage_reduce_edge_below_threshold():
    # Gross edge exactly 0.10 at the min; any cost pushes net edge under it.
    row = build_bet(_m(yes_price=0.50), _est(0.60), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS, slippage=0.01)
    assert row is None


def test_executable_ask_used_as_entry_when_provided():
    # Model 0.70, mid 0.50, but the executable Yes ask is 0.53 -> pay 0.53, edge 0.17.
    row = build_bet(_m(yes_price=0.50), _est(0.70), min_edge=0.10, stake=100.0,
                    profile="default", timestamp=TS, yes_ask=0.53)
    assert row["side"] == "Yes"
    assert row["entry_price"] == 0.53
    assert round(row["edge"], 4) == 0.17
    assert row["market_prob"] == 0.53


def test_expensive_no_ask_kills_the_bet():
    # Model 0.40 (Yes) -> buy No at our_prob 0.60. But the No ask is 0.63, so the
    # net edge is negative: an expensive ask correctly kills a mid-implied "edge".
    row = build_bet(_m(yes_price=0.55), _est(0.40), min_edge=0.05, stake=100.0,
                    profile="default", timestamp=TS, no_ask=0.63)
    assert row is None


def test_cheap_no_ask_keeps_the_bet():
    # Same model call, but the No ask is 0.48 -> net edge 0.60-0.48=0.12 clears it.
    row = build_bet(_m(yes_price=0.55), _est(0.40), min_edge=0.05, stake=100.0,
                    profile="default", timestamp=TS, no_ask=0.48)
    assert row["side"] == "No" and row["entry_price"] == 0.48
    assert round(row["our_prob"], 4) == 0.60 and round(row["edge"], 4) == 0.12
