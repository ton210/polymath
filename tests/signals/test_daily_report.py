from datetime import datetime, timezone, timedelta
from polymath.signals.report import daily_report

NOW = datetime(2026, 7, 9, 18, 0, tzinfo=timezone.utc)


def _bet(status="open", pnl=None, ts=NOW, settled_at=None, q="Team A wins",
         price=0.40, edge=0.08, stake=30.0, slug="ev1"):
    return {"module": "news_directional", "question": q, "side": "Yes",
            "entry_price": price, "edge": edge, "stake": stake, "status": status,
            "realized_pnl": pnl, "timestamp": ts.isoformat(), "event_slug": slug,
            "settled_at": settled_at}


def test_take_today_high_priority_with_url():
    title, body, prio = daily_report([_bet(status="open", ts=NOW)], [], NOW)
    assert prio == "high"
    assert "1 bet to take" in title
    assert "TAKE TODAY (1)" in body
    assert "https://polymarket.com/event/ev1" in body
    assert "bet $30" in body


def test_no_take_low_priority():
    old = _bet(status="open", ts=NOW - timedelta(days=3))
    title, body, prio = daily_report([old], [], NOW)
    assert prio == "low" and "0 bets to take" in title
    assert "no new bets today" in body.lower()


def test_pnl_and_record():
    rows = [_bet(status="won", pnl=120.0), _bet(status="lost", pnl=-100.0)]
    _, body, _ = daily_report(rows, [], NOW)
    assert "REAL P&L: +20 on $60" in body and "1-1" in body


def test_yesterday_lists_recent_settled_only():
    fresh = _bet(status="won", pnl=50.0, q="Fresh", settled_at=(NOW - timedelta(hours=3)).isoformat())
    old = _bet(status="lost", pnl=-100.0, q="Old", settled_at=(NOW - timedelta(days=5)).isoformat())
    _, body, _ = daily_report([fresh, old], [], NOW)
    assert "Fresh" in body.split("YESTERDAY")[1].split("OPEN")[0]
    assert "Old" not in body.split("YESTERDAY")[1].split("OPEN")[0]


def test_wl_counts_by_status_not_pnl_sign():
    # status="won" with realized_pnl=0.0 must count as a win, not a loss
    rows = [_bet(status="won", pnl=0.0), _bet(status="lost", pnl=-50.0)]
    _, body, _ = daily_report(rows, [], NOW)
    assert "1-1" in body


def test_yesterday_handles_naive_settled_at():
    # naive ISO settled_at must not raise TypeError and must appear in YESTERDAY
    naive_ts = (NOW - timedelta(hours=2)).replace(tzinfo=None).isoformat()
    fresh = _bet(status="won", pnl=30.0, q="NaiveRow", settled_at=naive_ts)
    no_ts = _bet(status="lost", pnl=-20.0, q="NoTimestamp", settled_at=None)
    _, body, _ = daily_report([fresh, no_ts], [], NOW)
    yday_section = body.split("YESTERDAY")[1].split("OPEN")[0]
    assert "NaiveRow" in yday_section
    assert "NoTimestamp" not in yday_section


def test_explore_gathering_then_leading():
    _, body, _ = daily_report([], [], NOW, min_settled=30)
    assert "gathering data" in body
    settled = [{"module": "news_directional", "strategy": "value",
                "condition_id": f"c{i}", "status": "won", "realized_pnl": 10.0,
                "stake": 100.0, "our_prob": 0.5} for i in range(30)]
    _, body2, _ = daily_report([], settled, NOW, min_settled=30)
    assert "leading 'value'" in body2
