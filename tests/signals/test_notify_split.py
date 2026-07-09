from polymath.signals.cli import _split_confident
from polymath.signals.categories import classify_category


def test_split_routes_sports_real_politics_shadow():
    rows = [
        {"question": "Will Brazil win on 2026-07-10?", "slug": "brazil"},
        {"question": "Will Lasher be the Democratic nominee?", "slug": "ny"},
        {"question": "Will the Fed cut rates?", "slug": "fed"},
    ]
    real, shadow = _split_confident(rows, ["sports"],
                                    ["politics", "economics", "geopolitics"],
                                    classify_category)
    assert [r["question"] for r in real] == ["Will Brazil win on 2026-07-10?"]
    assert len(shadow) == 2
