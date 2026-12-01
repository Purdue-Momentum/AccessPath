import pytest
from django.core.cache import cache

from apps.accounts.models import User

URL = "/api/v1/auth/signup"
GOOD = "a-strong-pass-4821"


@pytest.fixture(autouse=True)
def clear_throttle():
    # The signup throttle counts requests in the cache.
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
def test_signup_creates_account_and_logs_in(api):
    res = api.post(URL, {"email": "New.TA@Purdue.edu", "password": GOOD, "name": "New TA"})

    assert res.status_code == 201
    assert res.json()["email"] == "new.ta@purdue.edu"
    assert res.json()["purdue_verified"] is False
    user = User.objects.get(email="new.ta@purdue.edu")
    assert user.check_password(GOOD)
    assert user.name == "New TA"
    # The session is live: /me answers as the new user.
    assert api.get("/api/v1/auth/me").json()["email"] == "new.ta@purdue.edu"


@pytest.mark.django_db
def test_signup_then_login_works(api):
    api.post(URL, {"email": "ta@purdue.edu", "password": GOOD})
    api.post("/api/v1/auth/logout")
    assert api.post("/api/v1/auth/login", {"email": "ta@purdue.edu", "password": GOOD}).status_code == 200


@pytest.mark.django_db
def test_signup_duplicate_email_any_case_is_400(api, make_user):
    make_user("ta@purdue.edu")
    res = api.post(URL, {"email": "TA@purdue.edu", "password": GOOD})
    assert res.status_code == 400
    assert "email" in res.json()


@pytest.mark.django_db
@pytest.mark.parametrize("password", ["12345678", "short", "ta@purdue.edu"])
def test_signup_rejects_weak_passwords(api, password):
    res = api.post(URL, {"email": "ta@purdue.edu", "password": password})
    assert res.status_code == 400
    assert "password" in res.json()
    assert not User.objects.filter(email="ta@purdue.edu").exists()


@pytest.mark.django_db
@pytest.mark.parametrize("body", [{}, {"email": "not-an-email", "password": GOOD}, {"email": "a@b.edu"}])
def test_signup_requires_valid_email_and_password(api, body):
    assert api.post(URL, body).status_code == 400


@pytest.mark.django_db
def test_signup_is_rate_limited_per_ip(api):
    # Default rate is 10/hour; bad requests still count, so nothing gets created.
    statuses = [api.post(URL, {"email": f"x{i}@purdue.edu", "password": "123"}).status_code for i in range(11)]
    assert statuses[:10] == [400] * 10
    assert statuses[10] == 429
