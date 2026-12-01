from decimal import Decimal


def trades_url(portfolio) -> str:
    return f"/portfolios/{portfolio['id']}/trades"


def trade(client, headers, portfolio, **body):
    return client.post(trades_url(portfolio), json=body, headers=headers)


def test_buy_updates_cash_and_holdings(client, auth_headers, portfolio):
    response = trade(client, auth_headers, portfolio, symbol="aapl", type="buy", quantity="2")

    assert response.status_code == 201
    body = response.json()
    assert body["symbol"] == "AAPL"
    assert Decimal(body["price_per_share"]) == Decimal("150.00")
    assert Decimal(body["quantity"]) == Decimal("2")

    after = client.get(f"/portfolios/{portfolio['id']}", headers=auth_headers).json()
    assert Decimal(after["cash_balance"]) == Decimal("700.00")
    [holding] = after["stocks"]
    assert holding["symbol"] == "AAPL"
    assert Decimal(holding["quantity"]) == Decimal("2")
    # trades never change net_deposited
    assert Decimal(after["net_deposited"]) == Decimal("1000.00")


def test_buy_by_amount(client, auth_headers, portfolio):
    response = trade(client, auth_headers, portfolio, symbol="AAPL", type="buy", amount="100.00")

    assert response.status_code == 201
    assert Decimal(response.json()["quantity"]) == Decimal("0.666666")


def test_buy_more_than_cash_is_400(client, auth_headers, portfolio):
    response = trade(client, auth_headers, portfolio, symbol="AAPL", type="buy", quantity="7")

    assert response.status_code == 400


def test_sell_more_than_held_is_400(client, auth_headers, portfolio):
    trade(client, auth_headers, portfolio, symbol="AAPL", type="buy", quantity="1")

    response = trade(client, auth_headers, portfolio, symbol="AAPL", type="sell", quantity="2")

    assert response.status_code == 400


def test_market_closed_is_409(client, auth_headers, portfolio, fake_yahoo):
    fake_yahoo.market_state = "CLOSED"

    response = trade(client, auth_headers, portfolio, symbol="AAPL", type="buy", quantity="1")

    assert response.status_code == 409


def test_unknown_symbol_is_404(client, auth_headers, portfolio):
    response = trade(client, auth_headers, portfolio, symbol="FAKE", type="buy", quantity="1")

    assert response.status_code == 404


def test_both_quantity_and_amount_is_422(client, auth_headers, portfolio):
    response = trade(client, auth_headers, portfolio, symbol="AAPL", type="buy", quantity="1", amount="1.00")

    assert response.status_code == 422


def test_trade_in_other_users_portfolio_is_404(client, auth_headers, other_portfolio):
    response = trade(client, auth_headers, other_portfolio, symbol="AAPL", type="buy", quantity="1")

    assert response.status_code == 404


def test_list_trades_newest_first(client, auth_headers, portfolio):
    trade(client, auth_headers, portfolio, symbol="AAPL", type="buy", quantity="2")
    trade(client, auth_headers, portfolio, symbol="AAPL", type="sell", quantity="1")

    response = client.get(trades_url(portfolio), headers=auth_headers)

    assert response.status_code == 200
    assert [t["type"] for t in response.json()] == ["sell", "buy"]


def test_list_other_users_trades_is_404(client, auth_headers, other_portfolio):
    assert client.get(trades_url(other_portfolio), headers=auth_headers).status_code == 404
