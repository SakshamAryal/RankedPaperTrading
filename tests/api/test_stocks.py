from decimal import Decimal


def test_lookup_returns_price(client):
    response = client.get("/stocks/AAPL")

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "AAPL"
    assert Decimal(body["current_price"]) == Decimal("150.00")
    assert body["last_updated"]


def test_lookup_lowercase_symbol(client):
    assert client.get("/stocks/msft").json()["symbol"] == "MSFT"


def test_lookup_unknown_symbol_is_404(client):
    assert client.get("/stocks/FAKE").status_code == 404
