"""Offline closed-bar signal hypothesis. No orders, accounts or network access.

This is a research rule, NOT a profitable strategy or executable trading robot.
Prices are illustrative reference prices; an execution adapter must use a fresh
bid/ask, broker tick rounding and an independent risk assessment.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from math import isfinite
from statistics import fmean
from typing import Sequence


@dataclass(frozen=True)
class Bar:
    close_time_utc: datetime
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class StrategyConfig:
    breakout_bars: int = 20
    atr_bars: int = 14
    fast_ema: int = 50
    slow_ema: int = 200
    warmup_extra: int = 50
    stop_atr_multiple: float = 1.5
    gross_target_multiple: float = 1.5


@dataclass(frozen=True)
class SignalDecision:
    status: str
    reason: str
    direction: str | None = None
    signal_id: str | None = None
    signal_close_time_utc: str | None = None
    reference_close: float | None = None
    stop_distance: float | None = None
    target_distance: float | None = None
    can_send_orders: bool = field(default=False, init=False)


def _finite_positive(value: float, maximum: float) -> bool:
    # Reject unsupported magnitudes before converting huge ints to float.
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return False
    if not 0 < value <= maximum:
        return False
    try:
        return isfinite(value)
    except (OverflowError, ValueError, TypeError):
        return False


def _utc(value: datetime) -> bool:
    return (isinstance(value, datetime) and value.tzinfo is not None
            and value.utcoffset() == timezone.utc.utcoffset(value))


def _validate_bars(bars: Sequence[Bar], as_of: datetime) -> str | None:
    previous = None
    for b in bars:
        if not isinstance(b, Bar) or not _utc(b.close_time_utc):
            return "UTC_CLOSED_BAR_TIMESTAMP_REQUIRED"
        if b.close_time_utc > as_of:
            return "FUTURE_OR_UNCLOSED_BAR"
        if previous is not None and b.close_time_utc <= previous:
            return "DUPLICATE_OR_UNSORTED_BARS"
        prices = (b.open, b.high, b.low, b.close)
        if any(not _finite_positive(x, 1e12) for x in prices):
            return "INVALID_PRICE"
        if not (b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high):
            return "INVALID_OHLC_GEOMETRY"
        previous = b.close_time_utc
    return None


def _ema(values: Sequence[float], period: int) -> float:
    # Explicit SMA seed. The future MQL5 port must reproduce this convention.
    result = fmean(values[:period])
    alpha = 2.0 / (period + 1)
    for value in values[period:]:
        result += alpha * (value - result)
    return result


def generate_signal(symbol: str, m15: Sequence[Bar], h1: Sequence[Bar],
                    as_of_utc: datetime,
                    config: StrategyConfig = StrategyConfig()) -> SignalDecision:
    """Produce a candidate only from completed, explicitly UTC-normalized bars.

    H1 bars later than the latest M15 signal close are rejected, not used. No
    broker-clock conversion is guessed. The caller must validate sessions,
    news, missing history, ownership and all risk budgets separately.
    """
    c = config
    ints = (c.breakout_bars, c.atr_bars, c.fast_ema, c.slow_ema, c.warmup_extra)
    if (any(type(x) is not int or x < 1 for x in ints)
            or c.fast_ema >= c.slow_ema
            or any(not _finite_positive(x, 1000)
                   for x in (c.stop_atr_multiple, c.gross_target_multiple))):
        return SignalDecision("REJECTED", "INVALID_CONFIGURATION")
    if not isinstance(symbol, str) or not symbol.strip() or not _utc(as_of_utc):
        return SignalDecision("REJECTED", "SYMBOL_AND_UTC_ASOF_REQUIRED")
    needed = max(c.breakout_bars + 1, c.atr_bars + 1)
    if len(m15) < needed or len(h1) < c.slow_ema + c.warmup_extra:
        return SignalDecision("WAIT", "INSUFFICIENT_WARMUP")
    for bars in (m15, h1):
        error = _validate_bars(bars, as_of_utc)
        if error:
            return SignalDecision("REJECTED", error)
    last = m15[-1]
    if h1[-1].close_time_utc > last.close_time_utc:
        return SignalDecision("REJECTED", "H1_LOOKAHEAD")
    if ((as_of_utc - last.close_time_utc).total_seconds() >= 900
            or (last.close_time_utc - h1[-1].close_time_utc).total_seconds() >= 3600):
        return SignalDecision("WAIT", "STALE_CLOSED_BARS")
    # Recent intraday gaps make this hypothesis ineligible. No synthetic fill.
    recent = m15[-needed:]
    if any((b.close_time_utc - a.close_time_utc).total_seconds() != 900
           for a, b in zip(recent, recent[1:])):
        return SignalDecision("WAIT", "RECENT_M15_GAP")
    h1_closes = [float(b.close) for b in h1]
    fast = _ema(h1_closes, c.fast_ema)
    slow = _ema(h1_closes, c.slow_ema)
    previous = m15[-c.breakout_bars - 1:-1]
    direction = None
    if h1_closes[-1] > fast > slow and last.close > max(b.high for b in previous):
        direction = "BUY"
    elif h1_closes[-1] < fast < slow and last.close < min(b.low for b in previous):
        direction = "SELL"
    if direction is None:
        return SignalDecision("WAIT", "NO_TREND_BREAKOUT")
    atr_window = m15[-c.atr_bars - 1:]
    tr = [max(b.high - b.low, abs(b.high - a.close), abs(b.low - a.close))
          for a, b in zip(atr_window, atr_window[1:])]
    # Simple mean true range; deliberately NOT Wilder's recursive ATR.
    atr = fmean(tr)
    if not isfinite(atr) or atr <= 0:
        return SignalDecision("REJECTED", "INVALID_ATR")
    stop_distance = atr * c.stop_atr_multiple
    target_distance = stop_distance * c.gross_target_multiple
    if (not isfinite(stop_distance) or not isfinite(target_distance)
            or stop_distance <= 0 or target_distance <= 0):
        return SignalDecision("REJECTED", "INVALID_NUMERIC_DISTANCE")
    identity = (f"JPFX-HYPOTHESIS-v0|{symbol}|{last.close_time_utc.isoformat()}|"
                f"{direction}|{c!r}")
    return SignalDecision(
        "CANDIDATE", "CLOSED_BAR_TREND_BREAKOUT", direction,
        sha256(identity.encode("utf-8")).hexdigest(),
        last.close_time_utc.isoformat(), float(last.close), stop_distance,
        target_distance,
    )
