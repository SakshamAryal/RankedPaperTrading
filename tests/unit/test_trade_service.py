from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models import StockPrice
from app.models.portfolio import Portfolio
from app.models.stock import Stock
from app.models.trade import Trade
from app.schemas.trade import TradeCreate
from app.services import trade as trade_service
from app.services.trade import buy, execute_trade, get_quantity, sell
from app.utils import market_data


def make_portfolio(cash: str) -> Portfolio:
    return Portfolio(cash_balance=Decimal(cash))


def make_stock_price(price: str) -> StockPrice:
    return StockPrice(symbol="AAPL", current_price=Decimal(price))


def fake_symbol_info(market_state: str, price: float = 150.0):
    """Stands in for get_symbol_info: one Yahoo info dict carries both market state and price."""
    info = {"quoteType": "EQUITY", "marketState": market_state, "regularMarketPrice": price}
    return lambda symbol: info


def test_execute_trade_unsupported_symbol(monkeypatch):
    info = {"quoteType": "CRYPTOCURRENCY", "marketState": "REGULAR"}
    monkeypatch.setattr(market_data.yf, "Ticker", lambda symbol: SimpleNamespace(info=info))
    trade = TradeCreate(symbol="btc-usd", type="buy", quantity=Decimal("1"))

    # Rejected before the DB is touched, so no session is needed.
    with pytest.raises(HTTPException) as exc:
        execute_trade(make_portfolio("1000.00"), trade, db=None)
    assert exc.value.status_code == 400


def test_buy_insufficient_funds():
    portfolio = make_portfolio("100.00")
    price = make_stock_price("150.00")

    with pytest.raises(HTTPException) as exc:
        buy(None, price, Decimal("1"), portfolio)
    assert exc.value.status_code == 400
    assert portfolio.cash_balance == Decimal("100.00")


def test_buy_success_new_holding():
    portfolio = make_portfolio("1000.00")
    price = make_stock_price("150.00")

    stock = buy(None, price, Decimal("2"), portfolio)

    assert stock.symbol == "AAPL"
    assert stock.quantity == Decimal("2")
    assert stock.avg_price == Decimal("150.00")
    assert portfolio.cash_balance == Decimal("700.00")
    assert stock in portfolio.stocks


def test_execute_trade_market_closed(monkeypatch):
    monkeypatch.setattr(trade_service, "get_symbol_info", fake_symbol_info("CLOSED"))
    trade = TradeCreate(symbol="AAPL", type="buy", quantity=Decimal("1"))

    with pytest.raises(HTTPException) as exc:
        execute_trade(make_portfolio("1000.00"), trade, db=None)
    assert exc.value.status_code == 409


def test_execute_trade_saves_trade(monkeypatch, db, user):
    monkeypatch.setattr(trade_service, "get_symbol_info", fake_symbol_info("REGULAR", 150.0))
    portfolio = Portfolio(name="Main", cash_balance=Decimal("1000.00"), user_id=user.id)
    db.add(portfolio)
    db.commit()
    trade = TradeCreate(symbol="aapl", type="buy", quantity=Decimal("2"))

    new_trade = execute_trade(portfolio, trade, db)

    saved = db.get(Trade, new_trade.id)
    assert saved.symbol == "AAPL"
    assert saved.type == "buy"
    assert saved.quantity == Decimal("2")
    assert saved.price_per_share == Decimal("150.00")
    assert saved.stock.portfolio_id == portfolio.id
    assert portfolio.cash_balance == Decimal("700.00")


def test_sell_more_than_held():
    portfolio = make_portfolio("0.00")
    stock = Stock(symbol="AAPL", quantity=Decimal("1"), avg_price=Decimal("150.00"))

    with pytest.raises(HTTPException) as exc:
        sell(stock, make_stock_price("150.00"), Decimal("2"), portfolio)
    assert exc.value.status_code == 400
    assert stock.quantity == Decimal("1")
    assert portfolio.cash_balance == Decimal("0.00")


@pytest.mark.parametrize("field", ["quantity", "amount"])
@pytest.mark.parametrize("value", ["-1", "0"])
def test_trade_rejects_non_positive(field, value):
    with pytest.raises(ValidationError):
        TradeCreate(symbol="AAPL", type="sell", **{field: Decimal(value)})


def test_get_quantity_from_amount_rounds_down():
    trade = TradeCreate(symbol="AAPL", type="buy", amount=Decimal("100.00"))

    quantity = get_quantity(trade, make_stock_price("150.00"))

    assert quantity == Decimal("0.666666")
    assert quantity > 0


def test_get_quantity_amount_too_small():
    # $0.01 / $50,000 = 0.0000002 shares, which rounds down to 0 at 6 decimals.
    trade = TradeCreate(symbol="AAPL", type="buy", amount=Decimal("0.01"))

    with pytest.raises(HTTPException) as exc:
        get_quantity(trade, make_stock_price("50000.00"))
    assert exc.value.status_code == 400


def test_buy_existing_holding_updates_avg_price():
    portfolio = make_portfolio("1000.00")
    stock = Stock(symbol="AAPL", quantity=Decimal("1"), avg_price=Decimal("100.00"))

    # (1 × $100 + 2 × $150) / 3 shares = $133.333… → $133.33
    result = buy(stock, make_stock_price("150.00"), Decimal("2"), portfolio)

    assert result is stock
    assert stock.quantity == Decimal("3")
    assert stock.avg_price == Decimal("133.33")
    assert portfolio.cash_balance == Decimal("700.00")


def test_sell_success():
    portfolio = make_portfolio("0.00")
    stock = Stock(symbol="AAPL", quantity=Decimal("3"), avg_price=Decimal("100.00"))

    sell(stock, make_stock_price("150.00"), Decimal("1"), portfolio)

    assert stock.quantity == Decimal("2")
    assert stock.avg_price == Decimal("100.00")
    assert portfolio.cash_balance == Decimal("150.00")


def test_sell_cash_rounds_half_up():
    portfolio = make_portfolio("0.00")
    stock = Stock(symbol="AAPL", quantity=Decimal("1"), avg_price=Decimal("150.00"))

    # 0.333333 × $150 = $49.99995 → $50.00
    sell(stock, make_stock_price("150.00"), Decimal("0.333333"), portfolio)

    assert portfolio.cash_balance == Decimal("50.00")


def test_sell_no_holding():
    portfolio = make_portfolio("0.00")

    with pytest.raises(HTTPException) as exc:
        sell(None, make_stock_price("150.00"), Decimal("1"), portfolio)
    assert exc.value.status_code == 400
    assert portfolio.cash_balance == Decimal("0.00")
