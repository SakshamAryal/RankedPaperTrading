from decimal import Decimal

import pytest

NEW_USER = {"username": "bob", "email": "bob@example.com", "password": "password123"}


def test_signup_returns_user_without_password(client):
    response = client.post("/users", json=NEW_USER)

    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "bob"
    assert body["email"] == "bob@example.com"
    assert Decimal(body["cash_balance"]) == Decimal("10000.00")
    assert "password" not in body
    assert "hashed_password" not in body


def test_signup_user_can_log_in(client):
    client.post("/users", json=NEW_USER)

    response = client.post("/auth/token", data={"username": "bob", "password": "password123"})

    assert response.status_code == 200


@pytest.mark.parametrize("field, value", [("username", "alice"), ("email", "alice@example.com")])
def test_signup_duplicate_is_409(client, user, field, value):
    response = client.post("/users", json={**NEW_USER, field: value})

    assert response.status_code == 409


@pytest.mark.parametrize("field, value", [
    ("password", "short"),
    ("email", "not-an-email"),
    ("username", "ab"),
])
def test_signup_invalid_body_is_422(client, field, value):
    response = client.post("/users", json={**NEW_USER, field: value})

    assert response.status_code == 422
