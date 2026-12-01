from decimal import Decimal

import pytest


def money(value) -> Decimal:
    """Responses serialize Decimal as a string; compare as Decimal."""
    return Decimal(str(value))


def user_cash(client, headers) -> Decimal:
    return money(client.get("/users/me", headers=headers).json()["cash_balance"])


# create

def test_create_moves_cash_from_user(client, auth_headers):
    response = client.post("/portfolios", json={"name": "Main", "cash_balance": "1000.00"}, headers=auth_headers)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Main"
    assert money(body["cash_balance"]) == Decimal("1000.00")
    assert money(body["net_deposited"]) == Decimal("1000.00")
    assert money(body["total_balance"]) == Decimal("1000.00")
    assert body["stocks"] == []
    assert user_cash(client, auth_headers) == Decimal("9000.00")


def test_create_more_than_user_cash_is_400(client, auth_headers):
    response = client.post("/portfolios", json={"name": "Main", "cash_balance": "10000.01"}, headers=auth_headers)

    assert response.status_code == 400
    assert user_cash(client, auth_headers) == Decimal("10000.00")


def test_create_duplicate_name_is_409(client, auth_headers, portfolio):
    response = client.post("/portfolios", json={"name": "Main", "cash_balance": "1.00"}, headers=auth_headers)

    assert response.status_code == 409


@pytest.mark.parametrize("cash", ["0", "-5.00"])
def test_create_non_positive_cash_is_422(client, auth_headers, cash):
    response = client.post("/portfolios", json={"name": "Main", "cash_balance": cash}, headers=auth_headers)

    assert response.status_code == 422


def test_requires_token(client):
    assert client.get("/portfolios").status_code == 401


# read

def test_list_returns_only_my_portfolios(client, auth_headers, portfolio, other_portfolio):
    response = client.get("/portfolios", headers=auth_headers)

    assert response.status_code == 200
    assert [p["id"] for p in response.json()] == [portfolio["id"]]


def test_get_one(client, auth_headers, portfolio):
    response = client.get(f"/portfolios/{portfolio['id']}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["name"] == "Main"


def test_get_unknown_is_404(client, auth_headers):
    assert client.get("/portfolios/999999", headers=auth_headers).status_code == 404


# someone else's portfolio looks the same as one that doesn't exist

@pytest.mark.parametrize("method, suffix, body", [
    ("GET", "", None),
    ("PATCH", "", {"name": "Stolen"}),
    ("POST", "/deposit", {"amount": "1.00"}),
    ("POST", "/withdraw", {"amount": "1.00"}),
    ("DELETE", "", None),
])
def test_other_users_portfolio_is_404(client, auth_headers, other_portfolio, method, suffix, body):
    response = client.request(method, f"/portfolios/{other_portfolio['id']}{suffix}",
                              json=body, headers=auth_headers)

    assert response.status_code == 404


# rename

def test_rename(client, auth_headers, portfolio):
    response = client.patch(f"/portfolios/{portfolio['id']}", json={"name": "Renamed"}, headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"


def test_rename_to_taken_name_is_409(client, auth_headers, portfolio, make_portfolio):
    make_portfolio(auth_headers, name="Second", cash="1.00")

    response = client.patch(f"/portfolios/{portfolio['id']}", json={"name": "Second"}, headers=auth_headers)

    assert response.status_code == 409


# deposit / withdraw

def test_deposit_moves_cash_to_portfolio(client, auth_headers, portfolio):
    response = client.post(f"/portfolios/{portfolio['id']}/deposit", json={"amount": "500.00"}, headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert money(body["cash_balance"]) == Decimal("1500.00")
    assert money(body["net_deposited"]) == Decimal("1500.00")
    assert user_cash(client, auth_headers) == Decimal("8500.00")


def test_deposit_more_than_user_cash_is_400(client, auth_headers, portfolio):
    response = client.post(f"/portfolios/{portfolio['id']}/deposit", json={"amount": "9000.01"}, headers=auth_headers)

    assert response.status_code == 400
    assert user_cash(client, auth_headers) == Decimal("9000.00")


def test_withdraw_moves_cash_to_user(client, auth_headers, portfolio):
    response = client.post(f"/portfolios/{portfolio['id']}/withdraw", json={"amount": "200.00"}, headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert money(body["cash_balance"]) == Decimal("800.00")
    assert money(body["net_deposited"]) == Decimal("800.00")
    assert user_cash(client, auth_headers) == Decimal("9200.00")


def test_withdraw_more_than_portfolio_cash_is_400(client, auth_headers, portfolio):
    response = client.post(f"/portfolios/{portfolio['id']}/withdraw", json={"amount": "1000.01"}, headers=auth_headers)

    assert response.status_code == 400
    assert user_cash(client, auth_headers) == Decimal("9000.00")


@pytest.mark.parametrize("action", ["deposit", "withdraw"])
@pytest.mark.parametrize("amount", ["0", "-1.00"])
def test_transfer_non_positive_is_422(client, auth_headers, portfolio, action, amount):
    response = client.post(f"/portfolios/{portfolio['id']}/{action}", json={"amount": amount}, headers=auth_headers)

    assert response.status_code == 422


# delete

def test_delete_with_cash_is_400(client, auth_headers, portfolio):
    assert client.delete(f"/portfolios/{portfolio['id']}", headers=auth_headers).status_code == 400


def test_delete_with_shares_is_400(client, auth_headers, portfolio):
    pid = portfolio["id"]
    # 6.666666 shares × $150 = $999.9999 → $1,000.00, so all cash is spent and only the holding blocks the delete
    client.post(f"/portfolios/{pid}/trades", json={"symbol": "AAPL", "type": "buy", "amount": "1000.00"},
                headers=auth_headers)
    assert money(client.get(f"/portfolios/{pid}", headers=auth_headers).json()["cash_balance"]) == 0

    assert client.delete(f"/portfolios/{pid}", headers=auth_headers).status_code == 400


def test_delete_empty_portfolio_hides_it(client, auth_headers, portfolio):
    pid = portfolio["id"]
    client.post(f"/portfolios/{pid}/withdraw", json={"amount": "1000.00"}, headers=auth_headers)

    response = client.delete(f"/portfolios/{pid}", headers=auth_headers)

    assert response.status_code == 204
    assert client.get(f"/portfolios/{pid}", headers=auth_headers).status_code == 404
    assert client.get("/portfolios", headers=auth_headers).json() == []


def test_deleted_name_can_be_reused(client, auth_headers, portfolio, make_portfolio):
    pid = portfolio["id"]
    client.post(f"/portfolios/{pid}/withdraw", json={"amount": "1000.00"}, headers=auth_headers)
    client.delete(f"/portfolios/{pid}", headers=auth_headers)

    make_portfolio(auth_headers, name="Main")
