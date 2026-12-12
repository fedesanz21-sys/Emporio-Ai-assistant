"""Investments: a saved list (what you hold + a watchlist) and price charts.

Prices come from Yahoo Finance's public chart data (stocks, ETFs, indexes, crypto),
with CoinGecko as a backup for crypto. Neither needs an account."""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests

from .config import settings

log = logging.getLogger("emporio.investments")

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Emporio/2.0"}

# range -> Yahoo interval
RANGES = {
    "1d": "5m",
    "5d": "30m",
    "1mo": "1d",
    "6mo": "1d",
    "1y": "1d",
    "5y": "1wk",
}
_COINGECKO_DAYS = {"1d": 1, "5d": 5, "1mo": 30, "6mo": 180, "1y": 365, "5y": 1825}

_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


# ---------------------------------------------------------------- saved list


def load() -> list[dict[str, Any]]:
    try:
        data = json.loads(settings.investments_file.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save(items: list[dict[str, Any]]) -> None:
    settings.investments_file.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _find(items: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    q = query.strip().lower()
    for it in items:
        if q in (it["symbol"].lower(), it.get("name", "").lower()):
            return it
    for it in items:
        if q and q in it.get("name", "").lower():
            return it
    return None


def resolve(query: str) -> dict[str, str]:
    """Turn 'tesla' or 'bitcoin' into a ticker like TSLA or BTC-EUR."""
    q = query.strip()
    resp = requests.get(
        "https://query1.finance.yahoo.com/v1/finance/search",
        params={"q": q, "quotesCount": 6, "newsCount": 0},
        headers=_UA,
        timeout=10,
    )
    resp.raise_for_status()
    quotes = [x for x in resp.json().get("quotes", []) if x.get("symbol")]
    if not quotes:
        raise LookupError(f"Couldn't find an investment called '{query}'.")
    best = quotes[0]
    symbol = best["symbol"]
    kind = best.get("quoteType", "")
    if kind == "CRYPTOCURRENCY" and symbol.endswith("-USD") and settings.currency != "USD":
        symbol = symbol[:-4] + "-" + settings.currency
    name = best.get("shortname") or best.get("longname") or symbol
    if kind == "CRYPTOCURRENCY":
        name = name.split(" ")[0]  # "Bitcoin USD" -> "Bitcoin"
    return {"symbol": symbol, "name": name, "type": kind.lower() or "stock"}


def add(query: str, held: bool, quantity: float | None = None, avg_price: float | None = None) -> str:
    items = load()
    existing = _find(items, query)
    if existing:
        item = existing
    else:
        info = resolve(query)
        existing = next((i for i in items if i["symbol"] == info["symbol"]), None)
        item = existing or {**info}
        if not existing:
            items.append(item)
    item["held"] = bool(held)
    if quantity:
        item["quantity"] = float(quantity)
    if avg_price:
        item["avg_price"] = float(avg_price)
    save(items)
    where = "your investments" if held else "your watchlist"
    return f"Saved {item['name']} ({item['symbol']}) to {where}."


def remove(query: str) -> str:
    items = load()
    item = _find(items, query)
    if not item:
        return f"'{query}' isn't in the saved list."
    items.remove(item)
    save(items)
    return f"Removed {item['name']}."


# --------------------------------------------------------------------- prices


def _yahoo(symbol: str, rng: str) -> dict[str, Any]:
    resp = requests.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"range": rng, "interval": RANGES[rng], "includePrePost": "false"},
        headers=_UA,
        timeout=12,
    )
    resp.raise_for_status()
    result = resp.json()["chart"]["result"][0]
    meta = result["meta"]
    closes = result["indicators"]["quote"][0]["close"]
    points = [
        [int(t) * 1000, round(float(c), 6)]
        for t, c in zip(result.get("timestamp", []), closes)
        if c is not None
    ]
    price = meta.get("regularMarketPrice") or (points[-1][1] if points else None)
    if price is not None and points:
        points[-1][1] = float(price)
    return {
        "symbol": symbol,
        "name": meta.get("longName") or meta.get("shortName") or symbol,
        "currency": meta.get("currency", ""),
        "price": price,
        "points": points,
        "source": "Yahoo Finance",
    }


def _coingecko(name: str, rng: str) -> dict[str, Any]:
    search = requests.get(
        "https://api.coingecko.com/api/v3/search", params={"query": name}, timeout=10
    ).json()
    coin = search["coins"][0]
    vs = settings.currency.lower()
    data = requests.get(
        f"https://api.coingecko.com/api/v3/coins/{coin['id']}/market_chart",
        params={"vs_currency": vs, "days": _COINGECKO_DAYS[rng]},
        timeout=12,
    ).json()
    points = [[int(t), float(p)] for t, p in data["prices"]]
    return {
        "symbol": coin.get("symbol", "").upper(),
        "name": coin["name"],
        "currency": settings.currency,
        "price": points[-1][1] if points else None,
        "points": points,
        "source": "CoinGecko",
    }


def chart(symbol: str, rng: str = "1mo", name: str = "", kind: str = "") -> dict[str, Any]:
    rng = rng if rng in RANGES else "1mo"
    key = (symbol, rng)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    try:
        data = _yahoo(symbol, rng)
    except Exception as exc:
        if kind != "cryptocurrency":
            raise
        log.info("Yahoo failed for %s (%s), trying CoinGecko", symbol, exc)
        data = _coingecko(name or symbol.split("-")[0], rng)
    pts = data["points"]
    first = pts[0][1] if pts else None
    data["change_pct"] = (
        round((data["price"] - first) / first * 100, 2) if first and data["price"] else None
    )
    data["range"] = rng
    _cache[key] = (time.time(), data)
    return data


def show(queries: list[str], rng: str = "1mo") -> dict[str, Any]:
    """Charts for the asked-for investments, or for everything saved if none asked."""
    items = load()
    targets: list[dict[str, Any]] = []
    for q in queries:
        saved = _find(items, q)
        targets.append(saved or {**resolve(q), "held": False, "unsaved": True})
    if not queries:
        targets = sorted(items, key=lambda i: not i.get("held"))
    if not targets:
        return {"range": rng, "items": [], "empty": True}

    def one(item: dict[str, Any]) -> dict[str, Any]:
        try:
            c = chart(item["symbol"], rng, item.get("name", ""), item.get("type", ""))
        except Exception as exc:
            return {**item, "error": f"{type(exc).__name__}: {exc}"}
        out = {**item, **{k: c[k] for k in ("currency", "price", "points", "change_pct", "source")}}
        out["name"] = item.get("name") or c["name"]
        if item.get("quantity") and c["price"]:
            out["value"] = round(item["quantity"] * c["price"], 2)
            if item.get("avg_price"):
                out["gain_pct"] = round((c["price"] - item["avg_price"]) / item["avg_price"] * 100, 2)
        return out

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, targets[:12]))
    return {"range": rng, "items": results}


def spoken_summary(data: dict[str, Any]) -> str:
    """Compact text for the brain (no chart points)."""
    if data.get("empty"):
        return "No investments are saved yet. Ask what they hold or want to watch, then use add_investment."
    lines = [f"Showing charts on screen for range {data['range']}."]
    for i in data["items"]:
        if i.get("error"):
            lines.append(f"{i.get('name', i.get('symbol'))}: couldn't load ({i['error']}).")
            continue
        bits = [
            f"{i['name']} ({i['symbol']}, {'held' if i.get('held') else 'watching'})",
            f"price {i['price']:.2f} {i['currency']}" if i.get("price") is not None else "",
            f"change over range {i['change_pct']:+.2f}%" if i.get("change_pct") is not None else "",
        ]
        if i.get("value") is not None:
            bits.append(f"position value {i['value']:.2f} {i['currency']}")
        if i.get("gain_pct") is not None:
            bits.append(f"total gain {i['gain_pct']:+.2f}% vs. average buy price")
        lines.append(", ".join(b for b in bits if b) + ".")
    return "\n".join(lines)
