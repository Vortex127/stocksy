"""Technical indicators and scoring engine for PSX stocks."""
import math
from datetime import datetime

import numpy as np
import pandas as pd

try:
    from backend.data import get_history, get_screener
except Exception:
    from data import get_history, get_screener


def compute_indicators(df: pd.DataFrame) -> dict:
    if df is None or df.empty or "close" not in df.columns:
        return {}
    df = df.copy().sort_values("date").reset_index(drop=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    vol = df["volume"].astype(float)

    def sma(n):
        if len(close) < n:
            return None
        return float(close.rolling(n).mean().iloc[-1])

    sma20 = sma(20)
    sma50 = sma(50)
    sma200 = sma(200)

    # RSI14
    rsi = None
    if len(close) >= 15:
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi_val = 100 - (100 / (1 + rs))
        if not pd.isna(rsi_val.iloc[-1]):
            rsi = float(rsi_val.iloc[-1])

    # returns
    rets = close.pct_change().dropna()
    vol_ann = float(rets.std() * (252 ** 0.5) * 100) if len(rets) > 5 else None

    # max drawdown (over window)
    cummax = close.cummax()
    dd = (close - cummax) / cummax
    max_dd = float(dd.min() * 100) if len(dd) else None

    # momentum
    def mom(days):
        if len(close) <= days:
            return None
        return float((close.iloc[-1] / close.iloc[-days] - 1) * 100)

    m1 = mom(21)
    m3 = mom(63)
    m6 = mom(126)
    m12 = mom(252)

    high_52 = float(high.tail(252).max()) if len(high) else None
    low_52 = float(low.tail(252).min()) if len(low) else None
    price = float(close.iloc[-1])
    pos_52 = None
    if high_52 and high_52 > 0:
        pos_52 = float(price / high_52 * 100)

    # trend regime
    regime = "Sideways"
    if sma50 and sma200:
        if sma50 > sma200 and price > sma50:
            regime = "Uptrend"
        elif sma50 < sma200 and price < sma50:
            regime = "Downtrend"

    avg_vol = float(vol.tail(30).mean()) if len(vol) >= 5 else None

    return {
        "price": price,
        "sma20": sma20,
        "sma50": sma50,
        "sma200": sma200,
        "rsi": rsi,
        "volatility_pct": vol_ann,
        "max_drawdown_pct": max_dd,
        "mom_1m_pct": m1,
        "mom_3m_pct": m3,
        "mom_6m_pct": m6,
        "mom_12m_pct": m12,
        "high_52w": high_52,
        "low_52w": low_52,
        "pos_vs_52w_high_pct": pos_52,
        "regime": regime,
        "avg_volume_30d": avg_vol,
        "last_date": df["date"].iloc[-1].strftime("%Y-%m-%d"),
        "n_bars": len(df),
    }


def _market_median_pe() -> float:
    try:
        rows = get_screener()
        pes = [r["pe_ratio"] for r in rows if r["pe_ratio"] and r["pe_ratio"] > 0]
        if not pes:
            return 10.0
        return float(np.median(pes))
    except Exception:
        return 10.0


def score_stock(row: dict, ind: dict | None = None) -> dict:
    """Return {score:0-100, recommendation, reasons:[str]}."""
    score = 50.0
    reasons = []
    pe = row.get("pe_ratio") or 0
    dy = row.get("dividend_yield") or 0
    ch1y = row.get("change_1y_pct") or 0
    ch = row.get("change_pct") or 0
    med_pe = _market_median_pe()

    # Valuation
    if pe and pe > 0:
        if pe < med_pe * 0.7:
            score += 15; reasons.append(f"PE {pe:.1f} well below market median {med_pe:.1f} (cheap)")
        elif pe < med_pe:
            score += 8; reasons.append(f"PE {pe:.1f} below market median {med_pe:.1f}")
        elif pe > med_pe * 2:
            score -= 10; reasons.append(f"PE {pe:.1f} expensive vs median {med_pe:.1f}")
        else:
            reasons.append(f"PE {pe:.1f} near market median {med_pe:.1f}")
    else:
        score -= 12; reasons.append("No positive PE (loss-making or no data) - caution")

    # Dividend
    if dy >= 5:
        score += 10; reasons.append(f"High dividend yield {dy:.1f}%")
    elif dy >= 3:
        score += 5; reasons.append(f"Decent dividend yield {dy:.1f}%")
    elif dy > 0:
        reasons.append(f"Low dividend yield {dy:.1f}%")

    # 1-year trend
    if ch1y >= 15:
        score += 8; reasons.append(f"Strong 1Y performance +{ch1y:.1f}%")
    elif ch1y >= 0:
        score += 3; reasons.append(f"Positive 1Y performance +{ch1y:.1f}%")
    elif ch1y >= -10:
        score -= 3; reasons.append(f"Mild 1Y decline {ch1y:.1f}%")
    else:
        score -= 8; reasons.append(f"Weak 1Y performance {ch1y:.1f}%")

    # Today's move (mild)
    if ch >= 2:
        score += 2
    elif ch <= -3:
        score -= 2

    # Technicals (if available)
    if ind:
        sma50 = ind.get("sma50"); sma200 = ind.get("sma200"); price = ind.get("price")
        if sma50 and sma200 and price:
            if price > sma200:
                score += 6; reasons.append("Price above 200-day SMA (long-term uptrend)")
            else:
                score -= 4; reasons.append("Price below 200-day SMA (long-term downtrend)")
            if sma50 > sma200:
                score += 5; reasons.append("Golden cross: 50-day SMA above 200-day SMA")
            elif sma200 and sma50 and sma50 < sma200:
                score -= 3; reasons.append("Death cross: 50-day SMA below 200-day SMA")
        rsi = ind.get("rsi")
        if rsi is not None:
            if rsi < 30:
                score += 6; reasons.append(f"RSI {rsi:.0f} oversold")
            elif rsi > 70:
                score -= 6; reasons.append(f"RSI {rsi:.0f} overbought")
        pos = ind.get("pos_vs_52w_high_pct")
        if pos is not None and pos < 80 and (pe and pe > 0):
            score += 5; reasons.append(f"Price {pos:.0f}% of 52-week high (dip opportunity)")
        vol = ind.get("volatility_pct")
        if vol is not None and vol > 45:
            score -= 4; reasons.append(f"High volatility {vol:.0f}% - risky")
        regime = ind.get("regime")
        if regime:
            reasons.append(f"Trend regime: {regime}")

    # Theme adjustment: defensive gets stability bonus for low volatility
    theme = row.get("theme")
    if theme == "Defensive" and ind and (ind.get("volatility_pct") or 99) < 30:
        score += 3

    score = max(0.0, min(100.0, score))

    if score >= 75:
        rec = "Strong Buy"
    elif score >= 60:
        rec = "Buy"
    elif score >= 40:
        rec = "Hold"
    elif score >= 25:
        rec = "Sell"
    else:
        rec = "Strong Sell"

    return {"score": round(score, 1), "recommendation": rec, "reasons": reasons}


def analyze_stock(symbol: str, days: int = 730) -> dict:
    try:
        from backend.data import resolve_symbol
    except Exception:
        from data import resolve_symbol
    symbol = resolve_symbol(symbol)
    row = None
    try:
        for r in get_screener():
            if r["symbol"] == symbol:
                row = r
                break
    except Exception:
        row = None
    if row is None:
        q = None
        try:
            from backend.data import get_quote
        except Exception:
            from data import get_quote
        try:
            q = get_quote(symbol)
        except Exception:
            q = None
        if q:
            row = q
        else:
            row = {"symbol": symbol, "price": 0, "pe_ratio": 0, "dividend_yield": 0,
                   "change_pct": 0, "change_1y_pct": 0, "theme": "Aggressive", "shariah": False,
                   "sector": "Unknown"}
    ind = {}
    try:
        df = get_history(symbol, days=days)
        ind = compute_indicators(df)
    except Exception as e:
        ind = {"error": str(e)}
    sc = score_stock(row, ind if "error" not in ind else None)
    return {
        "symbol": symbol,
        "snapshot": row,
        "indicators": ind,
        "score": sc["score"],
        "recommendation": sc["recommendation"],
        "reasons": sc["reasons"],
    }


def pricing_recommendation(symbol: str) -> dict:
    """Suggest limit-order prices for a profitable trade."""
    data = analyze_stock(symbol)
    row = data.get("snapshot") or {}
    ind = data.get("indicators") or {}
    price = row.get("price") or ind.get("price") or 0
    if not price:
        return {"error": "No price data", "symbol": symbol}

    sma50 = ind.get("sma50")
    sma200 = ind.get("sma200")
    low52 = ind.get("low_52w")
    high52 = ind.get("high_52w")
    pe = row.get("pe_ratio") or 0
    med_pe = _market_median_pe()

    # support level: min of SMA50, SMA200*0.98, 52w-low*1.05 (must be <= price)
    cand = []
    if sma50: cand.append(sma50)
    if sma200: cand.append(sma200 * 0.98)
    if low52: cand.append(low52 * 1.05)
    support = min(cand) if cand else price * 0.95
    support = min(support, price)

    # entry limit: pullback to support, but never more than 8% below current price
    if sma50 and price > sma50:
        entry = max(price * 0.97, support)
    else:
        entry = max(price * 0.93, support)
    entry = round(float(entry), 2)

    stop = round(entry * 0.92, 2)

    # targets
    t1 = round(entry * 1.10, 2)
    if high52 and high52 > t1:
        t1 = round(min(high52, entry * 1.15), 2)

    if pe and pe > 0 and med_pe and med_pe > pe:
        val_target = price * (med_pe / pe)
        val_target = min(val_target, price * 1.40)
        t2 = round(max(t1 * 1.05, val_target), 2)
    else:
        t2 = round(entry * 1.20, 2)

    if high52:
        t3 = round(max(t2 * 1.08, high52 * 1.05), 2)
    else:
        t3 = round(entry * 1.30, 2)

    risk = entry - stop
    reward = t1 - entry
    rr = round(reward / risk, 2) if risk > 0 else None

    if rr is None:
        verdict = "Insufficient data"
    elif rr >= 2:
        verdict = "Favorable risk/reward - good to enter"
    elif rr >= 1:
        verdict = "Acceptable risk/reward"
    else:
        verdict = "Poor risk/reward - wait for better entry"

    buy_tranches = [
        {"pct": 40, "price": entry, "note": "Initial entry (limit buy)"},
        {"pct": 30, "price": round(entry * 0.97, 2), "note": "Add on 3% dip"},
        {"pct": 30, "price": round(entry * 0.94, 2), "note": "Add on 6% dip"},
    ]
    sell_tranches = [
        {"pct": 33, "price": t1, "note": "Take profit 1"},
        {"pct": 34, "price": t2, "note": "Take profit 2"},
        {"pct": 33, "price": t3, "note": "Runner / final target"},
    ]

    notes = []
    if sma50 and price > sma50:
        notes.append("Price above 50-day SMA - uptrend; entry placed near current price.")
    elif sma50:
        notes.append("Price below 50-day SMA - downtrend; wait for pullback to support.")
    if pe and pe > 0 and med_pe and pe < med_pe:
        notes.append(f"PE {pe:.1f} below market median {med_pe:.1f} - valuation supports upside to {med_pe:.1f}x PE.")
    if high52:
        notes.append(f"52-week high {high52:.2f} is a natural resistance/target.")
    notes.append("Stop loss at -8% from entry; adjust to your risk tolerance.")

    return {
        "symbol": symbol,
        "current_price": price,
        "support": round(float(support), 2),
        "entry_limit": entry,
        "stop_loss": stop,
        "target_1": t1,
        "target_2": t2,
        "target_3": t3,
        "risk_reward": rr,
        "verdict": verdict,
        "buy_tranches": buy_tranches,
        "sell_tranches": sell_tranches,
        "notes": notes,
    }
