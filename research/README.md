# Swing strategy research (Dec 2026)

Why live swing picks kept hitting the stop-loss, and what fixed it. All tests use ~2,000 NSE stocks, daily prices
Dec 2020 – Dec 2026 (Yahoo Finance), 0.25% round-trip cost, and a split: built on data before Jul 2024, checked
on Jul 2024 – Dec 2026 (a weak period for small and mid caps).

| file | question |
|---|---|
| `results/round1.txt` | live signals checked against prices; old rules with close vs next-open entry; stop width x targets; extra filters |
| `results/round2.txt` | confirmation entry (buy above signal-day high), market breadth, trend-pullback and 52-week-high setups, trailing exits |
| `results/round3.txt` | combined filters, large caps only, top picks per day, year by year |
| `results/round4.txt` | stock volatility (ATR % of price) vs stop-outs |
| `results/round5.txt` | the app's new `swing.py` code itself, plus variants |

`bt.py` is the test engine; `fetch_prices.py` downloads the data (`prices.pkl.gz`, not committed). Run a round
with `python research/roundN.py` after fetching prices (Yahoo must be reachable).
