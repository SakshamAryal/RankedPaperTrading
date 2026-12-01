from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.stock_price import StockPrice
from app.utils.market_data import get_symbol_info

PRICE_STALE_AFTER = timedelta(minutes=1)


def _price_from_info(info: dict[str, Any]) -> Decimal:
    raw = info.get("regularMarketPrice")
    if raw is None:
        raise HTTPException(status_code=503, detail="Couldn't get a price right now")
    price = Decimal(str(raw))
    if not price.is_finite() or price <= 0:
        raise HTTPException(status_code=503, detail="Couldn't get a price right now")
    return price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_current_price(symbol: str, db: Session) -> StockPrice:
    symbol = symbol.upper()
    stock_price = db.query(StockPrice).filter(StockPrice.symbol == symbol).first()
    now = datetime.now(timezone.utc)

    if stock_price and now - stock_price.last_updated.replace(tzinfo=timezone.utc) < PRICE_STALE_AFTER:
        return stock_price
    return save_price(symbol, get_symbol_info(symbol), db)


def save_price(symbol: str, info: dict[str, Any], db: Session) -> StockPrice:
    symbol = symbol.upper()
    price = _price_from_info(info)
    now = datetime.now(timezone.utc)

    stock_price = db.query(StockPrice).filter(StockPrice.symbol == symbol).first()
    if stock_price:
        stock_price.current_price = price
        stock_price.last_updated = now
    else:
        stock_price = StockPrice(symbol=symbol, current_price=price, last_updated=now)
        db.add(stock_price)
    db.commit()
    db.refresh(stock_price)
    return stock_price
