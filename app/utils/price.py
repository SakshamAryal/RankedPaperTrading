from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.stock_price import StockPrice
from app.utils.market_data import get_latest_prices, get_symbol_info, parse_price

PRICE_STALE_AFTER = timedelta(minutes=1)


def _price_from_info(info: dict[str, Any]) -> Decimal:
    price = parse_price(info.get("regularMarketPrice"))
    if price is None:
        raise HTTPException(status_code=503, detail="Couldn't get a price right now")
    return price


def _is_fresh(stock_price: StockPrice) -> bool:
    age = datetime.now(timezone.utc) - stock_price.last_updated.replace(tzinfo=timezone.utc)
    return age < PRICE_STALE_AFTER


def _write_price(stock_price: Optional[StockPrice], symbol: str, price: Decimal, db: Session) -> StockPrice:
    now = datetime.now(timezone.utc)
    if stock_price:
        stock_price.current_price = price
        stock_price.last_updated = now
    else:
        stock_price = StockPrice(symbol=symbol, current_price=price, last_updated=now)
        db.add(stock_price)
    return stock_price


def get_current_price(symbol: str, db: Session) -> StockPrice:
    symbol = symbol.upper()
    stock_price = db.query(StockPrice).filter(StockPrice.symbol == symbol).first()
    if stock_price and _is_fresh(stock_price):
        return stock_price
    return save_price(symbol, get_symbol_info(symbol), db)


def save_price(symbol: str, info: dict[str, Any], db: Session) -> StockPrice:
    symbol = symbol.upper()
    price = _price_from_info(info)
    stock_price = db.query(StockPrice).filter(StockPrice.symbol == symbol).first()
    stock_price = _write_price(stock_price, symbol, price, db)
    db.commit()
    db.refresh(stock_price)
    return stock_price


def get_current_prices(symbols: list[str], db: Session) -> dict[str, Decimal]:
    symbols = list({s.upper() for s in symbols})
    if not symbols:
        return {}

    rows = {row.symbol: row for row in db.query(StockPrice).filter(StockPrice.symbol.in_(symbols))}
    stale = [s for s in symbols if s not in rows or not _is_fresh(rows[s])]
    fetched = get_latest_prices(stale)
    for symbol, price in fetched.items():
        rows[symbol] = _write_price(rows.get(symbol), symbol, price, db)
    if any(s not in rows for s in symbols):
        raise HTTPException(status_code=503, detail="Couldn't get a price right now")
    prices = {s: rows[s].current_price for s in symbols}
    if fetched:
        db.commit()
    return prices
