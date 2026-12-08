# Roadmap — Planned Features

The current system (v1) is live: screener, theme classification, shariah markers, scoring,
technical indicators, limit-order pricing, and portfolio tracking. This file documents the
features planned next, in priority order.

---

## 1. LLM Reasoning Engine — "AI Analyst"

**Status:** planned &nbsp;|&nbsp; **Effort:** small &nbsp;|&nbsp; **Depends on:** an LLM API key (OpenAI or Anthropic)

The current scoring is a deterministic rules engine — transparent but not conversational.
This adds a natural-language analyst layer on top of the existing scores (the rules score
stays the ground truth; the LLM only narrates and reasons over it).

**What it does**
- New **"AI Analyst"** tab: pick a stock (or analyze the whole portfolio)
- Generates a plain-English investment thesis: bull case, bear case, key risks,
  what would invalidate the thesis, and a summary of the numbers behind the score
- Optional portfolio-level reasoning: "what happens to my allocation if cement drops 20%?"

**Design notes**
- Backend: `backend/llm.py` with a provider-agnostic interface (OpenAI / Anthropic)
- API key supplied via environment variable (`OPENAI_API_KEY` / `ANTHROPIC_API_KEY`)
- If no key is set, the tab falls back to the existing rules-based reasons — no hard dependency
- Structured context (snapshot, indicators, score reasons, portfolio data) is passed to the
  model so every claim traces back to real numbers
- Cost: a few cents per analysis on small models; responses cached per symbol per day

---

## 2. Position Sizing — "Budget Manager"

**Status:** planned &nbsp;|&nbsp; **Effort:** small &nbsp;|&nbsp; **Depends on:** nothing (pure arithmetic)

Answers: *"How many shares can I actually buy?"*

**What it does**
- Input: account size, max loss per trade (e.g. Rs 15,000), and a stock
- Uses the existing Pricing engine's entry/stop values to compute:
  - risk per share = entry − stop
  - shares = max loss ÷ risk per share
  - position value, % of account, and whether it exceeds a max-position cap
- Writes one "bracket plan" per trade: entry, stop, target, shares

**Design notes**
- Backend: extend `pricing_recommendation()` with a `budget` parameter
- UI: a "Budget" card on the Pricing tab (account size + max loss inputs, persisted in SQLite)

---

## 3. Risk Gates — "Risk Manager"

**Status:** planned &nbsp;|&nbsp; **Effort:** medium &nbsp;|&nbsp; **Depends on:** Budget Manager

A pre-trade checklist that returns **PASS / BLOCK** with a reason, before an order is placed.

**Checks**
- Max loss per trade (from Budget)
- Daily loss limit (sum of open trade risks + realized losses today)
- Minimum reward-to-risk ratio (e.g. ≥ 1.5)
- Max positions per theme (prevents concentration in one theme bucket)
- Max open positions and max deployed cash
- Warn (not block) if the stock is illiquid (low 30-day average volume)

**Design notes**
- Backend: `backend/risk.py` — pure functions over the existing portfolio + pricing data
- UI: a PASS/BLOCK banner on the Pricing tab plus a log of past gate results

---

## 4. Price Alerts

**Status:** planned &nbsp;|&nbsp; **Effort:** small &nbsp;|&nbsp; **Depends on:** nothing

**What it does**
- Add alerts from the Pricing tab ("entry", "stop", "target") or manually per symbol
- On every refresh, checks all alerts against current prices; fires each one once
- Shows fired alerts on the dashboard header (no external notification service needed in v1)

**Design notes**
- SQLite table `alerts(id, symbol, price, direction, kind, fired_at)`
- Checked inside the existing `/api/market` heartbeat so it evaluates automatically
- Optional later: desktop notification or webhook

---

## 5. PSX-Native "Time Machine" — Setup Odds

**Status:** planned &nbsp;|&nbsp; **Effort:** medium &nbsp;|&nbsp; **Depends on:** nothing (uses daily bars)

PSX publishes no intraday history, so the original 5-minute-bar Time Machine (from the
open-source day-trader skill) can't run here. This is a daily-bars equivalent.

**What it does**
- Given a signal (e.g. "price crosses above 50-day SMA", "RSI < 30", "dip below 52-week
  high by 10%"), scans the stock's own history for every time it fired
- Reports what actually happened next: % of times the trade reached +X% before −Y%
  within N days, for several X/Y/N combinations
- Monte Carlo option: shuffles the stock's daily returns to show the odds if the
  pattern were meaningless (the "coin flip" baseline to beat)

**Design notes**
- Backend: `backend/timemachine.py` over the cached OHLCV data
- UI: an "Odds" card on the Stock Detail tab
- Framed strictly as a reality check, not a prediction

---

## Backlog (later)

- **Dividend calendar** — upcoming/book-closure dates from PSX announcements
- **News & announcements tab** — PSX notices per stock (scraped, cached)
- **Watchlist tab** — the seeded watchlist (PPL, SYS, CENI, INDU, SCBP, HUBC) currently
  has no UI; promote it to a first-class page with pricing + odds per name
- **Broker connector research** — PSX brokers have no standard API; investigate whether
  any local broker offers one worth integrating (paper-trading only by default)

---

## Not financial advice

Everything here is arithmetic over public data. It cannot see the future and does not
know your situation. Most active traders lose money. Decide for yourself.
