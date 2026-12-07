# FX Trading Bot

Backtest code for a rules-based FX swing strategy (working name: NoWick).

- `nowick.py`: loads candle data, finds swing structure, no-wick setups, entries, stops and targets, and summarises results in R.
- `resample.py`: builds M15, M30, H1 and H4 candles from HistData 1-minute MT files, aligned to the 17:00 New York open.
- `viz.py` + `viz.html`: trade viewer. `python3 viz.py AUDUSD` writes a page and JSON to `data/viz/` that steps through every trade with its swings, entry, stop and target.
- News filter: `data/news/forexfactory_calendar.csv` from the `calendar-data` release of janickfarrell/newfac (Forex Factory calendar, times in UTC). Entries within 1 hour of a high-impact event for either currency are skipped.
- `test_nowick.py`: unit tests (synthetic price paths).

NoWick is tested on M15, M30, H1 and H4 only. Standard library only. No data is included (`data/` is gitignored).

## Run

    python3 -m unittest test_nowick
    python3 resample.py data/raw AUDUSD      # HistData zips unzipped into data/raw
    python3 nowick.py data/AUDUSD_H1.csv --swing-bars 3 --stop 1 --pad 0.0 --tol 0.0001

Candle files can be MT4 history exports (no header: date, time, open, high, low, close, volume) or CSV files with a header row containing Open, High, Low and Close.

## Status

Not built yet: imbalance, pre-entry (Gann box), higher timeframes, session and news filters, conflicting no-wick management, far-stop rule. Results have not been validated on real data. Nothing here is trading advice.
