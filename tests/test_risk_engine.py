"""Behavioral safety tests against synthetic broker/account fixtures."""

import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone, tzinfo
from decimal import Decimal as D

from risk_engine import AccountSnapshot, BrokerEstimate, Instrument, Limits, Quote, SafetyFlags, Signal, evaluate


class RepeatedHourTimezone(tzinfo):
    """Synthetic repeated local hour; fixtures only convert from it to UTC.

    The first occurrence uses UTC-04 and the second UTC-05. No operating
    system timezone database or optional tzdata package is required.
    """

    def utcoffset(self, value):
        return None if value is None else timedelta(hours=-4 - value.fold)

    def dst(self, value):
        return None if value is None else timedelta(hours=1 - value.fold)

    def tzname(self, value):
        return "SyntheticRepeatedHour"


TIMESTAMP_CASES = (
    ("quote", "quote", "max_quote_age_seconds"),
    ("account", "snapshot", "max_snapshot_age_seconds"),
    ("signal", "signal", "max_signal_age_seconds"),
    ("estimate", "estimate", "max_estimate_age_seconds"),
)


class RiskEngineTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)
        self.account = AccountSnapshot(
            scope="synthetic-account", currency="JPY", timestamp=self.now,
            equity=D("500000"), used_margin=D("0"), free_margin=D("500000"),
            remaining_open_risk=D("0"), remaining_pending_risk=D("0"),
            open_positions=0, pending_entries=0, entries_today=0, consecutive_losses=0,
            adjusted_daily_equity=D("500000"), adjusted_weekly_equity=D("500000"),
            adjusted_highwater_equity=D("500000"))
        self.quote = Quote("USDJPY", self.now, D("150.000"), D("150.010"))
        self.instrument = Instrument("USDJPY", D("0.001"), D("0.005"), D("0.01"), D("100"), D("0.01"))
        self.signal = Signal("synthetic-signal-001", "USDJPY", "BUY", D("150.010"), D("149.810"), D("150.310"), self.now)
        self.estimate = BrokerEstimate("USDJPY", "BUY", self.signal.entry, self.signal.stop_loss,
                                       "JPY", D("20000"), D("500"), D("500"), D("600000"), self.now)
        self.args = dict(mode="simulation", flags=SafetyFlags(True, True, True, True),
                         account=self.account, quote=self.quote, instrument=self.instrument,
                         signal=self.signal, estimate=self.estimate, now=self.now,
                         seen_signal_ids=frozenset())

    def check(self, **updates):
        return evaluate(**(self.args | updates))

    def timestamps_at(self, now):
        return {"now": now, **{
            field: replace(self.args[field], timestamp=now)
            for field, _, _ in TIMESTAMP_CASES
        }}

    def denied(self, reason, **updates):
        result = self.check(**updates)
        self.assertEqual(result.status, "DENIED")
        self.assertIn(reason, result.reasons)
        self.assertFalse(result.can_send_orders)
        return result

    def test_valid_simulation_floors_volume_and_accounts_for_all_costs(self):
        result = self.check()
        self.assertEqual(result.status, "APPROVED_SIMULATION")
        self.assertEqual(result.volume, D("0.05"))
        self.assertEqual(result.all_in_risk, D("1050"))
        self.assertEqual(result.margin_required, D("30000"))
        self.assertEqual(result.remaining_cash_budget, D("1250"))
        self.assertFalse(result.can_send_orders)
        self.assertLessEqual(result.all_in_risk, self.account.equity * D("0.0025"))

    def test_commission_and_slippage_are_included_once(self):
        no_extra_costs = replace(self.estimate, commission_per_lot=D("0"), slippage_reserve_per_lot=D("0"))
        self.assertEqual(self.check(estimate=no_extra_costs).volume, D("0.06"))
        self.assertEqual(self.check().volume, D("0.05"))

    def test_no_mode_can_authorize_orders(self):
        for mode in ("live", "demo", "LIVE", "", None):
            with self.subTest(mode=mode):
                self.denied("simulation_mode_required", mode=mode)

    def test_objects_are_frozen_and_order_permission_is_not_constructor_input(self):
        result = self.check()
        with self.assertRaises(FrozenInstanceError):
            result.can_send_orders = True
        with self.assertRaises(TypeError):
            type(result)("APPROVED_SIMULATION", (), can_send_orders=True)
        with self.assertRaises(FrozenInstanceError):
            self.account.equity = D("1000000")

    def test_missing_or_negative_safety_assertions_fail_closed(self):
        for field in ("authenticated", "reconciled", "news_clear", "data_valid"):
            with self.subTest(field=field):
                unknown = self.check(flags=replace(self.args["flags"], **{field: None}))
                self.assertEqual(unknown.status, "UNKNOWN")
                self.assertFalse(unknown.can_send_orders)
                self.denied(field + "_false", flags=replace(self.args["flags"], **{field: False}))
        with self.assertRaises(ValueError):
            SafetyFlags(authenticated="true")

    def test_missing_adjusted_equity_baselines_are_unknown(self):
        for name in ("adjusted_daily_equity", "adjusted_weekly_equity", "adjusted_highwater_equity"):
            with self.subTest(name=name):
                result = self.check(account=replace(self.account, **{name: None}))
                self.assertEqual(result.status, "UNKNOWN")
                self.assertIn(name + "_unknown", result.reasons)

    def test_stale_future_quotes_and_account_snapshots(self):
        for field, original in (("quote", self.quote), ("account", self.account)):
            name = "snapshot" if field == "account" else "quote"
            with self.subTest(field=field):
                self.denied("stale_" + name, **{field: replace(original, timestamp=self.now - timedelta(seconds=6))})
                self.denied("future_" + name, **{field: replace(original, timestamp=self.now + timedelta(microseconds=1))})
        self.assertEqual(self.check(quote=replace(self.quote, timestamp=self.now - timedelta(seconds=5))).status,
                         "APPROVED_SIMULATION")

    def test_duplicate_signal_and_caller_state(self):
        self.denied("duplicate_signal", seen_signal_ids={self.signal.signal_id})
        result = self.check(seen_signal_ids=None)
        self.assertEqual(result.status, "UNKNOWN")
        first, second = self.check(), self.check()
        self.assertEqual(first.intent_id, second.intent_id)
        self.assertEqual(first.status, second.status)  # No implicit durable reservation exists.

    def test_signal_age_exact_boundary_stale_and_future(self):
        self.assertEqual(self.check(signal=replace(self.signal, timestamp=self.now - timedelta(seconds=60))).status,
                         "APPROVED_SIMULATION")
        self.denied("stale_signal", signal=replace(self.signal, timestamp=self.now - timedelta(seconds=60, microseconds=1)))
        self.denied("future_signal", signal=replace(self.signal, timestamp=self.now + timedelta(microseconds=1)))

    def test_estimate_age_exact_boundary_stale_and_future(self):
        self.assertEqual(self.check(estimate=replace(self.estimate, timestamp=self.now - timedelta(seconds=5))).status,
                         "APPROVED_SIMULATION")
        self.denied("stale_estimate", estimate=replace(self.estimate, timestamp=self.now - timedelta(seconds=5, microseconds=1)))
        self.denied("future_estimate", estimate=replace(self.estimate, timestamp=self.now + timedelta(microseconds=1)))

    def test_repeated_hour_stale_timestamps_all_inputs(self):
        zone = RepeatedHourTimezone()
        now = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=1)
        old = now.replace(fold=0)
        # Same wall clock and tzinfo, but the quote is an hour old in UTC.
        self.assertEqual((now - old).total_seconds(), 0)
        self.assertEqual((now.astimezone(timezone.utc) - old.astimezone(timezone.utc)).total_seconds(), 3600)
        for field, reason, _ in TIMESTAMP_CASES:
            with self.subTest(field=field):
                context = self.timestamps_at(now)
                context[field] = replace(context[field], timestamp=old)
                self.denied("stale_" + reason, **context)

    def test_repeated_hour_future_timestamps_all_inputs(self):
        zone = RepeatedHourTimezone()
        now = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0)
        future = now.replace(fold=1)
        self.assertEqual((future.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds(), 3600)
        for field, reason, _ in TIMESTAMP_CASES:
            with self.subTest(field=field):
                context = self.timestamps_at(now)
                context[field] = replace(context[field], timestamp=future)
                self.denied("future_" + reason, **context)

    def test_repeated_hour_exact_age_boundaries_all_inputs(self):
        zone = RepeatedHourTimezone()
        now = datetime(2026, 11, 1, 1, 0, tzinfo=zone, fold=1)
        limits = Limits()
        for field, reason, age_name in TIMESTAMP_CASES:
            age = getattr(limits, age_name)
            # Immediately before the repeat, a later wall clock is earlier UTC.
            boundary = datetime(2026, 11, 1, 2, 0, tzinfo=zone) - timedelta(seconds=age)
            self.assertEqual((now.astimezone(timezone.utc) - boundary.astimezone(timezone.utc)).total_seconds(), age)
            with self.subTest(field=field, age="exact_limit"):
                context = self.timestamps_at(now)
                context[field] = replace(context[field], timestamp=boundary)
                result = self.check(**context)
                self.assertEqual(result.status, "APPROVED_SIMULATION")
                self.assertFalse(result.can_send_orders)
            with self.subTest(field=field, age="limit_plus_one_microsecond"):
                context[field] = replace(context[field], timestamp=boundary - timedelta(microseconds=1))
                self.denied("stale_" + reason, **context)

    def test_different_fixed_offsets_preserve_age_limits_all_inputs(self):
        now = self.now.astimezone(timezone(timedelta(hours=9)))
        source_zone = timezone(timedelta(hours=-4))
        limits = Limits()
        for field, reason, age_name in TIMESTAMP_CASES:
            age = getattr(limits, age_name)
            boundary = (self.now - timedelta(seconds=age)).astimezone(source_zone)
            with self.subTest(field=field, age="exact_limit"):
                context = self.timestamps_at(now)
                context[field] = replace(context[field], timestamp=boundary)
                result = self.check(**context)
                self.assertEqual(result.status, "APPROVED_SIMULATION")
                self.assertFalse(result.can_send_orders)
            with self.subTest(field=field, age="limit_plus_one_microsecond"):
                context[field] = replace(context[field], timestamp=boundary - timedelta(microseconds=1))
                self.denied("stale_" + reason, **context)
            with self.subTest(field=field, age="one_microsecond_in_future"):
                future = (self.now + timedelta(microseconds=1)).astimezone(source_zone)
                context[field] = replace(context[field], timestamp=future)
                self.denied("future_" + reason, **context)

    def test_timestamps_outside_representable_utc_range_are_rejected(self):
        # UTC normalization must reject extreme local dates as invalid input
        # instead of leaking an OverflowError from the freshness evaluation.
        invalid_times = (
            datetime.min.replace(tzinfo=timezone(timedelta(hours=9))),
            datetime.max.replace(tzinfo=timezone(timedelta(hours=-4))),
        )
        for timestamp in invalid_times:
            for field, _, _ in TIMESTAMP_CASES:
                with self.subTest(field=field, timestamp=timestamp):
                    with self.assertRaisesRegex(ValueError, "representable in UTC"):
                        replace(self.args[field], timestamp=timestamp)
            with self.subTest(field="now", timestamp=timestamp):
                with self.assertRaisesRegex(ValueError, "representable in UTC"):
                    self.check(now=timestamp)

    def test_spread_cap_exact_boundary_and_excess(self):
        self.assertEqual(self.check(quote=replace(self.quote, bid=D("149.990"))).status, "APPROVED_SIMULATION")
        self.denied("spread_fraction_of_stop_exceeded", quote=replace(self.quote, bid=D("149.989")))
        self.denied("spread_fraction_of_stop_exceeded", quote=replace(self.quote, bid=D("149.980")))

    def test_symbol_currency_or_estimate_context_mismatch(self):
        self.denied("symbol_mismatch", quote=replace(self.quote, symbol="EURUSD"))
        self.denied("estimate_currency_mismatch", estimate=replace(self.estimate, currency="USD"))
        self.denied("estimate_does_not_match_signal", estimate=replace(self.estimate, entry=D("150.020")))

    def test_trade_streak_and_position_caps(self):
        for count in (3, 4):
            self.denied("daily_entry_cap", account=replace(self.account, entries_today=count))
            self.denied("consecutive_loss_cap", account=replace(self.account, consecutive_losses=count))
        self.denied("position_or_pending_slot_cap", account=replace(self.account, open_positions=1))
        self.denied("position_or_pending_slot_cap", account=replace(self.account, pending_entries=1))
        self.denied("daily_entry_cap", account=replace(self.account, entries_today=2, pending_entries=1),
                    limits=Limits(position_slots=3))

    def test_invalid_buy_geometry(self):
        for stop, target in (("150.020", "150.310"), ("149.810", "150.000"), ("150.000", "150.310")):
            with self.subTest(stop=stop, target=target):
                signal = replace(self.signal, stop_loss=D(stop), take_profit=D(target))
                self.denied("invalid_entry_stop_target_geometry", signal=signal,
                            estimate=replace(self.estimate, stop_loss=signal.stop_loss))
        self.denied("invalid_entry_stop_target_geometry", quote=replace(self.quote, ask=D("150.020")))

    def test_sell_geometry_and_wrong_direction(self):
        signal = replace(self.signal, side="SELL", entry=self.quote.bid, stop_loss=D("150.200"), take_profit=D("149.700"))
        estimate = replace(self.estimate, side="SELL", entry=signal.entry, stop_loss=signal.stop_loss)
        self.assertEqual(self.check(signal=signal, estimate=estimate).status, "APPROVED_SIMULATION")
        invalid = replace(signal, stop_loss=D("149.900"))
        self.denied("invalid_entry_stop_target_geometry", signal=invalid,
                    estimate=replace(estimate, stop_loss=invalid.stop_loss))

    def test_price_alignment_and_bid_ask_based_minimum_stop(self):
        self.denied("price_not_on_tick_grid", signal=replace(self.signal, take_profit=D("150.3105")))
        close_stop = replace(self.signal, stop_loss=D("149.999"))
        self.denied("minimum_stop_distance", signal=close_stop,
                    estimate=replace(self.estimate, stop_loss=close_stop.stop_loss))

    def test_minimum_volume_is_never_rounded_up(self):
        minimum = replace(self.instrument, volume_min=D("0.06"))
        self.denied("volume_below_minimum_do_not_round_up", instrument=minimum)
        capped = replace(self.instrument, volume_max=D("0.03"))
        self.assertEqual(self.check(instrument=capped).volume, D("0.03"))

    def test_pending_and_open_risk_reduce_portfolio_budget(self):
        for risk_name, count_name in (("remaining_pending_risk", "pending_entries"),
                                      ("remaining_open_risk", "open_positions")):
            with self.subTest(risk=risk_name):
                account = replace(self.account, **{risk_name: D("2000"), count_name: 1})
                result = self.check(account=account, limits=Limits(position_slots=2))
                self.assertEqual(result.remaining_cash_budget, D("500"))
                self.assertEqual(result.volume, D("0.02"))
                self.assertEqual(result.all_in_risk, D("420"))
                blocked = replace(account, **{risk_name: D("2500")})
                self.denied("portfolio_remaining_risk_exhausted", account=blocked, limits=Limits(position_slots=2))
        combined = replace(self.account, open_positions=1, remaining_open_risk=D("1000"),
                           pending_entries=1, remaining_pending_risk=D("1200"))
        result = self.check(account=combined, limits=Limits(position_slots=3))
        self.assertEqual(result.remaining_cash_budget, D("300"))
        self.assertEqual(result.volume, D("0.01"))

    def test_daily_weekly_highwater_budgets_reserve_pending_loss(self):
        cases = (
            dict(equity=D("495700")),
            dict(equity=D("490700"), adjusted_daily_equity=D("490700")),
            dict(equity=D("475700"), adjusted_daily_equity=D("475700"), adjusted_weekly_equity=D("475700")),
        )
        for changes in cases:
            with self.subTest(changes=changes):
                account = replace(self.account, **changes, pending_entries=1, remaining_pending_risk=D("200"))
                result = self.check(account=account, limits=Limits(position_slots=2))
                self.assertEqual(result.remaining_cash_budget, D("500"))
                self.assertEqual(result.volume, D("0.02"))

    def test_equity_limit_exact_boundaries_block(self):
        self.denied("daily_equity_loss_exhausted", account=replace(self.account, equity=D("495000")))
        self.denied("weekly_equity_loss_exhausted", account=replace(self.account, equity=D("490000"), adjusted_daily_equity=D("490000")))
        self.denied("highwater_drawdown_exhausted", account=replace(self.account, equity=D("475000"),
                    adjusted_daily_equity=D("475000"), adjusted_weekly_equity=D("475000")))

    def test_margin_used_cap_and_free_margin_independently_constrain_volume(self):
        used = replace(self.account, used_margin=D("118000"), free_margin=D("382000"))
        free = replace(self.account, free_margin=D("7000"))
        for account in (used, free):
            self.assertEqual(self.check(account=account).volume, D("0.01"))
            self.assertEqual(self.check(account=account).margin_required, D("6000"))
        self.denied("margin_budget_exhausted", account=replace(self.account, used_margin=D("125000")))
        self.denied("margin_budget_exhausted", account=replace(self.account, free_margin=D("0")))
        self.denied("volume_below_minimum_do_not_round_up", account=replace(self.account, free_margin=D("5999")))

    def test_inconsistent_inventory_and_highwater_are_denied(self):
        self.denied("open_risk_without_position", account=replace(self.account, remaining_open_risk=D("10")))
        self.denied("pending_risk_without_pending_entry", account=replace(self.account, remaining_pending_risk=D("10")))
        self.denied("highwater_below_current_equity", account=replace(self.account, adjusted_highwater_equity=D("499999")))

    def test_nonfinite_and_wrong_numeric_types_are_rejected(self):
        for bad in (D("NaN"), D("sNaN"), D("Infinity"), D("-Infinity"), 500000.0, "500000"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    replace(self.account, equity=bad)
        for bad in (D("NaN"), D("Infinity"), D("-1")):
            with self.assertRaises(ValueError):
                replace(self.estimate, commission_per_lot=bad)
            with self.assertRaises(ValueError):
                replace(self.instrument, tick_size=bad)

    def test_invalid_metadata_and_naive_times_are_rejected(self):
        for changes in (dict(volume_step=D("0")), dict(volume_min=D("101")), dict(volume_max=D("100.005"))):
            with self.assertRaises(ValueError):
                replace(self.instrument, **changes)
        with self.assertRaises(ValueError):
            replace(self.account, entries_today=True)
        with self.assertRaises(ValueError):
            replace(self.estimate, loss_per_lot_to_stop=D("0"))
        with self.assertRaises(ValueError):
            replace(self.quote, timestamp=self.now.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            replace(self.signal, timestamp=self.now.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            replace(self.estimate, timestamp=self.now.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            Limits(per_trade_risk=D("0.01"))

    def test_extreme_finite_inputs_fail_closed_when_unusable(self):
        # Confirmed Decimal overflow in margin-budget division is caught.
        tiny_margin = replace(self.estimate, margin_per_lot=D("1e-1000000"))
        self.denied("numeric_evaluation_failed", estimate=tiny_margin)
        # A large, valid finite loss remains computable but cannot meet min lot.
        large_loss = replace(self.estimate, loss_per_lot_to_stop=D("1e18"))
        self.denied("volume_below_minimum_do_not_round_up", estimate=large_loss)


if __name__ == "__main__":
    unittest.main()
