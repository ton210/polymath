from polymath.signals.analyze import build_report_by_strategy


def _r(strategy, cid, status, pnl, prob=0.5, stake=100.0):
    return {"module": "news_directional", "strategy": strategy, "condition_id": cid,
            "status": status, "realized_pnl": pnl, "our_prob": prob, "stake": stake}


def test_groups_by_strategy_independently():
    rows = [_r("control", "a", "won", 50), _r("control", "b", "lost", -100),
            _r("value", "a", "won", 200)]
    rep = build_report_by_strategy(rows, min_settled=1)
    assert rep["control"]["settled"] == 2 and rep["value"]["settled"] == 1
    assert rep["control"]["total_pnl"] == -50 and rep["value"]["total_pnl"] == 200
    assert rep["value"]["profit_per_bet"] == 200


def test_rankable_gate_on_distinct_settled():
    rows = [_r("control", f"c{i}", "won", 10) for i in range(5)]
    rep = build_report_by_strategy(rows, min_settled=30)
    assert rep["control"]["distinct_settled"] == 5
    assert rep["control"]["rankable"] is False
