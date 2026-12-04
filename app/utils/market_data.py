from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional

import yfinance as yf
from curl_cffi.requests.exceptions import HTTPError
from fastapi import HTTPException
from yfinance.exceptions import YFRateLimitError, YFTickerMissingError

# Make yfinance raise HTTP errors instead of logging them and returning an empty result,
# so a blocked request (401/403) isn't mistaken for an unknown symbol.
yf.config.debug.hide_exceptions = False


def get_market_state(info: dict[str, Any]) -> str | None:
    market_state = info.get("marketState")
    return market_state

def get_symbol_info(symbol: str) -> dict[str, Any]:
    try:
        info = yf.Ticker(symbol).info
    except YFRateLimitError:
        raise HTTPException(status_code=503, detail="Try again later")
    except YFTickerMissingError:
        raise HTTPException(status_code=404, detail=f"Symbol '{symbol}' not found")
    except HTTPError as e:
        status = getattr(e.response, "status_code", None)
        if status == 404:
            raise HTTPException(status_code=404, detail=f"Symbol '{symbol}' not found")
        if status in (401, 403):
            raise HTTPException(
                status_code=503,
                detail="Yahoo Finance is blocking price requests from this server. "
                "Run the API locally for live prices: "
                "https://github.com/SakshamAryal/RankedPaperTrading#running-locally",
            )
        raise HTTPException(status_code=503, detail="Couldn't check right now")
    except Exception:
        raise HTTPException(status_code=503, detail="Couldn't check right now")
    if not info.get("quoteType"):
        raise HTTPException(status_code=404, detail=f"Symbol '{symbol}' not found")
    if info["quoteType"] not in ("EQUITY", "ETF"):
        raise HTTPException(status_code=400, detail=f"Symbol '{symbol}' not supported")
    return info


def parse_price(raw: Any) -> Optional[Decimal]:
    """Turn a raw Yahoo number into a price in cents, or None if it isn't a usable price."""
    if raw is None:
        return None
    price = Decimal(str(raw))
    if not price.is_finite() or price <= 0:
        return None
    return price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_latest_prices(symbols: list[str]) -> dict[str, Decimal]:
    """
    One Yahoo request for many symbols. Only symbols with a usable price are returned.
    yf.download doesn't raise on bad symbols or failed requests, it just leaves them out
    or NaN, so callers must handle missing symbols themselves.
    """
    if not symbols:
        return {}
    try:
        data = yf.download(symbols, period="1d", progress=False, multi_level_index=True)
    except Exception:
        return {}
    if data.empty:
        return {}

    # ffill: symbols on different exchanges can land on different last rows
    closes = data["Close"].ffill().iloc[-1]
    prices = {}
    for symbol in symbols:
        price = parse_price(closes.get(symbol))
        if price is not None:
            prices[symbol] = price
    return prices
