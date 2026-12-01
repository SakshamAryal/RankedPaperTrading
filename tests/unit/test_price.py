from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models import StockPrice
from app.utils import price
from app.utils.price import PRICE_STALE_AFTER, get_current_price, get_current_prices

FRESH = timedelta(seconds=0)
STALE = PRICE_STALE_AFTER + timedelta(minutes=1)


def add_price(db, symbol: str, amount: str, age: timedelta) -> StockPrice:
    row = StockPrice(symbol=symbol, current_price=Decimal(amount),
                     last_updated=datetime.now(timezone.utc) - age)
    db.add(row)
    db.commit()
    return row


def rows_for(db, symbol: str) -> list[StockPrice]:
    return db.query(StockPrice).filter(StockPrice.symbol == symbol).all()


def yahoo_must_not_be_called(*args):
    pytest.fail("Yahoo was called but the price should have come from the cache")


def no_symbols_fetched(symbols):
    """Stands in for get_latest_prices. An empty list is fine: it never reaches the network."""
    if symbols:
        pytest.fail(f"Fetched {symbols} but every price should have come from the cache")
    return {}


def fake_info(amount):
    return lambda symbol: {"quoteType": "EQUITY", "regularMarketPrice": amount}


def fake_latest_prices(prices: dict[str, str], calls: list):
    """Stands in for get_latest_prices: records each symbol list it gets, returns only the known ones."""
    def latest(symbols):
        calls.append(sorted(symbols))
        return {s: Decimal(prices[s]) for s in symbols if s in prices}
    return latest


# get_current_price

def test_fresh_row_served_from_cache(monkeypatch, db):
    add_price(db, "AAPL", "150.00", FRESH)
    monkeypatch.setattr(price, "get_symbol_info", yahoo_must_not_be_called)

    assert get_current_price("AAPL", db).current_price == Decimal("150.00")


def test_stale_row_refetched_in_place(monkeypatch, db):
    row = add_price(db, "AAPL", "150.00", STALE)
    old_updated = row.last_updated
    monkeypatch.setattr(price, "get_symbol_info", fake_info(155.5))

    result = get_current_price("AAPL", db)

    assert result.id == row.id
    assert result.current_price == Decimal("155.50")
    assert result.last_updated > old_updated
    assert len(rows_for(db, "AAPL")) == 1


def test_missing_row_fetched_and_created(monkeypatch, db):
    monkeypatch.setattr(price, "get_symbol_info", fake_info(150))

    get_current_price("AAPL", db)

    [row] = rows_for(db, "AAPL")
    assert row.current_price == Decimal("150.00")


def test_symbol_stored_uppercase(monkeypatch, db):
    monkeypatch.setattr(price, "get_symbol_info", fake_info(150))

    assert get_current_price("aapl", db).symbol == "AAPL"


@pytest.mark.parametrize("amount", [None, 0, -1, float("nan")])
def test_unusable_price_is_503_and_not_saved(monkeypatch, db, amount):
    monkeypatch.setattr(price, "get_symbol_info", fake_info(amount))

    with pytest.raises(HTTPException) as exc:
        get_current_price("AAPL", db)
    assert exc.value.status_code == 503
    assert rows_for(db, "AAPL") == []


# get_current_prices

def test_no_symbols_returns_empty(monkeypatch, db):
    monkeypatch.setattr(price, "get_latest_prices", yahoo_must_not_be_called)

    assert get_current_prices([], db) == {}


def test_all_fresh_skips_yahoo(monkeypatch, db):
    add_price(db, "AAPL", "150.00", FRESH)
    add_price(db, "MSFT", "400.00", FRESH)
    monkeypatch.setattr(price, "get_latest_prices", no_symbols_fetched)

    assert get_current_prices(["AAPL", "MSFT"], db) == {
        "AAPL": Decimal("150.00"),
        "MSFT": Decimal("400.00"),
    }


def test_only_stale_and_missing_are_fetched(monkeypatch, db):
    add_price(db, "AAPL", "150.00", FRESH)
    add_price(db, "MSFT", "400.00", STALE)
    calls = []
    monkeypatch.setattr(price, "get_latest_prices",
                        fake_latest_prices({"MSFT": "410.00", "NVDA": "900.00"}, calls))

    prices = get_current_prices(["AAPL", "MSFT", "NVDA"], db)

    assert calls == [["MSFT", "NVDA"]]
    assert prices == {
        "AAPL": Decimal("150.00"),
        "MSFT": Decimal("410.00"),
        "NVDA": Decimal("900.00"),
    }
    assert rows_for(db, "MSFT")[0].current_price == Decimal("410.00")
    assert rows_for(db, "NVDA")[0].current_price == Decimal("900.00")


def test_symbol_missing_from_yahoo_is_503(monkeypatch, db):
    calls = []
    monkeypatch.setattr(price, "get_latest_prices", fake_latest_prices({"AAPL": "150.00"}, calls))

    with pytest.raises(HTTPException) as exc:
        get_current_prices(["AAPL", "FAKE"], db)
    assert exc.value.status_code == 503


def test_duplicate_symbols_fetched_once(monkeypatch, db):
    calls = []
    monkeypatch.setattr(price, "get_latest_prices", fake_latest_prices({"AAPL": "150.00"}, calls))

    prices = get_current_prices(["aapl", "AAPL"], db)

    assert calls == [["AAPL"]]
    assert prices == {"AAPL": Decimal("150.00")}
