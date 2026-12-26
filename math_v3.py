"""Uniswap v3 math: ticks, prices, liquidity amounts, range selection, volatility."""

from __future__ import annotations

import math

Q96 = 2**96
TICK_BASE = 1.0001


# ---- tick <-> price ----
def tick_to_price(tick: int) -> float:
    """Raw price token1/token0 = 1.0001^tick."""
    return TICK_BASE**tick


def price_to_tick(price: float) -> int:
    return int(math.floor(math.log(price) / math.log(TICK_BASE)))


def tick_to_sqrtp(tick: int) -> float:
    return math.sqrt(tick_to_price(tick))


def sqrtpx96_to_price(sqrtp_x96: int) -> float:
    return (sqrtp_x96 / Q96) ** 2


def sqrtpx96_to_tick(sqrtp_x96: int) -> int:
    return price_to_tick(sqrtpx96_to_price(sqrtp_x96))


def human_price(raw_price: float, dec0: int, dec1: int) -> float:
    """Raw token1/token0 price -> human units (1 token1 in token0 units inverted properly).

    raw amount1 / raw amount0 * 10^(dec0-dec1) = human token1 per human token0.
    """
    return raw_price * (10 ** (dec0 - dec1))


# ---- liquidity amounts (float; raw units) ----
def _positive_price(value: float, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{name} must be a finite positive number")
    return float(value)


def _non_negative(value: float, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"{name} must be a finite non-negative number")
    return float(value)


def amounts_for_liquidity(
    sqrt_p: float, sqrt_a: float, sqrt_b: float, L: float
) -> tuple[float, float]:
    sqrt_p = _positive_price(sqrt_p, "sqrt_p")
    sqrt_a = _positive_price(sqrt_a, "sqrt_a")
    sqrt_b = _positive_price(sqrt_b, "sqrt_b")
    L = _non_negative(L, "L")
    lo, hi = (sqrt_a, sqrt_b) if sqrt_a < sqrt_b else (sqrt_b, sqrt_a)
    if sqrt_p <= lo:
        return L * (hi - lo) / (hi * lo), 0.0
    if sqrt_p >= hi:
        return 0.0, L * (hi - lo)
    a0 = L * (hi - sqrt_p) / (hi * sqrt_p)
    a1 = L * (sqrt_p - lo)
    return a0, a1


def liquidity_for_amounts(
    sqrt_p: float, sqrt_a: float, sqrt_b: float, amount0: float, amount1: float
) -> float:
    """Max L fundable by given amounts at current price (same as NFP mint math)."""
    sqrt_p = _positive_price(sqrt_p, "sqrt_p")
    sqrt_a = _positive_price(sqrt_a, "sqrt_a")
    sqrt_b = _positive_price(sqrt_b, "sqrt_b")
    amount0 = _non_negative(amount0, "amount0")
    amount1 = _non_negative(amount1, "amount1")
    lo, hi = (sqrt_a, sqrt_b) if sqrt_a < sqrt_b else (sqrt_b, sqrt_a)
    if sqrt_p <= lo:
        return amount0 * (hi * lo) / (hi - lo) if hi != lo else 0.0
    if sqrt_p >= hi:
        return amount1 / (hi - lo) if hi != lo else 0.0
    l0 = amount0 * (hi * sqrt_p) / (hi - sqrt_p) if hi != sqrt_p else float("inf")
    l1 = amount1 / (sqrt_p - lo) if sqrt_p != lo else float("inf")
    return min(l0, l1)


# ---- ranges ----
def snap_tick(tick: int, spacing: int) -> int:
    if spacing <= 0:
        raise ValueError("spacing must be positive")
    return round(tick / spacing) * spacing


def range_from_sigma(
    tick_current: int,
    spacing: int,
    sigma: float,
    mult: float = 2.0,
    min_half_ticks: int | None = None,
) -> tuple[int, int]:
    """Half-width = mult * sigma in ticks (1 tick ~= 0.01%), snapped to spacing.

    The half-width is rounded up to a whole number of spacing steps so that
    min_half_ticks and the rounded width are never smaller than requested.
    """
    if spacing <= 0:
        raise ValueError("spacing must be positive")
    if not math.isfinite(sigma) or sigma < 0:
        raise ValueError("sigma must be finite and non-negative")
    if not math.isfinite(mult) or mult < 0:
        raise ValueError("mult must be finite and non-negative")
    half = max(int(round(mult * sigma / math.log(TICK_BASE))), spacing)
    if min_half_ticks:
        half = max(half, min_half_ticks)
    half = math.ceil(half / spacing) * spacing
    lower = tick_current - half
    upper = tick_current + half
    return snap_tick(lower, spacing), snap_tick(upper, spacing)


def range_width_frac(tick_lower: int, tick_upper: int) -> float:
    return tick_to_price(tick_upper) / tick_to_price(tick_lower) - 1.0


def in_range(tick: int, tick_lower: int, tick_upper: int) -> bool:
    return tick_lower <= tick < tick_upper


def drift_pct(tick_now: int, tick_mid: int) -> float:
    return (tick_to_price(tick_now) / tick_to_price(tick_mid) - 1.0) * 100.0


# ---- volatility from klines ----
def sigma_from_closes(closes: list[float]) -> float:
    """Std of log returns (per-candle). Returns 0 for <3 closes."""
    if not all(
        isinstance(c, (int, float))
        and not isinstance(c, bool)
        and math.isfinite(c)
        and c > 0
        for c in closes
    ):
        raise ValueError("closes must be finite positive numbers")
    if len(closes) < 3:
        return 0.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    mu = sum(rets) / len(rets)
    return math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))


def rescale_sigma(sig_per_candle: float, candles_per_horizon: float) -> float:
    return sig_per_candle * math.sqrt(candles_per_horizon)
