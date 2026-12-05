from tests.conftest import signup


def test_signup_returns_token_and_user(client):
    res = client.post(
        "/auth/signup", json={"email": "a@example.com", "password": "supersecret"}
    )
    assert res.status_code == 201
    body = res.json()
    assert body["access_token"]
    assert body["user"]["email"] == "a@example.com"


def test_signup_rejects_duplicate_email(client):
    signup(client, "a@example.com")
    res = client.post(
        "/auth/signup", json={"email": "a@example.com", "password": "supersecret"}
    )
    assert res.status_code == 409


def test_signup_rejects_short_password(client):
    res = client.post("/auth/signup", json={"email": "a@example.com", "password": "short"})
    assert res.status_code == 422


def test_login_with_right_and_wrong_password(client):
    signup(client, "a@example.com", "supersecret")
    ok = client.post("/auth/login", json={"email": "a@example.com", "password": "supersecret"})
    assert ok.status_code == 200
    bad = client.post("/auth/login", json={"email": "a@example.com", "password": "wrongpass"})
    assert bad.status_code == 401


def test_me_needs_a_valid_token(client, auth):
    assert client.get("/auth/me", headers=auth).json()["email"] == "abeddy@example.com"
    assert client.get("/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert client.get("/auth/me").status_code in (401, 403)


def test_login_is_rate_limited(client):
    signup(client, "a@example.com", "supersecret")
    for _ in range(10):
        client.post("/auth/login", json={"email": "a@example.com", "password": "wrongpass"})
    res = client.post("/auth/login", json={"email": "a@example.com", "password": "supersecret"})
    assert res.status_code == 429
    assert res.json()["error"] == "rate_limited"
    assert "Retry-After" in res.headers


def test_rate_limit_cannot_be_dodged_with_a_fake_forwarded_for(client):
    """A client may set its own X-Forwarded-For; the proxy appends the real IP."""
    signup(client, "a@example.com", "supersecret")
    for i in range(10):
        client.post(
            "/auth/login",
            json={"email": "a@example.com", "password": "wrongpass"},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"},
        )
    res = client.post(
        "/auth/login",
        json={"email": "a@example.com", "password": "supersecret"},
        headers={"X-Forwarded-For": "10.9.9.9, 203.0.113.7"},
    )
    assert res.status_code == 429


def test_different_real_ips_have_separate_limits(client):
    signup(client, "a@example.com", "supersecret")
    for _ in range(10):
        client.post(
            "/auth/login",
            json={"email": "a@example.com", "password": "wrongpass"},
            headers={"X-Forwarded-For": "203.0.113.7"},
        )
    res = client.post(
        "/auth/login",
        json={"email": "a@example.com", "password": "supersecret"},
        headers={"X-Forwarded-For": "198.51.100.1"},
    )
    assert res.status_code == 200
