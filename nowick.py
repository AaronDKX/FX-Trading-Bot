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
import bisect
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

def all_swings(candles, n):
    """Every swing high and low as (index, price): a bar whose high (low) is strictly greater
    (lower) than the n bars on each side. A swing at i is only known at bar i + n."""
    highs, lows = [], []
    for i in range(n, len(candles) - n):
        window = candles[i - n:i + n + 1]
        hi = candles[i].high
        if all(hi > w.high for k, w in enumerate(window) if k != n):
            highs.append((i, hi))
        lo = candles[i].low
        if all(lo < w.low for k, w in enumerate(window) if k != n):
            lows.append((i, lo))
    return highs, lows

def _confirmed(swings, n, upto):
    """Swings known by bar `upto` (swings must be sorted by index)."""
    return swings[:bisect.bisect_right(swings, (upto - n, float('inf')))]

def swing_points(candles, n, upto):
    """Swing highs and lows confirmed by bar `upto`."""
    highs, lows = all_swings(candles, n)
    return _confirmed(highs, n, upto), _confirmed(lows, n, upto)

def _trend(highs, lows):
    if len(highs) < 2 or len(lows) < 2:
        return None
    if highs[-1][1] < highs[-2][1] and lows[-1][1] < lows[-2][1]:
        return 'down'
    if highs[-1][1] > highs[-2][1] and lows[-1][1] > lows[-2][1]:
        return 'up'
    return None

def trend_at(candles, t, n):
    return _trend(*swing_points(candles, n, t))

def structure_trend(candles, n, highs, lows, margin=0.0, confirm='bos1', hold=6, rr=1.0,
                trends=None, signal_filter=None, manage=False):
    """Trend and trend age for every bar, using only what is known at that bar's close.

    - Starts when the last two confirmed swing highs and lows are both higher (up) or both lower
      (down), each by at least `margin`.
    - A break of structure (BOS) is a close beyond the last confirmed swing against the trend by at
      least `margin` (in a downtrend, a close above the last swing high + margin).
    - confirm='bos1': the first BOS flips the trend.
      confirm='bos2': the first BOS starts a transition; the trend flips on a second BOS in the same
        direction (a close beyond a swing that formed after the first BOS). A BOS the other way first
        cancels the transition and the old trend continues.
      confirm='hold': after the first BOS, the trend flips if the next `hold` candles all close beyond
        the broken level; a close back through it cancels the transition.
    - During a transition the trend is None (no trades).
    - age = bars since the trend last made a new extreme (highest high in an uptrend, lowest low in a
      downtrend).
    Returns a list of (trend, age)."""
    out = []
    trend, ext, ext_i = None, None, None
    pend = None  # (new_trend, bos_bar, level) while a flip is being confirmed
    hi_k = lo_k = 0
    def extreme(direction, start, t):
        rng = range(start, t + 1)
        if direction == 'up':
            k = max(rng, key=lambda q: candles[q].high)
            return candles[k].high, k
        k = min(rng, key=lambda q: candles[q].low)
        return candles[k].low, k
    for t, c in enumerate(candles):
        while hi_k < len(highs) and highs[hi_k][0] + n <= t:
            hi_k += 1
        while lo_k < len(lows) and lows[lo_k][0] + n <= t:
            lo_k += 1
        H, L = highs[:hi_k][-2:], lows[:lo_k][-2:]
        if trend is None and pend is None:
            if len(H) == 2 and len(L) == 2:
                if H[1][1] > H[0][1] + margin and L[1][1] > L[0][1] + margin:
                    trend = 'up'
                elif H[1][1] < H[0][1] - margin and L[1][1] < L[0][1] - margin:
                    trend = 'down'
                if trend:
                    ext, ext_i = extreme(trend, min(H[0][0], L[0][0]), t)
        elif pend is None:
            bos_down = trend == 'up' and L and c.close < L[-1][1] - margin
            bos_up = trend == 'down' and H and c.close > H[-1][1] + margin
            if bos_down or bos_up:
                new = 'down' if bos_down else 'up'
                level = L[-1][1] if bos_down else H[-1][1]
                if confirm == 'bos1':
                    trend = new
                    ext, ext_i = extreme(new, (H[-1][0] if new == 'down' else L[-1][0]), t)
                else:
                    pend = (new, t, level, trend)
                    trend = None
            elif trend == 'up' and c.high > ext:
                ext, ext_i = c.high, t
            elif trend == 'down' and c.low < ext:
                ext, ext_i = c.low, t
        else:
            new, bos_t, level, old = pend
            if confirm == 'bos2':
                later_H = [h for h in H if h[0] > bos_t]
                later_L = [l for l in L if l[0] > bos_t]
                if new == 'up':
                    done = later_H and c.close > later_H[-1][1] + margin
                    cancel = L and c.close < L[-1][1] - margin
                else:
                    done = later_L and c.close < later_L[-1][1] - margin
                    cancel = H and c.close > H[-1][1] + margin
            else:  # hold
                back = c.close < level if new == 'up' else c.close > level
                cancel = back
                done = not back and t - bos_t >= hold
            if cancel:
                trend, pend = old, None
                # the old trend resumes; its extreme may have been extended meanwhile
                if old == 'up' and max(candles[q].high for q in range(bos_t, t + 1)) > ext:
                    ext, ext_i = extreme('up', bos_t, t)
                if old == 'down' and min(candles[q].low for q in range(bos_t, t + 1)) < ext:
                    ext, ext_i = extreme('down', bos_t, t)
            elif done:
                trend, pend = new, None
                ext, ext_i = extreme(new, bos_t, t)
        out.append((trend, None if trend is None else t - ext_i))
    return out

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

def leg_stop(direction, entry, highs, lows, min_stop, pad):
    """Stop option 3: the swing that started the current leg (last swing low for a long,
    last swing high for a short). If that is closer than min_stop to the entry, step back to
    the previous leg's swing, and so on. Returns (stop, swing index) or (None, None)."""
    swings = lows if direction == 'long' else highs
    for i, p in reversed(swings):
        stop = p - pad if direction == 'long' else p + pad
        dist = entry - stop if direction == 'long' else stop - entry
        if dist >= max(min_stop, 1e-12):
            return stop, i
    return None, None

# Trading windows in New York time (the data's clock), confirmed by the strategy author 3 Dec 2026:
# trade late Asia 00:00-03:00, London 03:00-08:00, NY 08:00-14:00; avoid NYSE open 09:00-10:30,
# late NY 14:00-17:00, first 3 hours of Asia 17:00-20:00, and Asia 20:00-00:00.
SESSION_WINDOWS = [(0, 9 * 60), (10 * 60 + 30, 14 * 60)]  # minutes after NY midnight, [start, end)

def in_session(time_str):
    """True if a bar starting at time_str ('YYYY.MM.DD HH:MM', New York) is in a trading window."""
    hh, mm = time_str[-5:].split(':')
    m = int(hh) * 60 + int(mm)
    return any(a <= m < b for a, b in SESSION_WINDOWS)

def load_news(path, currencies, impact='High'):
    """Event times (New York, naive) from a Forex Factory calendar CSV with UTC times
    (columns date, time, currency, impact, event; date like 'Fri Jan 5 2024', time '13:30').
    All-day and tentative events are skipped because they have no time."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    ny = ZoneInfo('America/New_York')
    out = []
    with open(path, newline='', encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['currency'] not in currencies or r['impact'] != impact or ':' not in r['time']:
                continue
            t = datetime.strptime(r['date'] + ' ' + r['time'], '%a %b %d %Y %H:%M').replace(tzinfo=timezone.utc)
            out.append(t.astimezone(ny).replace(tzinfo=None))
    return sorted(set(out))

def news_blocker(events, bar_minutes, before=60, after=60):
    """Function time_str -> True if a bar starting then overlaps [event - before, event + after]."""
    from datetime import datetime, timedelta
    b, a, bar = timedelta(minutes=before), timedelta(minutes=after), timedelta(minutes=bar_minutes)
    def blocked(time_str):
        start = datetime.strptime(time_str, '%Y.%m.%d %H:%M')
        k = bisect.bisect_right(events, start - a)  # first event whose window ends after this bar starts
        return k < len(events) and events[k] - b < start + bar
    return blocked

def pullback_stop(direction, candles, t, entry, highs, lows, min_stop, pad, skip_current=True):
    """Stop option 4: the most recent small retracement inside the current leg.
    For a short, the retracement highs are the highest high between each pair of consecutive
    confirmed swing lows, and between the last swing low and the signal bar t. The newest one that
    is at least min_stop above the entry is used (mirror image for a long).
    skip_current: ignore the retracement after the last swing low, which the no-wick candle is still
    part of, and use the last completed one (strategy author's call, 4 Dec 2026).
    Returns (stop, bar index) or (None, None)."""
    turns = lows if direction == 'short' else highs  # swings in the trend direction
    if not turns:
        return None, None
    bounds = [i for i, _ in turns] + [t + 1]
    segments = list(zip(bounds, bounds[1:]))
    if skip_current:
        segments = segments[:-1]  # the retracement the no-wick candle is still part of
    for a, b in reversed(segments):
        if b - a < 2:
            continue
        rng = range(a + 1, b)
        if direction == 'short':
            k = max(rng, key=lambda i: candles[i].high)
            stop = candles[k].high + pad
            dist = stop - entry
        else:
            k = min(rng, key=lambda i: candles[i].low)
            stop = candles[k].low - pad
            dist = entry - stop
        if dist >= max(min_stop, 1e-12):
            return stop, k
    return None, None

def swing_stop(direction, entry, highs, lows, min_stop, pad, cluster=0.0002, lookback=12):
    """Stop option 5 (from the strategy author's own picks, 4 Dec 2026): the nearest recent
    confirmed swing beyond the entry that is at least min_stop away. If other swings sit within
    `cluster` beyond it (the same zone), the stop goes past the furthest of them.
    Returns (stop, None) or (None, None)."""
    sw = lows if direction == 'long' else highs
    levels = sorted({p for _, p in sw[-lookback:] if (p < entry if direction == 'long' else p > entry)},
                    key=lambda p: abs(p - entry))
    levels = [p for p in levels if abs(p - entry) >= min_stop]
    if not levels:
        return None, None
    stop = levels[0]
    for p in levels[1:]:
        if abs(p - stop) <= cluster:
            stop = p
        else:
            break
    return (stop - pad if direction == 'long' else stop + pad), None

def find_trades(candles, n=3, stop_option=1, pad=0.0, max_wait=9, tol=0.0, min_stop=0.0, max_age=9, sessions=False, blocked=None, no_doji=True,
                margin=0.0, confirm='bos1', hold=6, rr=1.0,
                trends=None, signal_filter=None, manage=False,
                lookback=6, offset=0.0, min_away=0.0, max_hold=None, minutes=None):
    """tol: largest wick (price units) still counted as 'no wick'.
    min_stop: smallest stop distance (price units) for stop option 3.
    max_age: skip signals when the trend has made no new extreme for more than this many bars.
    sessions: only take trades whose entry bar starts inside SESSION_WINDOWS.
    blocked: optional function time_str -> bool; skip trades whose entry bar it blocks (news).
    no_doji: skip no-wick candles whose remaining shadow is longer than the body (doji-like).
    trends: optional precomputed list of (trend, age) per bar, replacing structure_trend.
    signal_filter: optional function (bar index, direction) -> bool; False skips the signal.
    manage: apply trade management on conflicting no-wick candles (see simulate).
    stop option 6: highest high (short) / lowest low (long) of the `lookback` candles before entry,
    at least min_stop away.
    offset: place the limit order this far short of the no-wick open, so it fills sooner.
    min_away: price must first travel this far from the order price before the retrace counts.
    max_hold, minutes: see simulate."""
    trades = []
    all_highs, all_lows = all_swings(candles, n)
    if trends is None:
        trends = structure_trend(candles, n, all_highs, all_lows, margin, confirm, hold)
    t = 2 * n
    while t < len(candles):
        c = candles[t]
        highs, lows = _confirmed(all_highs, n, t), _confirmed(all_lows, n, t)
        trend, age = trends[t]
        if trend is None or age > max_age:
            t += 1
            continue
        if trend == 'down' and c.close < c.open and c.high - c.open <= tol and (no_doji is False or c.close - c.low <= c.open - c.close):
            direction, level = 'short', c.open
        elif trend == 'up' and c.close > c.open and c.open - c.low <= tol and (no_doji is False or c.high - c.close <= c.close - c.open):
            direction, level = 'long', c.open
        else:
            t += 1
            continue
        if signal_filter is not None and not signal_filter(t, direction):
            t += 1
            continue
        level += offset if direction == 'long' else -offset
        j = None
        for k in range(t + 1, min(t + max_wait, len(candles) - 1) + 1):
            hit = candles[k].high >= level if direction == 'short' else candles[k].low <= level
            if hit:
                j = k
                break
        if j is not None and min_away > 0:
            before = candles[t:j]
            away = (max(x.high for x in before) - level) if direction == 'long' else (level - min(x.low for x in before))
            if away < min_away:
                j = None
        if j is None or (sessions and not in_session(candles[j].time)) or (blocked and blocked(candles[j].time)):
            t += 1
            continue
        stop_swing = None
        if stop_option == 3:
            stop, stop_swing = leg_stop(direction, level, highs, lows, min_stop, pad)
        elif stop_option == 5:
            stop, stop_swing = swing_stop(direction, level, highs, lows, min_stop, pad)
        elif stop_option == 6:
            recent = candles[max(0, j - lookback):j]
            if direction == 'short':
                stop = level + max(max(x.high for x in recent) - level, min_stop) + pad
            else:
                stop = level - max(level - min(x.low for x in recent), min_stop) - pad
        elif stop_option == 4:
            stop, stop_swing = pullback_stop(direction, candles, t, level, highs, lows, min_stop, pad)
        else:
            highs_j, lows_j = _confirmed(all_highs, n, j), _confirmed(all_lows, n, j)
            stop = _entry_stop(direction, candles, j, level, stop_option, pad, highs_j, lows_j)
        if stop is None:
            t += 1
            continue
        risk = abs(stop - level)
        target = level - risk * rr if direction == 'short' else level + risk * rr
        trade = Trade(direction, j, level, stop, target, t)
        trade.stop_swing = stop_swing
        simulate([trade], candles, manage=manage, tol=tol, max_hold=max_hold, minutes=minutes)
        trades.append(trade)
        t = (trade.exit_index or j) + 1
    return trades

def is_no_wick(c, direction, tol):
    """No-wick candle in `direction`: a bearish candle opening at its high (short) or a bullish
    candle opening at its low (long), within `tol`."""
    if direction == 'short':
        return c.close < c.open and c.high - c.open <= tol
    return c.close > c.open and c.open - c.low <= tol

def _entry_bar(tr, bar, minutes):
    """What happened after the fill on the entry candle: 'stop', 'target' or None.
    A target only counts if it was reached after the fill: either a later minute reached it, or
    the fill minute (or, without minute data, the candle) closed beyond it."""
    short = tr.direction == 'short'
    filled = False
    for x in (minutes or [bar]):
        first = not filled
        if first and not (x.high >= tr.entry if short else x.low <= tr.entry):
            continue
        filled = True
        if (x.high >= tr.stop) if short else (x.low <= tr.stop):
            return 'stop'
        reach = x.close if first else (x.low if short else x.high)
        if (reach <= tr.target) if short else (reach >= tr.target):
            return 'target'
    return None

def simulate(trades, candles, manage=False, tol=0.0, max_hold=None, minutes=None):
    """Walk each trade forward until the stop or target is hit (stop first if both on one bar).
    manage: trade management from the rules draft (judgement call 7). When a conflicting no-wick
    candle closes (a no-wick in the opposite direction), exit at its close if that is in profit;
    otherwise move the target to break-even. Sets result_r, exit_index and exit_reason.
    max_hold: close at the close of the max_hold-th candle after entry if neither level was hit.
    minutes: optional function bar index -> 1-minute candles, to order events on the entry candle."""
    for tr in trades:
        risk = abs(tr.stop - tr.entry)
        target = tr.target
        tr.exit_reason = None
        for k in range(tr.entry_index, len(candles)):
            c = candles[k]
            if k == tr.entry_index:
                hit = _entry_bar(tr, c, minutes(k) if minutes else None)
                if hit:
                    tr.result_r = -1.0 if hit == 'stop' else abs(tr.target - tr.entry) / risk
                    tr.exit_index, tr.exit_reason = k, hit
                    break
            elif tr.direction == 'short':
                if c.high >= tr.stop:
                    tr.result_r, tr.exit_index, tr.exit_reason = -1.0, k, 'stop'
                    break
                if c.low <= target:
                    tr.result_r, tr.exit_index = (tr.entry - target) / risk, k
                    tr.exit_reason = 'target' if target == tr.target else 'breakeven'
                    break
            elif tr.direction == 'long':
                if c.low <= tr.stop:
                    tr.result_r, tr.exit_index, tr.exit_reason = -1.0, k, 'stop'
                    break
                if c.high >= target:
                    tr.result_r, tr.exit_index = (target - tr.entry) / risk, k
                    tr.exit_reason = 'target' if target == tr.target else 'breakeven'
                    break
            if manage and is_no_wick(c, 'long' if tr.direction == 'short' else 'short', tol):
                gain = (tr.entry - c.close) if tr.direction == 'short' else (c.close - tr.entry)
                if gain > 0:
                    tr.result_r, tr.exit_index, tr.exit_reason = gain / risk, k, 'conflict'
                    break
                target = tr.entry
            if max_hold is not None and k - tr.entry_index >= max_hold:
                gain = (tr.entry - c.close) if tr.direction == 'short' else (c.close - tr.entry)
                tr.result_r, tr.exit_index, tr.exit_reason = gain / risk, k, 'time'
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
    ap.add_argument('--stop', type=int, choices=[1, 2, 3, 4, 5], default=1)
    ap.add_argument('--pad', type=float, default=0.0, help='breathing room in price units')
    ap.add_argument('--min-stop', type=float, default=0.0, help='stop option 3: smallest stop distance in price units')
    ap.add_argument('--sessions', action='store_true', help='only trade inside the session windows')
    ap.add_argument('--max-age', type=int, default=9, help='skip if the trend made no new extreme for this many bars')
    ap.add_argument('--tol', type=float, default=0.00005, help='largest wick still counted as no wick, in price units')
    args = ap.parse_args()
    candles = load_candles(args.path)
    trades = find_trades(candles, n=args.swing_bars, stop_option=args.stop, pad=args.pad, tol=args.tol, min_stop=args.min_stop, max_age=args.max_age, sessions=args.sessions)
    s = summarise(trades)
    print(f"candles={len(candles)} trades={s['trades']} wins={s['wins']} "
          f"win_rate={s['win_rate'] if s['win_rate'] is None else round(s['win_rate'], 3)} "
          f"total_R={round(s['total_r'], 2)} max_drawdown_R={round(s['max_drawdown_r'], 2)}")

if __name__ == '__main__':
    main()
