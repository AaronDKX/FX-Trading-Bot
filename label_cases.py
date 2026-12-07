"""Build replay cases for the labelling page: random M15 trading days, candles only.

    python3 label_cases.py AUDUSD --cases 20 --seed 1 --out data/label
    python3 label_cases.py AUDUSD --cases 20 --seed 2 --append      # add round 2

Each case is one New York trading session (00:00-14:00 NY, the trading windows) plus the
previous 64 candles for context. No-wick candles (both directions, wick <= 0.5 pip) are marked.
A setup is the first candle within `wait` candles that comes back to within `near` of a no-wick
candle's open: that is where the page asks for a decision. Entry is the open if it was reached,
otherwise the closest price the retrace candle got to.
Days are drawn from 2024-2025 only; 2026 stays untouched for out-of-sample checks.
"""
import json
import os
import random
from nowick import load_candles, is_no_wick, in_session

def pick_days(days, n, seed, used=()):
    """Random sample of `n` days, skipping days an earlier round already used."""
    return sorted(random.Random(seed).sample([d for d in days if d not in used], n))

def append_round(old, new):
    """Old cases stay as they are (saved labels point at them); new ones get the next round number."""
    for c in old:
        c.setdefault('round', 1)
    rnd = max((c['round'] for c in old), default=0) + 1
    return old + [dict(c, round=rnd) for c in new]

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('pair')
    ap.add_argument('--data', default='data')
    ap.add_argument('--out', default='data/label')
    ap.add_argument('--cases', type=int, default=20)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--append', action='store_true', help='add a new round to the existing cases.json')
    ap.add_argument('--from', dest='start', default='2024.01.15')
    ap.add_argument('--to', default='2026.01.01')
    ap.add_argument('--context', type=int, default=64)
    ap.add_argument('--tol', type=float, default=0.00005)
    ap.add_argument('--near', type=float, default=0.0002, help='retrace counts within this distance of the open')
    ap.add_argument('--wait', type=int, default=9, help='candles to wait for the retrace')
    args = ap.parse_args()
    c = load_candles(os.path.join(args.data, f'{args.pair}_M15.csv'))
    # session starts: the 00:00 NY candle of each weekday in range
    starts = [i for i, x in enumerate(c) if x.time.endswith(' 00:00') and args.start <= x.time < args.to
              and i >= args.context]
    old = []
    if args.append:
        with open(os.path.join(args.out, 'cases.json')) as f:
            old = json.load(f)
    used = {x['id'][-8:] for x in old}
    by_day = {c[i].time[:10].replace('.', ''): i for i in starts}
    picks = [by_day[d] for d in pick_days(sorted(by_day), args.cases, args.seed, used)]
    cases = []
    for n, s in enumerate(picks):
        e = s
        while e + 1 < len(c) and c[e + 1].time[:10] == c[s].time[:10] and c[e + 1].time[-5:] < '14:00':
            e += 1
        lo = s - args.context
        bars = c[lo:e + 1]
        p = lambda v: round(v * 100000)
        nodes = []
        for k, x in enumerate(bars):
            for d in ('long', 'short'):
                if is_no_wick(x, d, args.tol):
                    nodes.append([k, d])
        setups = []  # [retrace bar, no-wick bar, direction, entry]
        for k, d in nodes:
            if k < args.context - args.wait:
                continue
            o = bars[k].open
            for j in range(k + 1, min(k + args.wait, len(bars) - 1) + 1):
                if d == 'short' and bars[j].high >= o - args.near:
                    setups.append([j, k, d, p(min(o, bars[j].high))])
                    break
                if d == 'long' and bars[j].low <= o + args.near:
                    setups.append([j, k, d, p(max(o, bars[j].low))])
                    break
        setups = [x for x in setups if x[0] >= args.context]
        setups.sort()
        cases.append({
            'id': f'{args.pair}-M15-{c[s].time[:10].replace(".", "")}',
            'pair': args.pair, 'tf': 'M15',
            'start': args.context,  # replay starts here; earlier candles are context
            'times': [x.time for x in bars],
            'c': [[p(x.open), p(x.high), p(x.low), p(x.close)] for x in bars],
            'session': [1 if in_session(x.time) else 0 for x in bars],
            'nodes': nodes,
            'setups': setups,
            'near': args.near, 'wait': args.wait,
        })
    new = len(cases)
    if args.append:
        cases = append_round(old, cases)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, 'cases.json'), 'w') as f:
        json.dump(cases, f, separators=(',', ':'))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'label.html')) as f:
        html = f.read()
    with open(os.path.join(args.out, 'index.html'), 'w') as f:
        f.write(html)
    print(f'{new} new cases ({len(cases)} total):', ', '.join(x['id'][-8:] for x in cases[-new:]))
    print('retrace setups per new case:', [len(x['setups']) for x in cases[-new:]])

if __name__ == '__main__':
    main()
