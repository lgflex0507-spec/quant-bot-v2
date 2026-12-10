"""Offline reference sizing policy; no broker, network or order functions.

Every Decision.can_send_orders is False, including APPROVED_SIMULATION.
Inputs must be a coherent caller-supplied snapshot. This module neither
authenticates a broker nor verifies/reconciles positions or news itself.
It has no durable idempotency, reservation ledger or execution state machine.

Cash amounts are in the account currency. Existing risk is the additional
loss from CURRENT marked equity to existing stops, plus remaining costs;
pending risk is fully reserved. Equity baselines must be adjusted for cash
deposits/withdrawals by the caller. BrokerEstimate.loss_per_lot_to_stop must
come from the actual proposed entry and SL (e.g. a broker profit calculator).
Spread is already reflected there and MUST NOT be added again. Commission
and conservative slippage reserves are separate. The supplied margin per
lot must conservatively bound incremental margin for the proposed size;
production would require an exact final-volume broker margin check.
The caller's used/free margin must include pending margin reservations.
entries_today counts filled entries; pending_entries reserves future entry
slots and the daily entry quota without counting the same entry twice.

Stops/reserves are modeled losses, not guarantees against gaps or slippage.
Synthetic examples and unit tests demonstrate policy, not profitability.
Requires Python 3.11+; uses only the standard library.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, DecimalException, ROUND_FLOOR, localcontext
from hashlib import sha256


ZERO = Decimal("0")
ONE = Decimal("1")
MAX_NUMBER = Decimal("1e18")


def _decimal(name: str, value: Decimal, *, positive: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")
    if value < ZERO or (positive and value == ZERO) or value > MAX_NUMBER:
        raise ValueError(f"{name} is outside the supported nonnegative range")


def _text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError(f"{name} must be a nonempty string of at most 200 characters")


def _time(name: str, value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    try:
        value.astimezone(timezone.utc)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{name} must be representable in UTC") from exc


def _count(name: str, value: int, *, positive: bool = False) -> None:
    if type(value) is not int or value < (1 if positive else 0):
        raise ValueError(f"{name} must be a {'positive' if positive else 'nonnegative'} integer")


def _aligned(value: Decimal, step: Decimal) -> bool:
    return value % step == ZERO


@dataclass(frozen=True)
class Limits:
    per_trade_risk: Decimal = Decimal("0.0025")
    total_remaining_risk: Decimal = Decimal("0.005")
    daily_equity_loss: Decimal = Decimal("0.01")
    weekly_equity_loss: Decimal = Decimal("0.02")
    highwater_drawdown: Decimal = Decimal("0.05")
    used_margin_fraction: Decimal = Decimal("0.25")
    max_spread_fraction_of_stop: Decimal = Decimal("0.10")
    daily_entries: int = 3
    consecutive_losses: int = 3
    position_slots: int = 1
    max_quote_age_seconds: int = 5
    max_snapshot_age_seconds: int = 5
    max_signal_age_seconds: int = 60
    max_estimate_age_seconds: int = 5

    def __post_init__(self) -> None:
        for name in ("per_trade_risk", "total_remaining_risk", "daily_equity_loss",
                     "weekly_equity_loss", "highwater_drawdown", "used_margin_fraction",
                     "max_spread_fraction_of_stop"):
            value = getattr(self, name)
            _decimal(name, value, positive=True)
            if value >= ONE:
                raise ValueError(f"{name} must be below 1")
        if self.per_trade_risk > self.total_remaining_risk:
            raise ValueError("per-trade risk exceeds total remaining risk limit")
        for name in ("daily_entries", "consecutive_losses", "position_slots",
                     "max_quote_age_seconds", "max_snapshot_age_seconds", "max_signal_age_seconds",
                     "max_estimate_age_seconds"):
            _count(name, getattr(self, name), positive=True)


@dataclass(frozen=True)
class SafetyFlags:
    authenticated: bool | None = None
    reconciled: bool | None = None
    news_clear: bool | None = None
    data_valid: bool | None = None

    def __post_init__(self) -> None:
        for name in ("authenticated", "reconciled", "news_clear", "data_valid"):
            if getattr(self, name) is not None and type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be bool or None")


@dataclass(frozen=True)
class AccountSnapshot:
    scope: str
    currency: str
    timestamp: datetime
    equity: Decimal
    used_margin: Decimal
    free_margin: Decimal
    remaining_open_risk: Decimal
    remaining_pending_risk: Decimal
    open_positions: int
    pending_entries: int
    entries_today: int
    consecutive_losses: int
    adjusted_daily_equity: Decimal | None = None
    adjusted_weekly_equity: Decimal | None = None
    adjusted_highwater_equity: Decimal | None = None

    def __post_init__(self) -> None:
        _text("scope", self.scope)
        _text("currency", self.currency)
        _time("timestamp", self.timestamp)
        _decimal("equity", self.equity, positive=True)
        for name in ("used_margin", "free_margin", "remaining_open_risk", "remaining_pending_risk"):
            _decimal(name, getattr(self, name))
        for name in ("open_positions", "pending_entries", "entries_today", "consecutive_losses"):
            _count(name, getattr(self, name))
        for name in ("adjusted_daily_equity", "adjusted_weekly_equity", "adjusted_highwater_equity"):
            value = getattr(self, name)
            if value is not None:
                _decimal(name, value, positive=True)


@dataclass(frozen=True)
class Quote:
    symbol: str
    timestamp: datetime
    bid: Decimal
    ask: Decimal

    def __post_init__(self) -> None:
        _text("symbol", self.symbol)
        _time("timestamp", self.timestamp)
        _decimal("bid", self.bid, positive=True)
        _decimal("ask", self.ask, positive=True)
        if self.ask < self.bid:
            raise ValueError("ask cannot be below bid")


@dataclass(frozen=True)
class Instrument:
    symbol: str
    tick_size: Decimal
    minimum_stop_distance: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal

    def __post_init__(self) -> None:
        _text("symbol", self.symbol)
        for name in ("tick_size", "volume_min", "volume_max", "volume_step"):
            _decimal(name, getattr(self, name), positive=True)
        _decimal("minimum_stop_distance", self.minimum_stop_distance)
        if self.volume_min > self.volume_max or self.volume_step > self.volume_max:
            raise ValueError("invalid volume min/max/step")
        try:
            with localcontext(prec=50):
                if not _aligned(self.volume_min, self.volume_step) or not _aligned(self.volume_max, self.volume_step):
                    raise ValueError("unsupported volume metadata: min/max must align to step")
        except DecimalException as exc:
            raise ValueError("unusable instrument numeric metadata") from exc


@dataclass(frozen=True)
class Signal:
    signal_id: str
    symbol: str
    side: str
    entry: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    timestamp: datetime

    def __post_init__(self) -> None:
        _text("signal_id", self.signal_id)
        _text("symbol", self.symbol)
        _time("timestamp", self.timestamp)
        if self.side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        for name in ("entry", "stop_loss", "take_profit"):
            _decimal(name, getattr(self, name), positive=True)


@dataclass(frozen=True)
class BrokerEstimate:
    symbol: str
    side: str
    entry: Decimal
    stop_loss: Decimal
    currency: str
    loss_per_lot_to_stop: Decimal
    commission_per_lot: Decimal
    slippage_reserve_per_lot: Decimal
    margin_per_lot: Decimal
    timestamp: datetime

    def __post_init__(self) -> None:
        for name in ("symbol", "currency"):
            _text(name, getattr(self, name))
        _time("timestamp", self.timestamp)
        if self.side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        for name in ("entry", "stop_loss", "loss_per_lot_to_stop", "margin_per_lot"):
            _decimal(name, getattr(self, name), positive=True)
        for name in ("commission_per_lot", "slippage_reserve_per_lot"):
            _decimal(name, getattr(self, name))


@dataclass(frozen=True)
class Decision:
    status: str
    reasons: tuple[str, ...]
    volume: Decimal = ZERO
    all_in_risk: Decimal = ZERO
    margin_required: Decimal = ZERO
    remaining_cash_budget: Decimal = ZERO
    intent_id: str | None = None
    can_send_orders: bool = field(default=False, init=False)


def evaluate(*, mode: str, flags: SafetyFlags, account: AccountSnapshot,
             quote: Quote, instrument: Instrument, signal: Signal,
             estimate: BrokerEstimate, now: datetime,
             seen_signal_ids: set[str] | frozenset[str], limits: Limits = Limits()) -> Decision:
    """Evaluate one hypothetical entry, without storing/reserving/sending it.

    Invalid constructed metadata raises ValueError. A missing baseline or
    safety assertion returns UNKNOWN. A valid but disallowed proposal returns
    DENIED. The caller must serialize checks and durable reservations in any
    future executor; a caller-supplied seen set is not production idempotency.
    Timestamp ages at the exact configured limit are allowed. Any timestamp
    later than now is denied; ages strictly above the limit are denied.
    Comparisons use UTC elapsed time, including repeated local hours at DST
    transitions; shared-tzinfo wall-clock arithmetic must not determine age.
    Signal timestamps are original candidate creation times, never refreshed
    simply to make an old signal appear current.
    """
    _time("now", now)
    if mode != "simulation":
        return Decision("DENIED", ("simulation_mode_required",))
    if not isinstance(seen_signal_ids, (set, frozenset)) or any(not isinstance(x, str) for x in seen_signal_ids):
        return Decision("UNKNOWN", ("caller_duplicate_state_missing_or_invalid",))
    blocked_flags = tuple(f"{name}_false" for name in
                          ("authenticated", "reconciled", "news_clear", "data_valid")
                          if getattr(flags, name) is False)
    if blocked_flags:
        return Decision("DENIED", blocked_flags)
    missing = tuple(f"{name}_unknown" for name in
                    ("authenticated", "reconciled", "news_clear", "data_valid")
                    if getattr(flags, name) is None)
    missing += tuple(f"{name}_unknown" for name in
                     ("adjusted_daily_equity", "adjusted_weekly_equity", "adjusted_highwater_equity")
                     if getattr(account, name) is None)
    if missing:
        return Decision("UNKNOWN", missing)
    now_utc = now.astimezone(timezone.utc)
    for name, timestamp, age in (("quote", quote.timestamp, limits.max_quote_age_seconds),
                                 ("snapshot", account.timestamp, limits.max_snapshot_age_seconds),
                                 ("signal", signal.timestamp, limits.max_signal_age_seconds),
                                 ("estimate", estimate.timestamp, limits.max_estimate_age_seconds)):
        timestamp_utc = timestamp.astimezone(timezone.utc)
        if timestamp_utc > now_utc:
            return Decision("DENIED", (f"future_{name}",))
        if now_utc - timestamp_utc > timedelta(seconds=age):
            return Decision("DENIED", (f"stale_{name}",))
    if signal.signal_id in seen_signal_ids:
        return Decision("DENIED", ("duplicate_signal",))
    if not (signal.symbol == quote.symbol == instrument.symbol == estimate.symbol):
        return Decision("DENIED", ("symbol_mismatch",))
    if account.currency != estimate.currency:
        return Decision("DENIED", ("estimate_currency_mismatch",))
    if (signal.side, signal.entry, signal.stop_loss) != (estimate.side, estimate.entry, estimate.stop_loss):
        return Decision("DENIED", ("estimate_does_not_match_signal",))
    if account.entries_today + account.pending_entries >= limits.daily_entries:
        return Decision("DENIED", ("daily_entry_cap",))
    if account.consecutive_losses >= limits.consecutive_losses:
        return Decision("DENIED", ("consecutive_loss_cap",))
    if account.open_positions + account.pending_entries >= limits.position_slots:
        return Decision("DENIED", ("position_or_pending_slot_cap",))
    if account.open_positions == 0 and account.remaining_open_risk > ZERO:
        return Decision("DENIED", ("open_risk_without_position",))
    if account.pending_entries == 0 and account.remaining_pending_risk > ZERO:
        return Decision("DENIED", ("pending_risk_without_pending_entry",))
    if account.adjusted_highwater_equity < account.equity:
        return Decision("DENIED", ("highwater_below_current_equity",))
    try:
        with localcontext(prec=50):
            return _size(account, quote, instrument, signal, estimate, limits)
    except DecimalException:
        return Decision("DENIED", ("numeric_evaluation_failed",))


def _size(account: AccountSnapshot, quote: Quote, instrument: Instrument,
          signal: Signal, estimate: BrokerEstimate, limits: Limits) -> Decision:
    prices = (quote.bid, quote.ask, signal.entry, signal.stop_loss, signal.take_profit)
    if any(not _aligned(price, instrument.tick_size) for price in prices):
        return Decision("DENIED", ("price_not_on_tick_grid",))
    if signal.side == "BUY":
        geometry = signal.entry == quote.ask and signal.stop_loss < quote.bid and signal.take_profit > signal.entry
        stop_gap = quote.bid - signal.stop_loss
        target_gap = signal.take_profit - quote.bid
    else:
        geometry = signal.entry == quote.bid and signal.take_profit < signal.entry and signal.stop_loss > quote.ask
        stop_gap = signal.stop_loss - quote.ask
        target_gap = quote.ask - signal.take_profit
    if not geometry:
        return Decision("DENIED", ("invalid_entry_stop_target_geometry",))
    if min(stop_gap, target_gap) < instrument.minimum_stop_distance:
        return Decision("DENIED", ("minimum_stop_distance",))
    spread_fraction = (quote.ask - quote.bid) / abs(signal.entry - signal.stop_loss)
    if spread_fraction > limits.max_spread_fraction_of_stop:
        return Decision("DENIED", ("spread_fraction_of_stop_exceeded",))

    # Equity already contains current floating P&L. Reserve only future loss
    # from current marks to stops; do not subtract prior realized P&L again.
    reserved = account.remaining_open_risk + account.remaining_pending_risk
    budget_candidates = {
        "per_trade_risk": account.equity * limits.per_trade_risk,
        "portfolio_remaining_risk": account.equity * limits.total_remaining_risk - reserved,
        "daily_equity_loss": account.equity - account.adjusted_daily_equity * (ONE - limits.daily_equity_loss) - reserved,
        "weekly_equity_loss": account.equity - account.adjusted_weekly_equity * (ONE - limits.weekly_equity_loss) - reserved,
        "highwater_drawdown": account.equity - account.adjusted_highwater_equity * (ONE - limits.highwater_drawdown) - reserved,
    }
    exhausted = tuple(name + "_exhausted" for name, budget in budget_candidates.items() if budget <= ZERO)
    if exhausted:
        return Decision("DENIED", exhausted)
    cash_budget = min(budget_candidates.values())
    margin_budget = min(account.free_margin, account.equity * limits.used_margin_fraction - account.used_margin)
    if margin_budget <= ZERO:
        return Decision("DENIED", ("margin_budget_exhausted",))
    loss_per_lot = estimate.loss_per_lot_to_stop + estimate.commission_per_lot + estimate.slippage_reserve_per_lot
    raw_volume = min(cash_budget / loss_per_lot, margin_budget / estimate.margin_per_lot, instrument.volume_max)
    volume = (raw_volume / instrument.volume_step).to_integral_value(rounding=ROUND_FLOOR) * instrument.volume_step
    if volume < instrument.volume_min:
        return Decision("DENIED", ("volume_below_minimum_do_not_round_up",), remaining_cash_budget=cash_budget)
    risk = volume * loss_per_lot
    margin = volume * estimate.margin_per_lot
    if risk > cash_budget or margin > margin_budget:
        return Decision("DENIED", ("post_rounding_budget_violation",))
    # Stable for this account scope + caller's unique signal. No state is saved.
    identity = "\x00".join((account.scope, signal.signal_id, signal.symbol, signal.side))
    intent_id = sha256(identity.encode("utf-8")).hexdigest()[:24]
    return Decision("APPROVED_SIMULATION", ("offline_policy_passed_not_order_permission",),
                    volume, risk, margin, cash_budget, intent_id)
