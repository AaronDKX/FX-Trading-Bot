# FX Trading Bot

Backtest code for a rules-based FX swing strategy (working name: NoWick).

- `nowick.py`: loads candle data, finds swing structure, no-wick setups, entries, stops and targets, and summarises results in R.
- `test_nowick.py`: unit tests (synthetic price paths).

Standard library only. No data is included.

## Run

    python3 -m unittest test_nowick
    python3 nowick.py <candle file> --swing-bars 3 --stop 1 --pad 0.0

Candle files can be MT4 history exports (no header: date, time, open, high, low, close, volume) or CSV files with a header row containing Open, High, Low and Close.

## Status

Not built yet: imbalance, pre-entry (Gann box), higher timeframes, session and news filters, conflicting no-wick management, far-stop rule. Results have not been validated on real data. Nothing here is trading advice.
