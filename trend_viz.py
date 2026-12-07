"""Build a trend viewer: continuous candles with the trend the code assigns to every bar,
for several trend rules (pip margin x flip confirmation) so they can be compared.

    python3 trend_viz.py AUDUSD --from 2026.08.01 --out data/trendviz

The trend is computed on the full history (so it is warmed up), then a date range is exported.
For each bar: OHLC, trend (u/d/-), bars since the trend's last new extreme. Also every swing
(with its HH/HL/LH/LL label and the bar it was confirmed on) and every break of structure.
"""
import json
import os
from nowick import load_candles, all_swings, structure_trend, _confirmed

TIMEFRAMES = ['M15', 'M30', 'H1', 'H4']
SCALE = 100000

MARGINS = [0, 2, 3, 5]  # pips
CONFIRMS = [('bos1', 0), ('bos2', 0), ('hold', 4), ('hold', 8)]

def label_swings(swings, kind, margin):
    out = []
    for k, (i, v) in enumerate(swings):
        if k == 0:
            lab = kind
        elif v > swings[k - 1][1] + margin:
            lab = 'HH' if kind == 'H' else 'HL'
        elif v < swings[k - 1][1] - margin:
            lab = 'LH' if kind == 'H' else 'LL'
        else:
            lab = 'EH' if kind == 'H' else 'EL'  # within the margin of the previous one: equal
        out.append((i, v, lab))
    return out

def candles_json(candles, s):
    p = lambda v: round(v * SCALE)
    return {'times': [c.time for c in candles[s:]],
            'c': [[p(c.open), p(c.high), p(c.low), p(c.close)] for c in candles[s:]]}

def variant_json(candles, n, s, highs, lows, margin_pips, confirm, hold):
    m = margin_pips / 1e4
    trends = structure_trend(candles, n, highs, lows, m, confirm, hold)
    p = lambda v: round(v * SCALE)
    swings = []
    for kind, sw in (('H', highs), ('L', lows)):
        for i, v, lab in label_swings(sw, kind, m):
            if i >= s:
                swings.append([i - s, p(v), lab, i + n - s])
    events = []
    last_real = None
    for t in range(max(s, 1), len(candles)):
        prev, cur = trends[t - 1][0], trends[t][0]
        if prev is not None:
            last_real = prev
        if cur == prev:
            continue
        H, L = _confirmed(highs, n, t), _confirmed(lows, n, t)
        if prev is not None and cur is None:          # first BOS, waiting for confirmation
            sw = L[-1] if prev == 'up' else H[-1]
            events.append({'bar': t - s, 'kind': 'pending', 'trend': 'down' if prev == 'up' else 'up',
                           'level': p(sw[1]), 'swing': sw[0] - s})
        elif prev is None and cur is not None:
            if last_real is None:
                events.append({'bar': t - s, 'kind': 'start', 'trend': cur})
            elif cur == last_real:
                events.append({'bar': t - s, 'kind': 'cancel', 'trend': cur})
            else:
                events.append({'bar': t - s, 'kind': 'confirm', 'trend': cur})
        else:                                          # direct flip (bos1)
            sw = L[-1] if cur == 'down' else H[-1]
            events.append({'bar': t - s, 'kind': 'bos', 'trend': cur, 'level': p(sw[1]), 'swing': sw[0] - s})
    return {'trend': ''.join({'up': 'u', 'down': 'd', None: '-'}[tr] for tr, _ in trends[s:]),
            'age': [a if a is not None else -1 for _, a in trends[s:]],
            'swings': swings, 'events': events}

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('pair')
    ap.add_argument('--data', default='data')
    ap.add_argument('--out', default='data/trendviz')
    ap.add_argument('--from', dest='start', default='2026.08.01')
    ap.add_argument('--swing-bars', type=int, default=3)
    ap.add_argument('--max-age', type=int, default=9)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    meta = {'pair': args.pair, 'swingBars': args.swing_bars, 'maxAge': args.max_age,
            'from': args.start, 'timeframes': []}
    meta['margins'] = MARGINS
    meta['confirms'] = [f'{c}{h or ""}' for c, h in CONFIRMS]
    for tf in TIMEFRAMES:
        path = os.path.join(args.data, f'{args.pair}_{tf}.csv')
        if not os.path.exists(path):
            continue
        candles = load_candles(path)
        s = next(k for k, c in enumerate(candles) if c.time >= args.start)
        highs, lows = all_swings(candles, args.swing_bars)
        with open(os.path.join(args.out, f'{tf}.json'), 'w') as f:
            json.dump(candles_json(candles, s), f, separators=(',', ':'))
        for m in MARGINS:
            for conf, hold in CONFIRMS:
                d = variant_json(candles, args.swing_bars, s, highs, lows, m, conf, hold)
                with open(os.path.join(args.out, f'{tf}_{m}_{conf}{hold or ""}.json'), 'w') as f:
                    json.dump(d, f, separators=(',', ':'))
        meta['timeframes'].append(tf)
        print(tf, 'done')
    with open(os.path.join(args.out, 'meta.json'), 'w') as f:
        json.dump(meta, f)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trend_viz.html')) as f:
        html = f.read()
    with open(os.path.join(args.out, 'index.html'), 'w') as f:
        f.write(html)

if __name__ == '__main__':
    main()
