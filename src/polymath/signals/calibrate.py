"""Probability calibration for directional bets.

The research model reports a raw P(Yes). History shows it is miscalibrated
(the config notes it overvalues cheap Yes outcomes). This module fits a
correction from settled bets and applies it to new estimates *before* edge and
Kelly sizing, so miscalibration stops inflating stakes.

The corrector is a shrunk, isotonic (monotone) calibration map in P(Yes) space:

  - Every settled row is reconstructed into a (predicted_yes_prob, yes_won) pair,
    inverting No bets so both sides train one map.
  - Predictions are binned; each bin's empirical win-rate is shrunk toward the
    bin's own predicted mean by a pseudocount (so sparse bins barely move).
  - Bin values are projected to non-decreasing via weighted pool-adjacent-violators,
    preserving the model's ranking.
  - calibrate() linearly interpolates between bin centers, flat beyond the ends.

Below ``min_samples`` total settled bets the fit returns the identity map: with
little data we do not trust a correction and leave the raw probability alone.
"""
from __future__ import annotations

from dataclasses import dataclass


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def _yes_pairs(settled: list[dict]) -> list[tuple[float, bool]]:
    """Reconstruct (predicted P(Yes), did Yes win) pairs from settled ledger rows.

    A Yes bet contributes its own prob and outcome. A No bet at our_prob=p is a
    prediction that Yes = 1-p; that side winning means Yes lost, and vice versa.
    """
    pairs: list[tuple[float, bool]] = []
    for r in settled:
        status = r.get("status")
        if status not in ("won", "lost"):
            continue
        side = r.get("side")
        op = r.get("our_prob")
        if op is None or side not in ("Yes", "No"):
            continue
        op = float(op)
        if side == "Yes":
            pairs.append((op, status == "won"))
        else:
            pairs.append((round(1.0 - op, 6), status == "lost"))
    return pairs


def _pav(values: list[float], weights: list[float]) -> list[float]:
    """Weighted pool-adjacent-violators: nearest non-decreasing fit (min weighted SSE).

    Returns a list the same length as ``values``. Implemented as a stack of blocks
    holding (weighted_sum, weight, count); adjacent violating blocks are pooled.
    """
    stack: list[list[float]] = []  # [weighted_sum, weight, count]
    for v, w in zip(values, weights):
        stack.append([v * w, w, 1])
        while len(stack) >= 2 and (stack[-2][0] / stack[-2][1]) > (stack[-1][0] / stack[-1][1]) + 1e-12:
            s2, w2, c2 = stack.pop()
            s1, w1, c1 = stack.pop()
            stack.append([s1 + s2, w1 + w2, c1 + c2])
    out: list[float] = []
    for s, w, c in stack:
        out.extend([s / w] * int(c))
    return out


@dataclass
class Calibrator:
    """Maps a raw P(Yes) to a calibrated P(Yes). Empty centers == identity."""
    centers: list[float]
    rates: list[float]

    def calibrate(self, prob: float) -> float:
        p = _clamp(prob)
        cs, rs = self.centers, self.rates
        if not cs:
            return p
        if p <= cs[0]:
            return _clamp(rs[0])
        if p >= cs[-1]:
            return _clamp(rs[-1])
        for i in range(1, len(cs)):
            if p <= cs[i]:
                lo, hi = cs[i - 1], cs[i]
                t = (p - lo) / (hi - lo) if hi > lo else 0.0
                return _clamp(rs[i - 1] + t * (rs[i] - rs[i - 1]))
        return _clamp(rs[-1])


def identity_calibrator() -> Calibrator:
    return Calibrator([], [])


def fit_calibrator(settled: list[dict], *, bins: int = 10,
                   pseudocount: float = 20.0, min_samples: int = 20) -> Calibrator:
    """Fit a Calibrator from settled ledger rows (identity if too few samples)."""
    pairs = _yes_pairs(settled)
    if len(pairs) < min_samples:
        return identity_calibrator()
    groups: list[list[tuple[float, bool]]] = [[] for _ in range(bins)]
    for p, won in pairs:
        idx = min(int(p * bins), bins - 1)
        groups[idx].append((p, won))
    centers: list[float] = []
    rates: list[float] = []
    weights: list[float] = []
    for g in groups:
        if not g:
            continue
        n = len(g)
        pred_mean = sum(p for p, _ in g) / n
        emp = sum(1 for _, w in g if w) / n
        shrunk = (n * emp + pseudocount * pred_mean) / (n + pseudocount)
        centers.append(pred_mean)
        rates.append(shrunk)
        weights.append(float(n))
    rates = _pav(rates, weights)
    return Calibrator(centers, rates)
