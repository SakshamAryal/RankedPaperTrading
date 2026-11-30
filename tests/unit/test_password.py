from tests.conftest import PASSWORD

from app.utils.password import authenticate_user


def test_authenticate_user_success(db, user):
    assert authenticate_user(user.username, PASSWORD, db) == user


def test_authenticate_user_wrong_password(db, user):
    assert authenticate_user(user.username, "wrong-password", db) is None


def test_authenticate_user_unknown_username(db, user):
    assert authenticate_user("nobody", PASSWORD, db) is None


def test_authenticate_user_inactive(db, user):
    user.is_active = False
    db.commit()

    assert authenticate_user(user.username, PASSWORD, db) is None
