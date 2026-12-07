"""Build higher-timeframe candles from HistData 1-minute MT files. Standard library only.

HistData M1 timestamps are New York local time (sessions open 17:00 in summer and winter),
so a trading day runs 17:00 to 16:59 New York, the usual broker daily close. Intraday bars
are aligned to that 17:00 open.

Output is MT4 history format (date, time, open, high, low, close, volume), readable by nowick.py.
"""
import csv
import glob
import os
from datetime import datetime, timedelta

SHIFT = timedelta(hours=7)

def read_m1(paths):
    seen = {}
    for path in paths:
        with open(path, newline='') as f:
            for r in csv.reader(f):
                if not r:
                    continue
                t = datetime.strptime(r[0] + ' ' + r[1], '%Y.%m.%d %H:%M')
                seen[t] = (float(r[2]), float(r[3]), float(r[4]), float(r[5]))
    return sorted(seen.items())

MINUTES = {'M15': 15, 'M30': 30, 'H1': 60, 'H4': 240}

def bucket_key(t, timeframe):
    """Start time (New York) of the bar containing minute t. Bars are aligned to the
    17:00 NY open, so H4 runs 17, 21, 01, 05, 09, 13."""
    n = MINUTES[timeframe]
    s = t + SHIFT
    m = (s.hour * 60 + s.minute) // n * n
    return datetime(s.year, s.month, s.day, m // 60, m % 60) - SHIFT

def resample(m1, timeframe):
    out = []  # [key, open, high, low, close, minutes]
    for t, (o, h, l, c) in m1:
        k = bucket_key(t, timeframe)
        if out and out[-1][0] == k:
            b = out[-1]
            b[2] = max(b[2], h)
            b[3] = min(b[3], l)
            b[4] = c
            b[5] += 1
        else:
            out.append([k, o, h, l, c, 1])
    return out

def write_mt4(bars, path):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        for k, o, h, l, c, n in bars:
            date, time = k.strftime('%Y.%m.%d'), k.strftime('%H:%M')
            w.writerow([date, time, f'{o:.5f}', f'{h:.5f}', f'{l:.5f}', f'{c:.5f}', n])

def main():
    import argparse
    ap = argparse.ArgumentParser(description='Resample HistData M1 files to M15/M30/H1/H4.')
    ap.add_argument('raw_dir')
    ap.add_argument('pair', help='e.g. AUDUSD')
    ap.add_argument('--out', default='data')
    ap.add_argument('--timeframes', default='M15,M30,H1,H4')
    args = ap.parse_args()
    paths = sorted(glob.glob(os.path.join(args.raw_dir, f'DAT_MT_{args.pair}_M1_*.csv')))
    m1 = read_m1(paths)
    print(f'{args.pair}: {len(paths)} files, {len(m1)} minutes, {m1[0][0]} to {m1[-1][0]}')
    for tf in args.timeframes.split(','):
        bars = resample(m1, tf)
        path = os.path.join(args.out, f'{args.pair}_{tf}.csv')
        write_mt4(bars, path)
        print(f'  {tf}: {len(bars)} bars -> {path}')

if __name__ == '__main__':
    main()
