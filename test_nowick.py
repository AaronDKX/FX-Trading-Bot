import unittest, os, tempfile
from nowick import (Candle, Trade, swing_points, trend_at, find_trades, load_candles, simulate, summarise)

def path_candles(pivots, wick=0.02):
    """Build candles along straight lines between (index, price) pivots.
    Only pivot candles get a wick, so swing highs and lows are unique."""
    out = []
    prev = pivots[0][1]
    pivot_idx = {i: p for i, p in pivots}
    for (i0, p0), (i1, p1) in zip(pivots, pivots[1:]):
        for k in range(i0 + 1, i1 + 1):
            cl = p0 + (p1 - p0) * (k - i0) / (i1 - i0)
            o = prev
            h, l = max(o, cl), min(o, cl)
            if k == i1 and p1 > p0:
                h += wick          # swing high candidate
            if k == i1 and p1 < p0:
                l -= wick          # swing low candidate
            out.append(Candle(None, o, h, l, cl))
            prev = cl
    return out

# Downtrend: highs 8.5 (idx 6) then 7.5 (idx 12); lows 7 (idx 3), 6 (idx 9), 5.5 (idx 15).
# Price rallies to 6.5 at idx 18, then the no-wick candle at idx 19 opens at 6.5 (its high)
# and closes at 5.0, a lower low below 5.5.
PIVOTS = [(0, 10), (3, 7), (6, 8.5), (9, 6), (12, 7.5), (15, 5.5), (18, 6.5)]

def short_setup(extra_flat=0, retrace_to=6.5):
    candles = path_candles(PIVOTS)
    # no-wick bearish candle: open == high == 6.5, close 5.0 (lower low)
    candles.append(Candle(None, 6.5, 6.5, 4.98, 5.0))
    # optional quiet bars below the low, then the retrace back to the open
    candles += [Candle(None, 5.0, 5.05, 4.95, 5.0)] * extra_flat
    candles.append(Candle(None, 5.0, retrace_to + 0.05, 4.95, retrace_to))
    return candles

class SwingTests(unittest.TestCase):
    def test_swing_high_needs_three_bars_each_side_and_is_confirmed_late(self):
        highs = [1, 2, 3, 9, 3, 2, 1, 2, 2, 2]
        candles = [Candle(None, h - 0.5, h, h - 1, h - 0.5) for h in highs]
        found_highs, _ = swing_points(candles, n=3, upto=len(candles) - 1)
        self.assertEqual([i for i, _ in found_highs], [3])
        early_highs, _ = swing_points(candles, n=3, upto=5)
        self.assertEqual(early_highs, [])

class TrendTests(unittest.TestCase):
    def test_downtrend_is_lower_highs_and_lower_lows(self):
        candles = path_candles(PIVOTS)
        self.assertEqual(trend_at(candles, len(candles) - 1, n=3), 'down')

class NoWickTests(unittest.TestCase):
    def test_short_setup_enters_on_retrace_to_open(self):
        trades = find_trades(short_setup(), n=3, stop_option=1, pad=0.0)
        self.assertEqual(len(trades), 1)
        t = trades[0]
        self.assertEqual(t.direction, 'short')
        self.assertEqual(t.entry, 6.5)
        self.assertAlmostEqual(t.stop, 7.52)   # nearest structure high above entry (7.5 plus 0.02 wick)
        self.assertAlmostEqual(t.target, 5.48) # 1:1 from the stop

    def test_no_entry_when_retrace_takes_more_than_nine_bars(self):
        self.assertEqual(find_trades(short_setup(extra_flat=10), n=3, stop_option=1, pad=0.0), [])

class OutcomeTests(unittest.TestCase):
    def test_one_to_one_target(self):
        candles = [Candle(None, 100, 100, 99, 99), Candle(None, 99, 101, 98, 98.5), Candle(None, 98.5, 99, 97, 97)]
        t = Trade('short', 0, 100.0, 102.0, 98.0, 0)
        simulate([t], candles)
        self.assertEqual(t.result_r, 1.0)

    def test_stop_first_when_one_bar_hits_both(self):
        candles = [Candle(None, 100, 100, 99, 99), Candle(None, 99, 102.5, 97.5, 98)]
        t = Trade('short', 0, 100.0, 102.0, 98.0, 0)
        simulate([t], candles)
        self.assertEqual(t.result_r, -1.0)

class DataTests(unittest.TestCase):
    def test_load_mt4_export_format(self):
        with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False) as f:
            f.write('2026.01.02\t09:00\t1.10\t1.12\t1.09\t1.11\t100\n')
            f.write('2026.01.02\t09:15\t1.11\t1.13\t1.10\t1.12\t90\n')
            name = f.name
        try:
            candles = load_candles(name)
        finally:
            os.unlink(name)
        self.assertEqual(len(candles), 2)
        self.assertEqual((candles[0].open, candles[0].high, candles[0].low, candles[0].close), (1.10, 1.12, 1.09, 1.11))

class SummaryTests(unittest.TestCase):
    def test_counts_and_drawdown(self):
        ts = []
        for r in [1, -1, -1, 1, 1]:
            t = Trade('short', 0, 1, 2, 0, 0)
            t.result_r = r
            ts.append(t)
        s = summarise(ts)
        self.assertEqual(s['trades'], 5)
        self.assertEqual(s['wins'], 3)
        self.assertAlmostEqual(s['total_r'], 1.0)
        self.assertAlmostEqual(s['max_drawdown_r'], 2.0)

def short_trade():
    return Trade('short', 0, 10.0, 11.0, 9.0, 0)

class FillTests(unittest.TestCase):
    """A limit order fills partway through its candle: only what happens after the fill counts."""
    def test_target_seen_on_the_entry_candle_is_not_counted_unless_the_close_proves_it(self):
        bars = [Candle(None, 9.5, 10.1, 8.9, 9.8), Candle(None, 9.8, 11.2, 9.7, 11.0)]
        t, = simulate([short_trade()], bars)
        self.assertEqual((t.result_r, t.exit_index), (-1.0, 1))
        t, = simulate([short_trade()], [Candle(None, 9.5, 10.1, 8.7, 8.8)])
        self.assertEqual((t.result_r, t.exit_index), (1.0, 0))

    def test_minute_data_settles_the_order_inside_the_entry_candle(self):
        bars = [Candle(None, 9.5, 10.1, 8.9, 9.8), Candle(None, 9.8, 11.2, 9.7, 11.0)]
        low_first = [Candle(None, 9.5, 9.5, 8.9, 9.0), Candle(None, 9.0, 10.1, 9.0, 9.8)]
        fill_first = [Candle(None, 9.5, 10.1, 9.5, 10.0), Candle(None, 10.0, 10.0, 8.9, 9.8)]
        t, = simulate([short_trade()], bars, minutes=lambda k: low_first)
        self.assertEqual(t.result_r, -1.0)
        t, = simulate([short_trade()], bars, minutes=lambda k: fill_first)
        self.assertEqual((t.result_r, t.exit_index), (1.0, 0))

    def test_time_exit_closes_at_the_last_allowed_candle(self):
        flat = Candle(None, 10.0, 10.1, 9.6, 9.75)
        t, = simulate([short_trade()], [flat] * 5, max_hold=3)
        self.assertEqual((t.result_r, t.exit_index, t.exit_reason), (0.25, 3, 'time'))

class AaronRuleTests(unittest.TestCase):
    def test_stop_option_6_is_the_extreme_before_entry_with_a_minimum_size(self):
        candles = short_setup(extra_flat=2)
        t, = find_trades(candles, stop_option=6, lookback=3, min_stop=0.5)
        self.assertEqual(t.stop, 7.0)             # high of the 3 candles before entry is 6.5: floor applies
        t, = find_trades(candles, stop_option=6, lookback=6, min_stop=0.01)
        self.assertAlmostEqual(t.stop, max(c.high for c in candles[t.entry_index - 6:t.entry_index]))

    def test_offset_fills_short_of_the_open(self):
        candles = short_setup(retrace_to=6.3)      # reaches 6.35, not the 6.5 open
        self.assertEqual(find_trades(candles), [])
        t, = find_trades(candles, offset=0.2)
        self.assertAlmostEqual(t.entry, 6.3)

    def test_price_must_move_away_before_the_retrace_counts(self):
        candles = short_setup()                    # moves 1.52 below the open first
        self.assertEqual(len(find_trades(candles, min_away=1.5)), 1)
        self.assertEqual(find_trades(candles, min_away=1.6), [])

if __name__ == '__main__':
    unittest.main()
