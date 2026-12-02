# Options Lab

Options Greeks, delta hedging and Value at Risk on real market data.
ATPM (Rutgers 16:958:591), Project #10.

## What it does

Three pages, used in order:

1. **Market**: the live option chain for a ticker (calls | strike | puts), with Last, Bid, Ask, IV and the model price for every listed strike. `USATECH` (Nasdaq-100) is the class ticker; any US stock or ETF can be searched.
2. **Strategy**: build a book from presets (straddle, strangle, spreads, …) or by buying and selling contracts from the chain. Shows the book's value and Greeks (delta, gamma, theta, vega, rho) and its profit at expiry and today.
3. **Risk**: replays a delta hedge of the book over real history (hedged vs unhedged P&L, drawdown, hedge trades, costs) and measures one-day VaR with historical and delta-normal methods at 95% and 99%, unhedged next to hedged.

Options are priced with Black-Scholes (European) or a binomial tree (American). Volatility defaults to the ticker's own implied vol from its option chain; the rate is the 3-month T-bill from FRED.

## Data

- `data/raw/USATECH.IDXUSD_1h_2020-07-01_to_2025-06-30_UTC.csv`: the class USATECH file (hourly, to 2025-06-30). After that date USATECH continues on Nasdaq-100 daily bars from Polygon.
- Polygon (daily bars, dividends, option chains) needs an API key. Yahoo Finance supplies live option quotes (15 min delayed). FRED needs no key.

## Setup (once)

```
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend install
.venv/bin/python -m src.data_prep
```

Create `.env` in the project root with this Polygon key (the file is gitignored):

```
POLYGON_API_KEY=K4pzwn7j_OFvCOfqzb4PUzlS4I8wtT6f
```

## Run

```
scripts/dev.sh
```

Open http://localhost:5180. Backend API on http://localhost:8010. Ctrl-C stops both.

## Test

```
.venv/bin/python -m pytest -q
cd frontend && npx vitest run && npx tsc -b --noEmit && npx vite build
```
