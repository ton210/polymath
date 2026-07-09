from polymath.signals.categories import classify_category as cc


def test_politics():
    assert cc("Will Micah Lasher be the Democratic nominee for NY-10?") == "politics"
    assert cc("Will the GOP win the 2026 Senate majority?") == "politics"


def test_economics():
    assert cc("Will the Fed cut interest rates in July?") == "economics"
    assert cc("Will CPI inflation come in above 3.2%?") == "economics"


def test_geopolitics():
    assert cc("Will there be a Gaza ceasefire before August?") == "geopolitics"
    assert cc("Will Russia and Ukraine sign a treaty in 2026?") == "geopolitics"


def test_sports():
    assert cc("Will FK Mornar Bar win on 2026-07-09?") == "sports"
    assert cc("Brazil vs. Spain: Both Teams to Score") == "sports"


def test_weather_and_crypto_and_culture():
    assert cc("Will the highest temperature in Denver be 90-91F?") == "weather"
    assert cc("Bitcoin Up or Down - July 9, 4:15PM ET") == "crypto"
    assert cc("New Rihanna Album before GTA VI?") == "culture"


def test_unknown_is_other():
    assert cc("Will aliens land in Nevada?") == "other"


def test_politics_beats_sports_on_win_keyword():
    # "win" alone is a sports signal, but "election" must win the tie
    assert cc("Who will win the 2026 gubernatorial election?") == "politics"
