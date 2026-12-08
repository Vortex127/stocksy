# PSX Personal Investment System

A personal dashboard for the Pakistan Stock Exchange (PSX) with theme-based screening
(Aggressive / Defensive / Export), shariah-compliance markers (KMI All-Share index),
valuation & momentum scoring, technical indicators, and a portfolio tracker.

## Run
1. Install deps: `pip install -r requirements.txt`
2. Start: double-click `run.bat` (or `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`)
3. Open http://127.0.0.1:8000

## Data source
Free `psxdata` library scraping the official PSX site (no API key). Prices are live
during market hours (9:30-15:30 PKT, Mon-Fri) and EOD otherwise. Cached 15 min.

## Features
- Dashboard: universe stats, top buys/sells, theme performance
- Screener: filter by theme/sector/shariah/PE/dividend/score, sortable
- Stock detail: 2Y price chart + SMA20/50/200, RSI, volatility, drawdown, momentum, score & reasons
- Portfolio: holdings with live P&L, allocation by theme, rebalancing vs 40/35/25 targets
- Themes & Sectors summary

## Notes
- Symbols currently trading ex-dividend (e.g. PPLXD) are resolved automatically.
- Shariah marker = membership in PSX KMI All-Share index.
- Market cap is not reliably available free; PE/dividend/volume are used instead.

## Your holdings seed
Watchlist is pre-seeded with: PPL, SYS, CENI, INDU, SCBP, HUBC.
Add actual quantities via Portfolio tab.
PYEOF
echo done