"""Data layer for PSX system: wraps psxdata, caches, theme + shariah classification."""
import json
import time
from pathlib import Path

import pandas as pd

import psxdata

BASE = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE / "data_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
SCREENER_CACHE = CACHE_DIR / "screener.json"
SHARIAH_CACHE = CACHE_DIR / "shariah.json"
SCREENER_TTL = 15 * 60

THEME_BY_SECTOR = {
    801: "Aggressive", 802: "Aggressive", 803: "Aggressive", 804: "Aggressive",
    805: "Aggressive", 806: "Defensive", 807: "Defensive", 808: "Aggressive",
    809: "Aggressive", 810: "Defensive", 811: "Aggressive", 812: "Defensive",
    813: "Defensive", 814: "Aggressive", 815: "Defensive", 816: "Export",
    818: "Aggressive", 819: "Defensive", 820: "Aggressive", 821: "Aggressive",
    822: "Aggressive", 823: "Defensive", 824: "Aggressive", 825: "Aggressive",
    826: "Aggressive", 827: "Export", 828: "Export", 829: "Export",
    830: "Export", 831: "Export", 832: "Defensive", 833: "Aggressive",
    834: "Aggressive", 835: "Export", 836: "Defensive", 837: "Defensive",
    838: "Aggressive", 839: "Export",
}

_sector_name_cache = None
_shariah_set = None


def sector_name(code):
    global _sector_name_cache
    if _sector_name_cache is None:
        try:
            sdf = psxdata.sectors()
            _sector_name_cache = {int(r["sector_code"]): r["sector_name"] for _, r in sdf.iterrows()}
        except Exception:
            _sector_name_cache = {}
    try:
        return _sector_name_cache.get(int(code), f"Sector {code}")
    except (ValueError, TypeError):
        return str(code)


def theme_for_sector(code):
    try:
        return THEME_BY_SECTOR.get(int(code), "Aggressive")
    except (ValueError, TypeError):
        return "Aggressive"


def _norm_sym(s):
    s = str(s).strip().upper()
    for suf in ("XD", "XR", "XB", "XW"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[:-len(suf)]
    return s


def get_shariah_set() -> set:
    global _shariah_set
    if _shariah_set is not None:
        return _shariah_set
    # disk cache
    if SHARIAH_CACHE.exists():
        try:
            data = json.loads(SHARIAH_CACHE.read_text(encoding="utf-8"))
            _shariah_set = set(data)
            return _shariah_set
        except Exception:
            pass
    try:
        syms = psxdata.tickers(index="KMIALLSHR")
        base = {_norm_sym(s) for s in syms}
        _shariah_set = base
        SHARIAH_CACHE.write_text(json.dumps(sorted(base)), encoding="utf-8")
        return _shariah_set
    except Exception:
        _shariah_set = set()
        return _shariah_set


def is_shariah(symbol) -> bool:
    return _norm_sym(symbol) in get_shariah_set()


def _clean_screener(df: pd.DataFrame) -> list[dict]:
    rows = []
    shariah = get_shariah_set()
    for _, r in df.iterrows():
        sym = str(r["symbol"]).strip()
        if not sym:
            continue
        # skip rights/debt instruments
        if sym.endswith("R") and len(sym) > 1 and sym[:-1].isalpha():
            # rights issue tickers like "LUCKR" - keep? skip to reduce noise
            pass
        sector_code = r.get("sector")
        try:
            sc = int(sector_code) if pd.notna(sector_code) else None
        except (ValueError, TypeError):
            sc = None
        listed = str(r.get("listed_in") or "").strip()
        if not listed:
            continue
        price = float(r.get("price") or 0)
        if price <= 0:
            continue
        # skip obvious debt/mutual fund/ETF? keep equities only by listed_in containing ALLSHR or KSE
        if "ALLSHR" not in listed and "KSE" not in listed and "KMI" not in listed:
            continue
        rows.append({
            "symbol": sym,
            "sector_code": sc,
            "sector": sector_name(sc) if sc is not None else "Unknown",
            "theme": theme_for_sector(sc) if sc is not None else "Aggressive",
            "shariah": _norm_sym(sym) in shariah,
            "listed_in": listed,
            "price": price,
            "change_pct": float(r.get("change_pct") or 0),
            "change_1y_pct": float(r.get("change_1y_pct") or 0),
            "pe_ratio": float(r.get("pe_ratio") or 0),
            "dividend_yield": float(r.get("dividend_yield") or 0),
            "free_float": None if pd.isna(r.get("free_float")) else float(r.get("free_float")),
            "volume_avg_30d": None if pd.isna(r.get("volume_avg_30d")) else float(r.get("volume_avg_30d")),
        })
    return rows


_screener_cache_mem = {"data": None, "ts": 0}


def get_screener(force: bool = False) -> list[dict]:
    global _screener_cache_mem
    now = time.time()
    if not force and _screener_cache_mem["data"] is not None and now - _screener_cache_mem["ts"] < SCREENER_TTL:
        return _screener_cache_mem["data"]
    if not force and SCREENER_CACHE.exists():
        try:
            age = now - SCREENER_CACHE.stat().st_mtime
            if age < SCREENER_TTL:
                data = json.loads(SCREENER_CACHE.read_text(encoding="utf-8"))
                _screener_cache_mem = {"data": data, "ts": now}
                return data
        except Exception:
            pass
    try:
        df = psxdata.screener()
        data = _clean_screener(df)
    except Exception as e:
        if SCREENER_CACHE.exists():
            try:
                data = json.loads(SCREENER_CACHE.read_text(encoding="utf-8"))
                _screener_cache_mem = {"data": data, "ts": now}
                return data
            except Exception:
                pass
        raise RuntimeError(f"Failed to fetch screener: {e}")
    try:
        SCREENER_CACHE.write_text(json.dumps(data), encoding="utf-8")
    except Exception:
        pass
    _screener_cache_mem = {"data": data, "ts": now}
    return data


def get_history(symbol: str, days: int = 730) -> pd.DataFrame:
    s = (symbol or "").strip().upper()
    candidates = [resolve_symbol(s), s]
    # strip ex-dividend suffix for historical lookup
    base = s
    for suf in ("XD", "XR", "XB", "XW"):
        if base.endswith(suf):
            base = base[:-len(suf)]
    if base not in candidates:
        candidates.append(base)
    df = pd.DataFrame()
    for c in candidates:
        try:
            df = psxdata.stocks(c)
            if df is not None and not df.empty:
                break
        except Exception:
            df = pd.DataFrame()
    if df is None:
        df = pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)
    if days and days > 0:
        cutoff = df["date"].max() - pd.Timedelta(days=days)
        df = df[df["date"] >= cutoff].reset_index(drop=True)
    return df


def resolve_symbol(symbol: str) -> str:
    """Map a base ticker to its currently-tradable PSX ticker (handles XD/XR suffixes)."""
    s = (symbol or "").strip().upper()
    if not s:
        return s
    try:
        screener = get_screener()
    except Exception:
        screener = []
    syms = {r["symbol"] for r in screener}
    if s in syms:
        return s
    for suf in ("XD", "XR", "XB", "XW"):
        if s + suf in syms:
            return s + suf
    # partial contains
    cands = [x for x in syms if x.startswith(s)]
    if cands:
        return sorted(cands)[0]
    return s


def get_quote(symbol: str) -> dict | None:
    symbol = resolve_symbol(symbol)
    try:
        q = psxdata.quote(symbol)
        if q is None or q.empty:
            return None
        r = q.iloc[0]
        sc = r.get("sector")
        try:
            sc = int(sc) if pd.notna(sc) else None
        except (ValueError, TypeError):
            sc = None
        return {
            "symbol": str(r.get("symbol", symbol)),
            "sector_code": sc,
            "sector": sector_name(sc) if sc is not None else "Unknown",
            "theme": theme_for_sector(sc) if sc is not None else "Aggressive",
            "shariah": is_shariah(symbol),
            "price": float(r.get("price") or 0),
            "change_pct": float(r.get("change_pct") or 0),
            "change_1y_pct": float(r.get("change_1y_pct") or 0),
            "pe_ratio": float(r.get("pe_ratio") or 0),
            "dividend_yield": float(r.get("dividend_yield") or 0),
            "volume_avg_30d": None if pd.isna(r.get("volume_avg_30d")) else float(r.get("volume_avg_30d")),
        }
    except Exception:
        return None


def list_symbols() -> list[str]:
    try:
        return sorted({r["symbol"] for r in get_screener()})
    except Exception:
        return []


def market_status() -> dict:
    from datetime import datetime, time as dtime, timezone, timedelta
    tz = timezone(timedelta(hours=5))
    now = datetime.now(tz)
    weekday = now.weekday()
    open_t = dtime(9, 30)
    close_t = dtime(15, 30)
    is_weekday = weekday < 5
    t = now.time()
    open_now = is_weekday and (open_t <= t <= close_t)
    return {
        "now": now.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "is_open": open_now,
        "label": "OPEN (live prices)" if open_now else "CLOSED (EOD prices)",
    }
