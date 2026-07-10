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


STRICT = {"control", "conviction", "value", "safe-longshot", "consensus"}


def test_prop_excluded_from_strict_but_matches_loose():
    # a BTTS prop with good numbers: no strict strategy, but loose-props/loose-all
    m = strategies_matching(_row(q="Team A vs Team B: Both Teams to Score",
                                 price=0.60, edge=0.10, conf=0.80, sources=4))
    assert STRICT.isdisjoint(m)
    assert "loose-props" in m and "loose-all" in m
    assert "loose-conf" not in m   # loose-conf does NOT allow props


def test_low_conf_match_matches_loose_conf_not_strict():
    m = strategies_matching(_row(price=0.60, edge=0.10, conf=0.45, sources=2))
    assert "loose-conf" in m and "loose-all" in m
    assert "control" not in m and "conviction" not in m


def test_tiny_edge_matches_only_loose_all():
    m = strategies_matching(_row(price=0.60, edge=0.03, conf=0.80, sources=4))
    assert m == ["loose-all"]


def test_wide_price_matches_only_loose_all():
    m = strategies_matching(_row(price=0.93, edge=0.10, conf=0.80, sources=4))
    assert m == ["loose-all"]
