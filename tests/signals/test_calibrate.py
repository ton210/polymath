from __future__ import annotations

from polymath.signals.calibrate import fit_calibrator, _yes_pairs


def _row(our_prob, side, status):
    return {"our_prob": our_prob, "side": side, "status": status, "stake": 100.0}


def _yes_rows(prob, n_win, n_loss):
    """n_win won + n_loss lost Yes bets, all at the same our_prob."""
    return ([_row(prob, "Yes", "won")] * n_win) + ([_row(prob, "Yes", "lost")] * n_loss)


def test_yes_pairs_reconstructs_no_bets():
    # A No bet at our_prob=0.7 that WON means Yes was priced at 0.3 and LOST.
    pairs = _yes_pairs([_row(0.7, "No", "won")])
    assert pairs == [(0.3, False)]
    # A No bet that LOST means Yes (at 0.3) WON.
    pairs = _yes_pairs([_row(0.7, "No", "lost")])
    assert pairs == [(0.3, True)]


def test_yes_pairs_ignores_open_and_malformed():
    rows = [_row(0.6, "Yes", "open"), {"side": "Yes", "status": "won"},
            _row(0.6, "Yes", "won")]
    assert _yes_pairs(rows) == [(0.6, True)]


def test_identity_when_insufficient_data():
    cal = fit_calibrator(_yes_rows(0.8, 3, 1), min_samples=20)
    # too few samples -> no correction, returns input unchanged
    assert cal.calibrate(0.8) == 0.8
    assert cal.calibrate(0.2) == 0.2


def test_corrects_overconfidence():
    # Model says 0.80 but the side only wins half the time -> calibrated < 0.80.
    settled = _yes_rows(0.80, 25, 25)
    cal = fit_calibrator(settled, min_samples=20, pseudocount=5.0)
    assert cal.calibrate(0.80) < 0.75


def test_shrinks_toward_prediction_with_small_pseudocount_effect():
    # With a large pseudocount, correction is gentle (stays near the prediction).
    settled = _yes_rows(0.80, 25, 25)
    gentle = fit_calibrator(settled, min_samples=20, pseudocount=1000.0)
    assert gentle.calibrate(0.80) > 0.78  # barely moved


def test_monotonic_non_decreasing():
    # Build data across buckets; calibrated output must not decrease as input rises.
    settled = (_yes_rows(0.20, 8, 32) + _yes_rows(0.40, 16, 24)
               + _yes_rows(0.60, 30, 20) + _yes_rows(0.80, 45, 15))
    cal = fit_calibrator(settled, min_samples=20)
    xs = [i / 20 for i in range(21)]
    ys = [cal.calibrate(x) for x in xs]
    assert all(ys[i] <= ys[i + 1] + 1e-9 for i in range(len(ys) - 1))


def test_output_clamped_to_unit_interval():
    settled = _yes_rows(0.95, 50, 0) + _yes_rows(0.05, 0, 50)
    cal = fit_calibrator(settled, min_samples=20)
    for x in (0.0, 0.5, 1.0):
        y = cal.calibrate(x)
        assert 0.0 <= y <= 1.0
