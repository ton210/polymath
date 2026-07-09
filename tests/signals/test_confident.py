from polymath.signals.confident import is_confident, is_prop_or_weather


def _row(q="Will FK Mornar Bar win on 2026-07-09?", edge=0.10, conf=0.6,
         grounded=True, liq=5000.0):
    return {"question": q, "edge": edge, "confidence": conf,
            "signals": {"grounded": grounded}, "liquidity": liq,
            "side": "Yes", "entry_price": 0.40}


def test_confident_match_outcome_passes():
    assert is_confident(_row()) is True


def test_dates_are_not_mistaken_for_scorelines():
    # "2026-07-09" must not trip the scoreline detector
    assert is_prop_or_weather("Will FK Mornar Bar win on 2026-07-09?") is False


def test_rejects_weather():
    assert is_prop_or_weather("Will the highest temperature in Toronto be 28°C on July 9?")
    assert is_confident(_row(q="Will the highest temperature in Denver be 90-91°F?")) is False


def test_rejects_both_teams_to_score_prop():
    assert is_prop_or_weather("SK Dila Gori vs. AC Virtus: Both Teams to Score")
    assert is_confident(_row(q="FC Flora vs. SK Iberia: Both Teams to Score", edge=0.20)) is False


def test_rejects_exact_scoreline_prop():
    assert is_prop_or_weather("Team Falcons to win 2-0?")
    assert is_prop_or_weather("Exact Score: Mexico 0 - 1 England?")


def test_rejects_halftime_prop():
    assert is_prop_or_weather("Argentina leading at halftime?")


def test_rejects_low_edge():
    assert is_confident(_row(edge=0.05)) is False


def test_rejects_low_confidence():
    assert is_confident(_row(conf=0.5)) is False


def test_rejects_ungrounded():
    assert is_confident(_row(grounded=False)) is False


def test_rejects_thin_liquidity():
    assert is_confident(_row(liq=1000.0)) is False


def test_thresholds_are_tunable():
    assert is_confident(_row(edge=0.06), min_edge=0.05) is True
    assert is_confident(_row(liq=1500.0), min_liquidity=1000.0) is True
