from polymath.signals.explore import strategies_matching


def _row(price=0.60, edge=0.10, conf=0.8, grounded=True, sources=4,
         q="Will Team A win on 2026-07-10?"):
    return {"question": q, "entry_price": price, "edge": edge, "confidence": conf,
            "signals": {"grounded": grounded, "source_count": sources}}


def test_inband_high_conf_matches_control_and_conviction():
    m = strategies_matching(_row(price=0.60, edge=0.10, conf=0.85, sources=3))
    assert "control" in m and "conviction" in m


def test_cheap_safe_longshot_matches_but_not_control():
    # price 0.20, edge 0.06 -> EV 0.30; conf 0.8, 3 sources, grounded
    m = strategies_matching(_row(price=0.20, edge=0.06, conf=0.80, sources=3))
    assert "safe-longshot" in m and "value" in m and "control" not in m


def test_value_needs_high_ev():
    # price 0.60, edge 0.06 -> EV 0.10 < 0.25
    assert "value" not in strategies_matching(_row(price=0.60, edge=0.06, conf=0.8))


def test_consensus_needs_five_sources():
    assert "consensus" not in strategies_matching(_row(sources=4))
    assert "consensus" in strategies_matching(_row(sources=5, conf=0.75))


def test_conviction_needs_grounded_and_high_conf():
    assert "conviction" not in strategies_matching(_row(conf=0.75))       # below 0.80
    assert "conviction" not in strategies_matching(_row(conf=0.85, grounded=False))


def test_weather_prop_matches_nothing():
    assert strategies_matching(_row(q="Team A vs Team B: Both Teams to Score")) == []
    assert strategies_matching(_row(q="Will the high temperature be 90F?")) == []
