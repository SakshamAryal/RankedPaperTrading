"""
Fixtures for route tests only (this conftest applies to tests/api/).

Routes reach Yahoo through three names, all faked by `fake_yahoo`:
  portfolio valuation -> price.get_latest_prices
  GET /stocks/{sym}   -> price.get_symbol_info
  POST .../trades     -> trade service's get_symbol_info
"""
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models import User
from app.services import trade as trade_service
from app.utils import price
from app.utils.password import hash_password
from tests.conftest import PASSWORD


class FakeYahoo:
    """Known symbols and their prices. Tests change `prices` or `market_state` to set up a scenario."""

    def __init__(self):
        self.prices = {"AAPL": "150.00", "MSFT": "400.00"}
        self.market_state = "REGULAR"

    def get_symbol_info(self, symbol):
        if symbol not in self.prices:
            raise HTTPException(status_code=404, detail=f"Symbol '{symbol}' not found")
        return {"quoteType": "EQUITY", "marketState": self.market_state,
                "regularMarketPrice": float(self.prices[symbol])}

    def get_latest_prices(self, symbols):
        return {s: Decimal(self.prices[s]) for s in symbols if s in self.prices}


@pytest.fixture(autouse=True)
def fake_yahoo(monkeypatch):
    """Autouse: no route test can reach the real network, even by accident."""
    fake = FakeYahoo()
    monkeypatch.setattr(price, "get_symbol_info", fake.get_symbol_info)
    monkeypatch.setattr(price, "get_latest_prices", fake.get_latest_prices)
    monkeypatch.setattr(trade_service, "get_symbol_info", fake.get_symbol_info)
    return fake


@pytest.fixture
def make_portfolio(client):
    """Creates a portfolio through the API and returns the response body."""
    def make(headers, name="Main", cash="1000.00"):
        response = client.post("/portfolios", json={"name": name, "cash_balance": cash}, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()
    return make


@pytest.fixture
def portfolio(make_portfolio, auth_headers):
    """A $1,000 portfolio owned by `user`. The user is left with $9,000 unallocated."""
    return make_portfolio(auth_headers)


@pytest.fixture
def other_headers(client, db):
    """Auth headers for a second user, for ownership tests."""
    bob = User(username="bob", email="bob@example.com", hashed_password=hash_password(PASSWORD))
    db.add(bob)
    db.commit()
    response = client.post("/auth/token", data={"username": "bob", "password": PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def other_portfolio(make_portfolio, other_headers):
    """A portfolio owned by the second user."""
    return make_portfolio(other_headers, name="Bob's")
