from polymath.signals.cli import _pm_url


def test_pm_url_from_event_slug():
    assert _pm_url({"event_slug": "world-cup-winner"}) == \
        "https://polymarket.com/event/world-cup-winner"


def test_pm_url_none_without_slug():
    assert _pm_url({}) is None
    assert _pm_url({"event_slug": None}) is None
    assert _pm_url({"event_slug": ""}) is None
