"""Confidence score for NoWick trades: higher timeframes that offer support add points.

    python3 confidence.py AUDUSD --to 2026.01.01

Trades come from the base timeframe (M15). For each trade, every higher timeframe (M30, H1, H4)
adds 1 point if, at the signal candle's close, it is trending the trade's way and its latest higher
low (long) or lower high (short) is near the no-wick candle (strategy author's rule, 4 Dec 2026). Only
higher-timeframe candles that have already closed by then are used, so nothing looks ahead.
Results are reported per score, before and after spread.
"""
import bisect
from datetime import datetime, timedelta
from nowick import (load_candles, find_trades, all_swings, structure_trend, summarise,
                    load_news, news_blocker)

BAR_MINUTES = {'M15': 15, 'M30': 30, 'H1': 60, 'H4': 240}
TREND = dict(margin=0.0, confirm='hold', hold=4)   # trend rule chosen 4 Dec 2026
TRADE = dict(stop_option=4, min_stop=0.0003, tol=0.00005, sessions=True, no_doji=False, max_age=9)

def parse(t):
    return datetime.strptime(t, '%Y.%m.%d %H:%M')

def load_until(path, end):
    return [c for c in load_candles(path) if c.time < end]

class HigherTimeframe:
    """Trend and structure of a higher timeframe as known at a given moment."""
    def __init__(self, candles, tf, n=3):
        self.n = n
        self.highs, self.lows = all_swings(candles, n)
        self.trend = [tr for tr, _ in structure_trend(candles, n, self.highs, self.lows, **TREND)]
        self.close_times = [parse(c.time) + timedelta(minutes=BAR_MINUTES[tf]) for c in candles]

    def _k(self, moment):
        return bisect.bisect_right(self.close_times, moment) - 1  # last candle closed by `moment`

    def at(self, moment):
        k = self._k(moment)
        return self.trend[k] if k >= 0 else None

    def leg_position(self, moment, direction, price):
        """Where `price` sits in this timeframe's current leg, if it is trending the trade's way:
        0 = at the latest higher low (long) / lower high (short), 1 = at the latest swing extreme.
        None if this timeframe is not trending that way or has no such structure."""
        lvl = self.support(moment, direction)
        if lvl is None:
            return None
        k = self._k(moment)
        opp = self.highs if direction == 'long' else self.lows
        known = opp[:bisect.bisect_right(opp, (k - self.n, float('inf')))]
        if not known:
            return None
        far = known[-1][1]
        rng = (far - lvl) if direction == 'long' else (lvl - far)
        if rng <= 0:
            return None
        return (price - lvl) / rng if direction == 'long' else (lvl - price) / rng

    def support(self, moment, direction):
        """Level the trade can lean on: in an uptrend, the latest known swing low if it is a higher
        low (long); in a downtrend, the latest known swing high if it is a lower high (short)."""
        k = self._k(moment)
        if k < 0:
            return None
        want = 'up' if direction == 'long' else 'down'
        if self.trend[k] != want:
            return None
        sw = self.lows if direction == 'long' else self.highs
        known = sw[:bisect.bisect_right(sw, (k - self.n, float('inf')))]
        if len(known) < 2:
            return None
        prev, last = known[-2][1], known[-1][1]
        if direction == 'long' and last > prev:
            return last
        if direction == 'short' and last < prev:
            return last
        return None

def combined_trends(base, base_tf, htfs, n=3, zone=(-0.1, 1 / 3), use_bounce=True):
    """Per-bar (trend, age) for the base timeframe:
    - the main trend rule (TREND, a break plus a 4-candle hold);
    - plus the bounce entry: where the main rule has no trend yet, a single break of structure
      (no hold) counts if some higher timeframe is trending that way and the base candle sits in
      the bottom part (`zone`) of that timeframe's leg, i.e. near its higher low / lower high."""
    highs, lows = all_swings(base, n)
    main = structure_trend(base, n, highs, lows, **TREND)
    if not use_bounce:
        return main
    fast = structure_trend(base, n, highs, lows, TREND['margin'], 'bos1')
    out = []
    for i, c in enumerate(base):
        tr, age = main[i]
        ftr, fage = fast[i]
        if tr is None and ftr is not None:
            moment = parse(c.time) + timedelta(minutes=BAR_MINUTES[base_tf])
            d = 'long' if ftr == 'up' else 'short'
            price = c.low if d == 'long' else c.high
            for h in htfs.values():
                p = h.leg_position(moment, d, price)
                if p is not None and zone[0] <= p <= zone[1]:
                    tr, age = ftr, fage
                    break
        out.append((tr, age))
    return out

def late_filter(base, base_tf, h4, top=2 / 3):
    """Signal filter: skip if the higher timeframe `h4` trends the trade's way and the signal candle
    is in the top part of its leg (late in the move)."""
    def ok(i, direction):
        c = base[i]
        moment = parse(c.time) + timedelta(minutes=BAR_MINUTES[base_tf])
        price = c.low if direction == 'long' else c.high
        p = h4.leg_position(moment, direction, price)
        return p is None or p < top
    return ok

def score_trades(trades, candles, base_tf, htfs, near=0.0005):
    """+1 per higher timeframe whose trend matches the trade and whose latest higher low (long)
    or lower high (short) is within `near` of the no-wick candle's low (long) or high (short)."""
    for t in trades:
        c = candles[t.signal_index]
        moment = parse(c.time) + timedelta(minutes=BAR_MINUTES[base_tf])
        t.htf = {tf: h.at(moment) for tf, h in htfs.items()}
        t.support = {}
        for tf, h in htfs.items():
            lvl = h.support(moment, t.direction)
            edge = c.low if t.direction == 'long' else c.high
            t.support[tf] = lvl is not None and abs(edge - lvl) <= near
        t.score = sum(t.support.values())
    return trades

def net(trades, spread):
    return sum(t.result_r - spread / (abs(t.stop - t.entry) * 1e4) for t in trades if t.result_r is not None)

def report(trades, label):
    closed = [t for t in trades if t.result_r is not None]
    if not closed:
        print(f'{label:28s}     0 trades')
        return
    s = summarise(closed)
    print(f"{label:28s} {s['trades']:5d} trades  win {s['win_rate']:5.1%}  gross {s['total_r']:+5.0f}R  "
          f"net@0.9 {net(closed, 0.9):+5.0f}R ({net(closed, 0.9) / len(closed):+.3f}/trade)  "
          f"net@1.3 {net(closed, 1.3):+5.0f}R")

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('pair')
    ap.add_argument('--data', default='data')
    ap.add_argument('--base', default='M15')
    ap.add_argument('--htf', default='M30,H1,H4')
    ap.add_argument('--from', dest='start', default='2024.01.01')
    ap.add_argument('--to', default='2026.01.01', help='exclusive; keep later data for out-of-sample checks')
    ap.add_argument('--near', type=float, default=5, help='pips: how close the no-wick candle must come to the level')
    ap.add_argument('--news', default='data/news/forexfactory_calendar.csv')
    args = ap.parse_args()
    base = load_until(f'{args.data}/{args.pair}_{args.base}.csv', args.to)
    htfs = {tf: HigherTimeframe(load_until(f'{args.data}/{args.pair}_{tf}.csv', args.to), tf)
            for tf in args.htf.split(',')}
    events = load_news(args.news, {args.pair[:3], args.pair[3:]}) if args.news else None
    trades = find_trades(base, n=3, blocked=news_blocker(events, BAR_MINUTES[args.base]) if events else None,
                         **TRADE, **TREND)
    trades = [t for t in trades if base[t.signal_index].time >= args.start]
    score_trades(trades, base, args.base, htfs, near=args.near / 1e4)
    print(f'{args.pair} {args.base}, {args.start} to {args.to} (exclusive)')
    report(trades, 'all trades')
    for sc in range(len(htfs) + 1):
        report([t for t in trades if t.score == sc], f'score {sc}')
    for sc in range(1, len(htfs) + 1):
        report([t for t in trades if t.score >= sc], f'score {sc} or more')
    for tf in htfs:
        report([t for t in trades if t.support[tf]], f'{tf} support near')

if __name__ == '__main__':
    main()
