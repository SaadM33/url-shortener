from app.models.user import User

URL = "https://example.com"


def test_link_lifecycle_and_stats(make_client):
    alice, visitor = make_client("alice"), make_client()

    created = alice.post("/urls", json={"url": URL, "alias": "demo"})
    assert created.status_code == 200

    redirect = visitor.get("/demo", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"].startswith(URL)

    stats = alice.get("/urls/demo/stats").json()
    assert stats["total_clicks"] == 1
    assert alice.get("/urls").json()["items"][0]["visits"] == 1


def test_only_owner_can_change_links(make_client):
    alice, bob, anon = make_client("alice"), make_client("bob"), make_client()
    alice.post("/urls", json={"url": URL, "alias": "mine"})

    assert anon.post("/urls", json={"url": URL}).status_code == 401
    assert bob.put("/urls/mine", json={"is_active": False}).status_code == 403
    assert bob.delete("/urls/mine").status_code == 403
    assert bob.get("/urls").json()["total"] == 0


def test_disable_and_click_limit(make_client):
    alice, visitor = make_client("alice"), make_client()
    alice.post("/urls", json={"url": URL, "alias": "limited", "max_visits": 1})

    assert visitor.get("/limited", follow_redirects=False).status_code == 302
    assert visitor.get("/limited", follow_redirects=False).status_code == 410

    alice.put("/urls/limited", json={"max_visits": None, "is_active": False})
    assert visitor.get("/limited", follow_redirects=False).status_code == 404


def test_admin_endpoints_need_admin_role(make_client, session_factory):
    user, admin = make_client("user1"), make_client("boss")
    assert user.get("/admin/users").status_code == 403

    with session_factory() as db:
        db.query(User).filter(User.email == "boss@example.com").update({User.role: "admin"})
        db.commit()
    assert admin.get("/admin/users").status_code == 200


def test_login_is_rate_limited(make_client):
    client = make_client()
    bad = {"email": "nobody@example.com", "password": "wrong-password"}
    codes = [client.post("/auth/login", json=bad).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


def test_password_reset_flow(make_client, monkeypatch):
    sent = []
    monkeypatch.setattr("app.api.routes.password.send_email", lambda to, subject, body: sent.append(body))

    alice = make_client("alice")  # logged in with the old password
    anon = make_client()

    # unknown emails get the same answer and no email
    assert anon.post("/auth/forgot-password", json={"email": "ghost@example.com"}).status_code == 200
    assert sent == []

    anon.post("/auth/forgot-password", json={"email": "alice@example.com"})
    token = sent[0].split("token=")[1].split()[0]

    assert anon.post("/auth/reset-password", json={"token": token, "new_password": "short"}).status_code == 422
    assert anon.post("/auth/reset-password", json={"token": token, "new_password": "brand-new-pw"}).status_code == 200

    # link is single-use, old password and old sessions are dead, new password works
    assert anon.post("/auth/reset-password", json={"token": token, "new_password": "another-pw1"}).status_code == 400
    assert alice.get("/auth/me").status_code == 401
    old = {"email": "alice@example.com", "password": "pw12345678"}
    assert anon.post("/auth/login", json=old).status_code == 401
    new = {"email": "alice@example.com", "password": "brand-new-pw"}
    assert anon.post("/auth/login", json=new).status_code == 200

    # a reset token is not usable as a login cookie
    fresh = make_client()
    fresh.cookies.set("jwt_token", token)
    assert fresh.get("/auth/me").status_code == 401


def test_profile_overview_and_account_deletion(make_client):
    alice, bob, visitor = make_client("alice"), make_client("bob"), make_client()

    assert alice.patch("/auth/me", json={"username": "bob"}).status_code == 409
    assert alice.patch("/auth/me", json={"username": "alice2"}).json()["username"] == "alice2"

    for alias in ("one", "two"):
        alice.post("/urls", json={"url": URL, "alias": alias})
    visitor.get("/one", follow_redirects=False)
    visitor.get("/one", follow_redirects=False)
    alice.put("/urls/two", json={"is_active": False})

    overview = alice.get("/auth/me/overview").json()
    assert (overview["total_links"], overview["active_links"], overview["total_clicks"]) == (2, 1, 2)
    assert overview["clicks_last_7_days"] == 2
    assert overview["top_links"][0]["short_code"] == "one"

    # changing the password keeps this session alive
    bad = {"current_password": "wrong", "new_password": "a-new-password"}
    assert alice.post("/auth/change-password", json=bad).status_code == 400
    good = {"current_password": "pw12345678", "new_password": "a-new-password"}
    assert alice.post("/auth/change-password", json=good).status_code == 200
    assert alice.get("/auth/me").status_code == 200

    # deleting needs the password, and takes the links with it
    assert alice.request("DELETE", "/auth/me", json={"password": "nope"}).status_code == 400
    assert alice.request("DELETE", "/auth/me", json={"password": "a-new-password"}).status_code == 200
    assert visitor.get("/one", follow_redirects=False).status_code == 404
    assert bob.get("/auth/me").status_code == 200


def test_cleanup_deletes_only_long_expired_links(make_client, session_factory):
    from datetime import datetime, timedelta

    from app.models.click import Click
    from app.models.url import URL as Link
    from app.services.cleanup import purge_expired_links

    alice, visitor = make_client("alice"), make_client()
    for alias in ("old", "recent", "forever"):
        alice.post("/urls", json={"url": URL, "alias": alias})
    visitor.get("/old", follow_redirects=False)

    now = datetime.utcnow()
    with session_factory() as db:
        for alias, delta in (("old", 40), ("recent", 5)):
            db.query(Link).filter(Link.short_code == alias).update({Link.expires_at: now - timedelta(days=delta)})
        db.commit()

        assert purge_expired_links(db, retention_days=30) == 1
        assert [u.short_code for u in db.query(Link).order_by(Link.short_code)] == ["forever", "recent"]
        assert db.query(Click).count() == 0  # the old link's click history went with it


def test_email_verification_gates_link_creation(make_client, monkeypatch):
    sent = []
    monkeypatch.setattr("app.api.routes.auth.send_email", lambda to, subject, body: sent.append(body))

    client = make_client()
    creds = {"email": "new@example.com", "password": "pw12345678"}
    client.post("/auth/register", json={**creds, "username": "newbie"})
    client.post("/auth/login", json=creds)
    token = sent[0].split("token=")[1].split()[0]

    assert client.get("/auth/me").json()["email_verified"] is False
    assert client.post("/urls", json={"url": URL}).status_code == 403

    assert client.post("/auth/verify-email", json={"token": "nonsense"}).status_code == 400
    assert client.post("/auth/verify-email", json={"token": token}).json()["email_verified"] is True
    assert client.post("/urls", json={"url": URL}).status_code == 200

    # once verified, asking again sends nothing
    client.post("/auth/resend-verification")
    assert len(sent) == 1


def test_demo_account_can_use_links_but_not_change_itself(make_client, session_factory):
    from app.services.demo import seed_demo

    visitor = make_client()
    assert visitor.post("/auth/demo").status_code == 404
    assert visitor.get("/auth/providers").json()["demo"] is False

    with session_factory() as db:
        seed_demo(db)
        seed_demo(db)  # running it again resets rather than duplicates

    assert visitor.get("/auth/providers").json()["demo"] is True
    assert visitor.post("/auth/demo").status_code == 200
    assert visitor.get("/auth/me").json()["is_demo"] is True
    assert visitor.get("/urls").json()["total"] == 10
    assert visitor.get("/urls/react-docs/stats").json()["total_clicks"] > 0

    assert visitor.post("/urls", json={"url": URL, "alias": "mine"}).status_code == 200
    assert visitor.delete("/urls/mine").status_code == 200

    assert visitor.patch("/auth/me", json={"username": "hacked"}).status_code == 403
    assert visitor.post("/auth/change-password", json={"current_password": "x", "new_password": "pw12345678"}).status_code == 403
    assert visitor.request("DELETE", "/auth/me", json={"password": "x"}).status_code == 403
    assert visitor.post("/auth/logout").status_code == 200


def test_cleanup_endpoint_needs_the_cron_secret(make_client, monkeypatch):
    client = make_client()
    assert client.get("/internal/cleanup", headers={"Authorization": "Bearer "}).status_code == 401  # no secret set
    monkeypatch.setattr("app.main.settings.CRON_SECRET", "s3cret")
    assert client.get("/internal/cleanup").status_code == 401
    assert client.get("/internal/cleanup", headers={"Authorization": "Bearer s3cret"}).json() == {"deleted": 0}


def test_emails_ignore_case(make_client):
    make_client("alice")
    client = make_client()
    assert client.post("/auth/login", json={"email": "ALICE@Example.com", "password": "pw12345678"}).status_code == 200


def test_daily_cleanup_resets_the_demo(make_client, session_factory, monkeypatch):
    from app.services.demo import seed_demo

    with session_factory() as db:
        seed_demo(db)
    visitor = make_client()
    visitor.post("/auth/demo")
    visitor.post("/urls", json={"url": URL, "alias": "junk"})
    visitor.delete("/urls/react-docs")
    make_client("alice").post("/urls", json={"url": URL, "alias": "react-docs"})  # takes the freed alias

    monkeypatch.setattr("app.main.settings.CRON_SECRET", "s3cret")
    assert visitor.get("/internal/cleanup", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert visitor.get("/urls").json()["total"] == 10
    assert visitor.get("/junk", follow_redirects=False).status_code == 404
