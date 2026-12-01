"""
Route tests: send real HTTP requests through the app with `client`.
Each test gets a fresh, rolled-back DB (see conftest.py).

Pattern: arrange (fixtures) -> act (one request) -> assert (status + body).
"""
from tests.conftest import PASSWORD


def test_login_returns_access_and_refresh_tokens(client, user):
    # /auth/token is an OAuth2 form, so send `data=` (form fields), not `json=`
    response = client.post("/auth/token", data={"username": user.username, "password": PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"]


def test_login_wrong_password_is_401(client, user):
    response = client.post("/auth/token", data={"username": user.username, "password": "wrong-password"})

    assert response.status_code == 401


def test_login_unknown_user_is_401(client):
    response = client.post("/auth/token", data={"username": "nobody", "password": PASSWORD})

    assert response.status_code == 401


def test_protected_route_accepts_access_token(client, auth_headers):
    response = client.get("/users/me", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["username"] == "alice"


def test_protected_route_rejects_refresh_token(client, tokens):
    headers = {"Authorization": f"Bearer {tokens['refresh_token']}"}

    response = client.get("/users/me", headers=headers)

    assert response.status_code == 401


def test_refresh_rotates_and_revokes_old_token(client, tokens):
    old = tokens["refresh_token"]

    # /auth/refresh takes the token as a bare JSON string body
    response = client.post("/auth/refresh", json=old)
    assert response.status_code == 200
    assert response.json()["refresh_token"] != old

    reused = client.post("/auth/refresh", json=old)
    assert reused.status_code == 403


def test_refresh_rejects_access_token(client, tokens):
    response = client.post("/auth/refresh", json=tokens["access_token"])

    assert response.status_code == 403


def test_logout_revokes_refresh_token(client, tokens):
    client.post("/auth/logout", json=tokens["refresh_token"])

    response = client.post("/auth/refresh", json=tokens["refresh_token"])

    assert response.status_code == 403


# A user deactivated after logging in loses access, even with tokens issued before.

def test_inactive_user_access_token_rejected(client, db, user, auth_headers):
    user.is_active = False
    db.commit()

    response = client.get("/users/me", headers=auth_headers)

    assert response.status_code == 401


def test_inactive_user_cannot_refresh(client, db, user, tokens):
    user.is_active = False
    db.commit()

    response = client.post("/auth/refresh", json=tokens["refresh_token"])

    assert response.status_code == 403
