from datetime import datetime, timedelta, timezone

from polymath.model import Token, Market
from polymath.signals.nearterm import select_near_term, select_diverse

NOW = datetime(2026, 6, 16, 12, 0, tzinfo=timezone.utc)
NOW_DIVERSE = datetime(2026, 7, 9, tzinfo=timezone.utc)


def _m(cid, hours, *, liq=1000.0, accepting=True, yes_price=0.5, binary=True,
       event_id=None, outcomes=("Yes", "No")):
    toks = [Token(f"{cid}y", outcomes[0]), Token(f"{cid}n", outcomes[1])]
    if not binary:
        toks = toks + [Token(f"{cid}z", "Maybe")]
    return Market(cid, f"Q{cid}", cid, toks, neg_risk=False, neg_risk_market_id=None,
                  accepting_orders=accepting, end_date=NOW + timedelta(hours=hours),
                  liquidity=liq, volume=liq, gamma_id=cid, yes_price=yes_price,
                  event_id=event_id)


def test_selects_only_within_window_liquid_binary_accepting():
    markets = [
        _m("a", 10),                      # in window
        _m("b", 60),                      # too far (>48h)
        _m("c", 10, liq=10),              # too illiquid
        _m("d", 10, accepting=False),     # not accepting orders
        _m("e", 10, binary=False),        # not binary
        _m("f", -5),                      # already past end -> excluded
        _m("g", 10, yes_price=None),      # no current price -> excluded
        _m("h", 10, outcomes=("Colombia", "Uzbekistan")),  # binary but not Yes/No
    ]
    out = select_near_term(markets, NOW, window_hours=48, min_liquidity=500,
                           max_candidates=40)
    assert {m.condition_id for m in out} == {"a"}


def test_caps_to_max_candidates_by_liquidity_desc():
    markets = [_m(str(i), 10, liq=100.0 * i) for i in range(1, 6)]  # liq 100..500
    out = select_near_term(markets, NOW, window_hours=48, min_liquidity=0,
                           max_candidates=2, max_per_event=2)
    assert [m.condition_id for m in out] == ["5", "4"]   # most liquid first


def test_caps_markets_per_event():
    # One event "E" has 5 sub-markets (high liquidity); two other distinct events.
    markets = (
        [_m(f"e{i}", 10, liq=1000.0 - i, event_id="E") for i in range(5)]
        + [_m("solo1", 10, liq=10.0, event_id="X")]
        + [_m("solo2", 10, liq=9.0, event_id="Y")]
    )
    out = select_near_term(markets, NOW, window_hours=48, min_liquidity=0,
                           max_candidates=40, max_per_event=2)
    from_e = [m.condition_id for m in out if m.condition_id.startswith("e")]
    assert len(from_e) == 2                       # event E capped at 2
    assert {"solo1", "solo2"} <= {m.condition_id for m in out}   # distinct events kept


# Tests for select_diverse
def _m_diverse(cid, q, liq, days=1):
    return Market(cid, q, cid, [Token("y", "Yes"), Token("n", "No")],
                  neg_risk=False, neg_risk_market_id=None, accepting_orders=True,
                  end_date=NOW_DIVERSE + timedelta(days=days), liquidity=liq, volume=1.0,
                  gamma_id=cid, yes_price=0.5)


def _classify(q, slug=""):
    if "election" in q: return "politics"
    if "Fed" in q: return "economics"
    return "sports"


def test_round_robin_covers_every_category_no_quota():
    markets = ([_m_diverse(f"s{i}", "Team wins", 100 - i) for i in range(5)]
               + [_m_diverse(f"p{i}", "election", 50 - i) for i in range(3)]
               + [_m_diverse("e0", "Fed cut", 40)])
    got = select_diverse(markets, NOW_DIVERSE, window_hours=720, min_liquidity=1,
                         max_candidates=6, categories=["sports", "politics", "economics"],
                         classify=_classify)
    cats = [_classify(m.question) for m in got]
    assert len(got) == 6
    assert set(cats) == {"sports", "politics", "economics"}  # every category present
    assert cats[:3] == ["sports", "politics", "economics"]   # one from each first


def test_excludes_out_of_window_and_nontarget():
    markets = [_m_diverse("s0", "Team wins", 100),
               _m_diverse("far", "Team wins", 999, days=40),          # outside 30d
               _m_diverse("c0", "Bitcoin up", 500)]                   # classifies sports here
    got = select_diverse(markets, NOW_DIVERSE, window_hours=720, min_liquidity=1,
                         max_candidates=10, categories=["sports"], classify=_classify)
    ids = {m.condition_id for m in got}
    assert "far" not in ids
    assert "s0" in ids
    assert len(got) == 2


def test_order_by_end_date_returns_soonest_first():
    markets = [_m_diverse("late", "Team A wins", 100, days=10),
               _m_diverse("soon", "Team B wins", 1, days=1),
               _m_diverse("mid", "Team C wins", 50, days=5)]
    got = select_diverse(markets, NOW_DIVERSE, window_hours=720, min_liquidity=1,
                         max_candidates=10, categories=["sports"], classify=_classify,
                         order_by="end_date")
    assert [m.condition_id for m in got] == ["soon", "mid", "late"]


def test_order_by_liquidity_is_default():
    markets = [_m_diverse("a", "Team A wins", 10, days=5),
               _m_diverse("b", "Team B wins", 99, days=5)]
    got = select_diverse(markets, NOW_DIVERSE, window_hours=720, min_liquidity=1,
                         max_candidates=10, categories=["sports"], classify=_classify)
    assert [m.condition_id for m in got] == ["b", "a"]  # most-liquid first
