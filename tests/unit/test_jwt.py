import time
from datetime import timedelta

import pytest
from jose import ExpiredSignatureError, JWTError

from app.config import settings
from app.models.refresh_token import RefreshToken
from app.utils.jwt import create_access_token, create_refresh_token, decode_token, revoke_refresh_token


def get_stored_token(token: str, db) -> RefreshToken | None:
    return db.query(RefreshToken).filter(RefreshToken.token == token).first()


def test_access_token_round_trip():
    payload = decode_token(create_access_token({"sub": "1"}))

    assert payload["sub"] == "1"
    assert payload["token_type"] == "access"


def test_access_token_expired():
    token = create_access_token({"sub": "1"}, expires_in=timedelta(seconds=-1))

    with pytest.raises(ExpiredSignatureError):
        decode_token(token)


def test_access_token_tampered():
    header, payload, signature = create_access_token({"sub": "1"}).split(".")
    # Flip a character in the middle of the signature. (The last character can
    # carry only padding bits, so changing it doesn't always change the signature.)
    middle = len(signature) // 2
    flipped = "A" if signature[middle] != "A" else "B"
    tampered = f"{header}.{payload}.{signature[:middle]}{flipped}{signature[middle + 1:]}"

    with pytest.raises(JWTError):
        decode_token(tampered)


def test_refresh_token_is_stored(db, user):
    token = create_refresh_token(user.id, db)

    payload = decode_token(token)
    assert payload["sub"] == str(user.id)
    assert payload["token_type"] == "refresh"

    stored = get_stored_token(token, db)
    assert stored.user_id == user.id
    assert stored.is_revoked is False


def test_refresh_token_expires_in_configured_days(db, user):
    expected = time.time() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS).total_seconds()

    payload = decode_token(create_refresh_token(user.id, db))

    assert expected - 5 <= payload["exp"] <= expected + 5


def test_refresh_tokens_are_unique(db, user):
    assert create_refresh_token(user.id, db) != create_refresh_token(user.id, db)


def test_revoke_refresh_token(db, user):
    token = create_refresh_token(user.id, db)

    revoke_refresh_token(token, db)

    assert get_stored_token(token, db).is_revoked is True


def test_revoke_unknown_token_does_nothing(db):
    revoke_refresh_token("not-a-token", db)
