import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from strategy import Bar, SignalDecision, StrategyConfig, generate_signal


def fixtures():
    as_of = datetime(2026, 1, 16, 12, tzinfo=timezone.utc)
    h1 = []
    for i in range(250):
        p = 100 + i * 0.02
        h1.append(Bar(as_of - timedelta(hours=249-i), p, p+0.02, p-0.02, p))
    m15 = [Bar(as_of - timedelta(minutes=15*(29-i)), 104.9, 105.0, 104.8, 104.9)
           for i in range(30)]
    m15[-1] = Bar(as_of, 104.9, 105.3, 104.85, 105.2)
    return as_of, m15, h1


class StrategyTests(unittest.TestCase):
    def test_valid_buy_is_candidate_not_order(self):
        t, m, h = fixtures()
        s = generate_signal("USDJPY", m, h, t)
        self.assertEqual((s.status, s.direction), ("CANDIDATE", "BUY"))
        self.assertFalse(s.can_send_orders)
        self.assertGreater(s.stop_distance, 0)
        self.assertAlmostEqual(s.target_distance, 1.5*s.stop_distance)

    def test_sell_symmetric(self):
        t, m, h = fixtures()
        def mirror(b):
            return Bar(b.close_time_utc, 220-b.open, 220-b.low, 220-b.high, 220-b.close)
        s = generate_signal("USDJPY", list(map(mirror, m)), list(map(mirror, h)), t)
        self.assertEqual(s.direction, "SELL")

    def test_no_breakout_waits(self):
        t, m, h = fixtures()
        m[-1] = replace(m[-1], close=104.95)
        self.assertEqual(generate_signal("USDJPY", m, h, t).status, "WAIT")

    def test_breakout_uses_previous_bars_only(self):
        t, m, h = fixtures()
        m[-1] = replace(m[-1], high=106.0)
        self.assertEqual(generate_signal("USDJPY", m, h, t).direction, "BUY")

    def test_future_m15_is_rejected(self):
        t, m, h = fixtures()
        m[-1] = replace(m[-1], close_time_utc=t+timedelta(minutes=15))
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "FUTURE_OR_UNCLOSED_BAR")

    def test_h1_lookahead_is_rejected(self):
        t, m, h = fixtures()
        m = [replace(b, close_time_utc=b.close_time_utc-timedelta(minutes=15)) for b in m]
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "H1_LOOKAHEAD")

    def test_naive_timestamp_rejected(self):
        t, m, h = fixtures()
        self.assertEqual(generate_signal("USDJPY", m, h, t.replace(tzinfo=None)).status, "REJECTED")

    def test_nan_rejected(self):
        t, m, h = fixtures()
        m[-1] = replace(m[-1], close=float("nan"))
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "INVALID_PRICE")

    def test_bad_geometry_rejected(self):
        t, m, h = fixtures()
        m[-1] = replace(m[-1], high=104.0)
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "INVALID_OHLC_GEOMETRY")

    def test_gap_waits(self):
        t, m, h = fixtures()
        del m[-5]
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "RECENT_M15_GAP")

    def test_duplicate_rejected(self):
        t, m, h = fixtures()
        m.insert(-1, m[-2])
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "DUPLICATE_OR_UNSORTED_BARS")

    def test_stale_waits(self):
        t, m, h = fixtures()
        self.assertEqual(generate_signal("USDJPY", m, h, t+timedelta(minutes=15)).reason, "STALE_CLOSED_BARS")

    def test_id_deterministic_but_versioned(self):
        t, m, h = fixtures()
        first = generate_signal("USDJPY", m, h, t).signal_id
        self.assertEqual(first, generate_signal("USDJPY", m, h, t).signal_id)
        cfg = StrategyConfig(stop_atr_multiple=2.0)
        self.assertNotEqual(first, generate_signal("USDJPY", m, h, t, cfg).signal_id)

    def test_warmup_not_faked(self):
        t, m, h = fixtures()
        self.assertEqual(generate_signal("USDJPY", m, h[:100], t).reason, "INSUFFICIENT_WARMUP")

    def test_invalid_config_rejected(self):
        t, m, h = fixtures()
        self.assertEqual(generate_signal("USDJPY", m, h, t, StrategyConfig(atr_bars=0)).status, "REJECTED")

    def test_huge_integer_price_rejected_without_overflow(self):
        t, m, h = fixtures()
        m[-1] = replace(m[-1], close=10**1000)
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "INVALID_PRICE")

    def test_finite_but_unsupported_price_magnitude_rejected(self):
        t, m, h = fixtures()
        h = [replace(b, open=1e308, high=1e308, low=1e308, close=1e308) for b in h]
        self.assertEqual(generate_signal("USDJPY", m, h, t).reason, "INVALID_PRICE")

    def test_huge_config_multiplier_rejected_without_overflow(self):
        t, m, h = fixtures()
        self.assertEqual(generate_signal("USDJPY", m, h, t, StrategyConfig(stop_atr_multiple=10**1000)).reason,
                         "INVALID_CONFIGURATION")

    def test_underflow_to_zero_rejected(self):
        t, m, h = fixtures()
        self.assertEqual(generate_signal("USDJPY", m, h, t, StrategyConfig(stop_atr_multiple=5e-324)).reason,
                         "INVALID_NUMERIC_DISTANCE")

    def test_caller_cannot_set_send_permission(self):
        with self.assertRaises(TypeError):
            SignalDecision("CANDIDATE", "not an order", can_send_orders=True)


if __name__ == "__main__":
    unittest.main()
