"""Build a trade viewer (HTML page + one JSON file per timeframe) from NoWick backtest results.

    python3 viz.py AUDUSD --out data/viz --min-stop 0.0003

Each trade carries a window of candles around it, the swings the code knew at the signal bar,
the trend's newest extreme and break level, and the swing used for the stop.
"""
import json
import os
from nowick import (load_candles, find_trades, all_swings, _confirmed, summarise, structure_trend,
                    load_news, news_blocker)

TIMEFRAMES = ['M15', 'M30', 'H1', 'H4']
BAR_MINUTES = {'M15': 15, 'M30': 30, 'H1': 60, 'H4': 240}
BEFORE, AFTER, MAX_BARS = 50, 8, 220
SCALE = 100000  # prices stored as integer points

def trade_record(candles, tr, highs_all, lows_all, n, trends):
    t, j, x = tr.signal_index, tr.entry_index, tr.exit_index
    end = x if x is not None else len(candles) - 1
    lo = max(0, t - BEFORE)
    hi = min(len(candles) - 1, end + AFTER)
    if hi - lo + 1 > MAX_BARS:
        hi = lo + MAX_BARS - 1
    highs, lows = _confirmed(highs_all, n, t), _confirmed(lows_all, n, t)
    p = lambda v: round(v * SCALE)
    win = lambda sw: [[i - lo, p(v)] for i, v in sw if lo <= i <= hi]
    return {
        'dir': tr.direction,
        't0': candles[lo].time,
        'times': [c.time for c in candles[lo:hi + 1]],
        'c': [[p(c.open), p(c.high), p(c.low), p(c.close)] for c in candles[lo:hi + 1]],
        'sig': t - lo, 'ent': j - lo, 'exit': (x - lo) if x is not None and x <= hi else None,
        'entry': p(tr.entry), 'stop': p(tr.stop), 'target': p(tr.target),
        'r': tr.result_r,
        'highs': win(highs), 'lows': win(lows),
        'age': trends[t][1],
        'ext': t - trends[t][1] - lo,
        'breakLevel': p(lows[-1][1] if tr.direction == 'long' else highs[-1][1]),
        'stopSwing': (tr.stop_swing - lo) if getattr(tr, 'stop_swing', None) is not None else None,
        'legsBack': (len(lows if tr.direction == 'long' else highs) - 1 -
                     [i for i, _ in (lows if tr.direction == 'long' else highs)].index(tr.stop_swing))
                    if getattr(tr, 'stop_swing', None) is not None and tr.stop_swing in [i for i, _ in (lows if tr.direction == 'long' else highs)] else None,
    }

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('pair')
    ap.add_argument('--data', default='data')
    ap.add_argument('--out', default='data/viz')
    ap.add_argument('--swing-bars', type=int, default=3)
    ap.add_argument('--min-stop', type=float, default=0.0003)
    ap.add_argument('--tol', type=float, default=0.00005)
    ap.add_argument('--max-age', type=int, default=9)
    ap.add_argument('--stop', type=int, choices=[3, 4], default=4, help='3 = leg stop, 4 = pullback stop')
    ap.add_argument('--news', default='data/news/forexfactory_calendar.csv',
                    help='Forex Factory calendar CSV (UTC); empty string to turn the news filter off')
    ap.add_argument('--all-hours', action='store_true', help='ignore the session windows')
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    events = load_news(args.news, {args.pair[:3], args.pair[3:]}) if args.news else None
    meta = {'pair': args.pair, 'minStopPips': round(args.min_stop * 1e4, 2), 'tolPips': round(args.tol * 1e4, 2),
            'swingBars': args.swing_bars, 'maxAge': args.max_age, 'stopRule': args.stop, 'sessions': not args.all_hours, 'news': bool(args.news), 'timeframes': {}}
    for tf in TIMEFRAMES:
        path = os.path.join(args.data, f'{args.pair}_{tf}.csv')
        if not os.path.exists(path):
            continue
        candles = load_candles(path)
        trades = find_trades(candles, n=args.swing_bars, stop_option=args.stop, tol=args.tol,
                             min_stop=args.min_stop, max_age=args.max_age,
                             sessions=not args.all_hours,
                             blocked=news_blocker(events, BAR_MINUTES[tf]) if events else None)
        highs_all, lows_all = all_swings(candles, args.swing_bars)
        trends = structure_trend(candles, args.swing_bars, highs_all, lows_all)
        recs = [trade_record(candles, tr, highs_all, lows_all, args.swing_bars, trends) for tr in trades]
        with open(os.path.join(args.out, f'{tf}.json'), 'w') as f:
            json.dump(recs, f, separators=(',', ':'))
        s = summarise(trades)
        meta['timeframes'][tf] = {'trades': s['trades'], 'wins': s['wins'],
                                  'totalR': s['total_r'], 'maxDD': s['max_drawdown_r'],
                                  'from': candles[0].time, 'to': candles[-1].time}
        print(f"{tf}: {len(recs)} trades")
    with open(os.path.join(args.out, 'meta.json'), 'w') as f:
        json.dump(meta, f)
    with open(os.path.join(os.path.dirname(__file__), 'viz.html')) as f:
        html = f.read()
    with open(os.path.join(args.out, 'index.html'), 'w') as f:
        f.write(html)
    print(f'wrote {args.out}')

if __name__ == '__main__':
    main()
