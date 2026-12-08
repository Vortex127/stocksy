"""FastAPI application for PSX personal investment dashboard."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    from backend.data import get_screener, get_quote, get_history, market_status, is_shariah, resolve_symbol
    from backend.analysis import analyze_stock, score_stock, compute_indicators, pricing_recommendation
    from backend.portfolio import (init_db, list_holdings, add_holding, update_holding,
                                  delete_holding, list_watch, add_watch, remove_watch)
except Exception:
    from data import get_screener, get_quote, get_history, market_status, is_shariah, resolve_symbol
    from analysis import analyze_stock, score_stock, compute_indicators, pricing_recommendation
    from portfolio import (init_db, list_holdings, add_holding, update_holding,
                           delete_holding, list_watch, add_watch, remove_watch)

app = FastAPI(title="PSX Personal Investment System")
init_db()
try:
    from backend.portfolio import list_watch, add_watch
except Exception:
    from portfolio import list_watch, add_watch
if not list_watch():
    for s in ["PPL", "SYS", "CENI", "INDU", "SCBP", "HUBC"]:
        add_watch(s)

FRONTEND = BASE / "frontend"
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")


@app.get("/")
def index():
    return FileResponse(str(FRONTEND / "index.html"), headers={"Cache-Control": "no-store, no-cache, must-revalidate"})


@app.get("/api/health")
@app.get("/health")
def health():
    return {"status": "ok", "market": market_status()}


@app.get("/api/market")
def market():
    return market_status()


@app.get("/api/screener")
def screener(theme: str = None, shariah: bool = None, sector: str = None, force: bool = False):
    try:
        rows = get_screener(force=force)
    except Exception as e:
        raise HTTPException(500, str(e))
    # attach score (snapshot-based)
    out = []
    for r in rows:
        if theme and r["theme"].lower() != theme.lower():
            continue
        if shariah is not None and r["shariah"] != shariah:
            continue
        if sector and sector.lower() not in r["sector"].lower():
            continue
        sc = score_stock(r, None)
        rr = dict(r)
        rr["score"] = sc["score"]
        rr["recommendation"] = sc["recommendation"]
        out.append(rr)
    out.sort(key=lambda x: x["score"], reverse=True)
    return {"count": len(out), "rows": out, "market": market_status()}


@app.get("/api/stock/{symbol}")
def stock(symbol: str, days: int = 730):
    try:
        data = analyze_stock(symbol.upper(), days=days)
    except Exception as e:
        raise HTTPException(500, str(e))
    # history for chart
    try:
        df = get_history(symbol.upper(), days=days)
        hist = df[["date", "open", "high", "low", "close", "volume"]].copy()
        hist["date"] = hist["date"].astype(str)
        data["history"] = hist.to_dict(orient="records")
    except Exception as e:
        data["history"] = []
        data["history_error"] = str(e)
    return data


@app.get("/api/themes")
def themes():
    try:
        rows = get_screener()
    except Exception as e:
        raise HTTPException(500, str(e))
    from collections import defaultdict
    agg = defaultdict(lambda: {"count": 0, "shariah": 0, "pe": [], "ch1y": [], "score": []})
    for r in rows:
        t = r["theme"]
        a = agg[t]
        a["count"] += 1
        if r["shariah"]:
            a["shariah"] += 1
        if r["pe_ratio"] and r["pe_ratio"] > 0:
            a["pe"].append(r["pe_ratio"])
        a["ch1y"].append(r["change_1y_pct"])
        sc = score_stock(r, None)
        a["score"].append(sc["score"])
    out = []
    for t, a in agg.items():
        out.append({
            "theme": t,
            "count": a["count"],
            "shariah_count": a["shariah"],
            "avg_pe": round(sum(a["pe"]) / len(a["pe"]), 2) if a["pe"] else None,
            "avg_change_1y_pct": round(sum(a["ch1y"]) / len(a["ch1y"]), 2) if a["ch1y"] else 0,
            "avg_score": round(sum(a["score"]) / len(a["score"]), 1) if a["score"] else 0,
        })
    return {"themes": out}


@app.get("/api/sectors")
def sectors():
    try:
        rows = get_screener()
    except Exception as e:
        raise HTTPException(500, str(e))
    from collections import defaultdict
    agg = defaultdict(lambda: {"count": 0, "theme": "", "shariah": 0})
    for r in rows:
        s = r["sector"]
        agg[s]["count"] += 1
        agg[s]["theme"] = r["theme"]
        if r["shariah"]:
            agg[s]["shariah"] += 1
    out = [{"sector": s, **v} for s, v in agg.items()]
    out.sort(key=lambda x: x["count"], reverse=True)
    return {"sectors": out}


class HoldingIn(BaseModel):
    symbol: str
    qty: float
    buy_price: float
    buy_date: str = None
    notes: str = None


@app.get("/api/portfolio")
def portfolio_list():
    holdings = list_holdings()
    # enrich with current price
    try:
        screener = {r["symbol"]: r for r in get_screener()}
    except Exception:
        screener = {}
    enriched = []
    for h in holdings:
        try:
            from backend.data import resolve_symbol
        except Exception:
            from data import resolve_symbol
        sym = resolve_symbol(h["symbol"])
        snap = screener.get(sym) or get_quote(sym) or {}
        price = snap.get("price", 0) or 0
        value = price * h["qty"]
        cost = h["buy_price"] * h["qty"]
        pnl = value - cost
        pnl_pct = (pnl / cost * 100) if cost else 0
        enriched.append({
            **h,
            "current_price": price,
            "current_value": round(value, 2),
            "cost_basis": round(cost, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            "theme": snap.get("theme"),
            "shariah": snap.get("shariah", is_shariah(sym)),
            "sector": snap.get("sector"),
        })
    total_value = sum(e["current_value"] for e in enriched)
    total_cost = sum(e["cost_basis"] for e in enriched)
    return {
        "holdings": enriched,
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "total_pnl": round(total_value - total_cost, 2),
        "total_pnl_pct": round((total_value - total_cost) / total_cost * 100, 2) if total_cost else 0,
    }


@app.post("/api/portfolio")
def portfolio_add(h: HoldingIn):
    return add_holding(h.symbol, h.qty, h.buy_price, h.buy_date, h.notes)


@app.put("/api/portfolio/{hid}")
def portfolio_update(hid: int, h: HoldingIn):
    res = update_holding(hid, qty=h.qty, buy_price=h.buy_price, buy_date=h.buy_date, notes=h.notes)
    if res is None:
        raise HTTPException(404, "holding not found")
    return res


@app.delete("/api/portfolio/{hid}")
def portfolio_delete(hid: int):
    return delete_holding(hid)


@app.get("/api/portfolio/allocation")
def portfolio_allocation():
    data = portfolio_list()
    from collections import defaultdict
    by_theme = defaultdict(float)
    for h in data["holdings"]:
        by_theme[h.get("theme") or "Unknown"] += h["current_value"]
    total = data["total_value"] or 1
    return {
        "by_theme": {k: round(v, 2) for k, v in by_theme.items()},
        "pct": {k: round(v / total * 100, 1) for k, v in by_theme.items()},
        "total": total,
    }


@app.get("/api/watchlist")
def watch_get():
    syms = list_watch()
    return {"symbols": syms}


@app.post("/api/watchlist/{symbol}")
def watch_add(symbol: str):
    add_watch(symbol)
    return {"ok": True}


@app.delete("/api/watchlist/{symbol}")
def watch_del(symbol: str):
    remove_watch(symbol)
    return {"ok": True}


@app.get("/api/pricing/{symbol}")
def pricing(symbol: str):
    try:
        return pricing_recommendation(symbol.upper())
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/quote/{symbol}")
def quote(symbol: str):
    q = get_quote(symbol.upper())
    if not q:
        raise HTTPException(404, "not found")
    ind_df = None
    try:
        from backend.data import get_history
    except Exception:
        from data import get_history
    try:
        df = get_history(symbol.upper(), days=365)
        ind = compute_indicators(df)
        q["indicators"] = ind
        q["score"] = score_stock(q, ind)["score"]
        q["recommendation"] = score_stock(q, ind)["recommendation"]
    except Exception:
        pass
    return q
@app.get("/v1/models")
def v1_models():
    return {"object": "list", "data": []}

@app.get("/favicon.ico")
def favicon():
    from fastapi.responses import Response
    return Response(status_code=204)
