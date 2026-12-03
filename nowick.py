"""NoWick backtest (draft). Standard library only.

Rules as the strategy author described them on 2 Dec 2026:
- Swing structure with 3 bars on each side.
- No-wick candle: the wick against the trend is absent.
- Entry: retrace to the no-wick candle's open within 9 bars; trade with the trend.
- Imbalance, pre-entry, timeframes, sessions and news filters are NOT implemented yet.

Judgement calls made here, to be confirmed by the strategy author:
- Stop option 1 uses the nearest confirmed swing high above the entry (short) or swing low
  below it (long). The no-wick candle's own high is the entry, so "most recent high" can't be used.
- Stop option 2 uses the candle before the entry bar, plus padding.
- Target is 1:1 from the stop. The "far stop" rule is not implemented.
- If one bar hits both stop and target, the stop is taken first (conservative).
Results are in R (1R = the stop distance), so no pip values or account currency are needed.
"""
import csv
from collections import namedtuple

Candle = namedtuple('Candle', 'time open high low close')

class Trade:
    def __init__(self, direction, entry_index, entry, stop, target, signal_index):
        self.direction = direction
        self.entry_index = entry_index
        self.entry = entry
        self.stop = stop
        self.target = target
        self.signal_index = signal_index
        self.result_r = None
        self.exit_index = None

def load_candles(path):
    """Read MT4 history (no header: date, time, open, high, low, close, volume, tab or comma separated)
    or a CSV with a header row containing Open, High, Low, Close."""
    rows = []
    with open(path, newline='') as f:
        sample = f.read()
    delim = '\t' if '\t' in sample.split('\n')[0] else ','
    lines = [r for r in csv.reader(sample.splitlines(), delimiter=delim) if r]
    header = None
    if lines and not lines[0][0][:1].isdigit():
        header = [h.strip().lower() for h in lines[0]]
        lines = lines[1:]
    for r in lines:
        if header:
            get = lambda name: float(r[header.index(name)])
            time = r[header.index('date')] if 'date' in header else None
            rows.append(Candle(time, get('open'), get('high'), get('low'), get('close')))
        else:
            rows.append(Candle(r[0] + ' ' + r[1], float(r[2]), float(r[3]), float(r[4]), float(r[5])))
    return rows

def swing_points(candles, n, upto):
    """Swing highs and lows confirmed by bar `upto`: a bar whose high (low) is strictly
    greater (lower) than the n bars on each side. A swing at i is only known at i + n."""
    highs, lows = [], []
    for i in range(n, len(candles)):
        if i + n > upto:
            break
        window = candles[i - n:i + n + 1]
        hi = candles[i].high
        if all(hi > w.high for k, w in enumerate(window) if k != n):
            highs.append((i, hi))
        lo = candles[i].low
        if all(lo < w.low for k, w in enumerate(window) if k != n):
            lows.append((i, lo))
    return highs, lows

def trend_at(candles, t, n):
    highs, lows = swing_points(candles, n, t)
    if len(highs) < 2 or len(lows) < 2:
        return None
    if highs[-1][1] < highs[-2][1] and lows[-1][1] < lows[-2][1]:
        return 'down'
    if highs[-1][1] > highs[-2][1] and lows[-1][1] > lows[-2][1]:
        return 'up'
    return None

def _entry_stop(direction, candles, j, entry, stop_option, pad, highs, lows):
    if direction == 'short':
        if stop_option == 1:
            above = [p for _, p in highs if p > entry]
            if not above:
                return None
            stop = min(above) + pad
        else:
            stop = candles[j - 1].high + pad
        return stop if stop > entry else None
    else:
        if stop_option == 1:
            below = [p for _, p in lows if p < entry]
            if not below:
                return None
            stop = max(below) - pad
        else:
            stop = candles[j - 1].low - pad
        return stop if stop < entry else None

def find_trades(candles, n=3, stop_option=1, pad=0.0, max_wait=9):
    trades = []
    t = 2 * n
    while t < len(candles):
        c = candles[t]
        trend = trend_at(candles, t, n)
        if trend is None:
            t += 1
            continue
        highs, lows = swing_points(candles, n, t)
        if trend == 'down' and c.close < c.open and c.open >= c.high and c.low < lows[-1][1]:
            direction, level = 'short', c.open
        elif trend == 'up' and c.close > c.open and c.open <= c.low and c.high > highs[-1][1]:
            direction, level = 'long', c.open
        else:
            t += 1
            continue
        j = None
        for k in range(t + 1, min(t + max_wait, len(candles) - 1) + 1):
            hit = candles[k].high >= level if direction == 'short' else candles[k].low <= level
            if hit:
                j = k
                break
        if j is None:
            t += 1
            continue
        highs_j, lows_j = swing_points(candles, n, j)
        stop = _entry_stop(direction, candles, j, level, stop_option, pad, highs_j, lows_j)
        if stop is None:
            t += 1
            continue
        risk = abs(stop - level)
        target = level - risk if direction == 'short' else level + risk
        trade = Trade(direction, j, level, stop, target, t)
        simulate([trade], candles)
        trades.append(trade)
        t = (trade.exit_index or j) + 1
    return trades

def simulate(trades, candles):
    for tr in trades:
        risk = abs(tr.stop - tr.entry)
        for k in range(tr.entry_index, len(candles)):
            c = candles[k]
            if tr.direction == 'short':
                if c.high >= tr.stop:
                    tr.result_r, tr.exit_index = -1.0, k
                    break
                if c.low <= tr.target:
                    tr.result_r, tr.exit_index = (tr.entry - tr.target) / risk, k
                    break
            else:
                if c.low <= tr.stop:
                    tr.result_r, tr.exit_index = -1.0, k
                    break
                if c.high >= tr.target:
                    tr.result_r, tr.exit_index = (tr.target - tr.entry) / risk, k
                    break
    return trades

def summarise(trades):
    closed = [t for t in trades if t.result_r is not None]
    wins = [t for t in closed if t.result_r > 0]
    equity, peak, max_dd = 0.0, 0.0, 0.0
    for t in closed:
        equity += t.result_r
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return {
        'trades': len(closed),
        'wins': len(wins),
        'win_rate': (len(wins) / len(closed)) if closed else None,
        'total_r': equity,
        'max_drawdown_r': max_dd,
    }

def main():
    import argparse
    ap = argparse.ArgumentParser(description='NoWick backtest on one candle file (MT4 export or CSV with header).')
    ap.add_argument('path')
    ap.add_argument('--swing-bars', type=int, default=3)
    ap.add_argument('--stop', type=int, choices=[1, 2], default=1)
    ap.add_argument('--pad', type=float, default=0.0, help='breathing room in price units')
    args = ap.parse_args()
    candles = load_candles(args.path)
    trades = find_trades(candles, n=args.swing_bars, stop_option=args.stop, pad=args.pad)
    s = summarise(trades)
    print(f"candles={len(candles)} trades={s['trades']} wins={s['wins']} "
          f"win_rate={s['win_rate'] if s['win_rate'] is None else round(s['win_rate'], 3)} "
          f"total_R={round(s['total_r'], 2)} max_drawdown_R={round(s['max_drawdown_r'], 2)}")

if __name__ == '__main__':
    main()
