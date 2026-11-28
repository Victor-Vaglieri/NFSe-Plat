from tests.conftest import create_user_and_tenant, login_client


class TestCookieAuthCsrfAndRefresh:
    def test_login_sets_secure_httponly_samesite_none_cookies_and_hides_jwt_from_body(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="cookie@empresa.com",
            tenant_cnpj="11222333000181",
        )

        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "cookie@empresa.com", "password": "StrongPass123!"},
        )
        assert resp.status_code == 200
        body = resp.json()
        # Access & refresh tokens must NOT be returned in JSON body (no localStorage)
        assert "access_token" not in body
        assert "refresh_token" not in body
        assert body["expires_in"] == 15 * 60
        assert body["user"]["email"] == "cookie@empresa.com"

        set_cookies = resp.headers.get_list("set-cookie")
        access_hdr = next((h for h in set_cookies if h.startswith("access_token=")), "")
        refresh_hdr = next((h for h in set_cookies if h.startswith("refresh_token=")), "")
        csrf_hdr = next((h for h in set_cookies if h.startswith("csrf_token=")), "")

        assert access_hdr, f"Missing access_token Set-Cookie: {set_cookies}"
        assert "httponly" in access_hdr.lower()
        assert "secure" in access_hdr.lower()
        assert "samesite=none" in access_hdr.lower()
        assert "max-age=900" in access_hdr.lower()

        assert refresh_hdr, f"Missing refresh_token Set-Cookie: {set_cookies}"
        assert "httponly" in refresh_hdr.lower()
        assert "secure" in refresh_hdr.lower()
        assert "samesite=none" in refresh_hdr.lower()

        assert csrf_hdr, f"Missing csrf_token Set-Cookie: {set_cookies}"
        assert "httponly" not in csrf_hdr.lower()

    def test_authenticated_get_me_and_unauthenticated_401(self, app_context):
        client = app_context["client"]
        assert client.get("/api/v1/auth/me").status_code == 401

        create_user_and_tenant(
            app_context["SessionAuth"],
            email="me@empresa.com",
            tenant_cnpj="11222333000181",
        )
        login_client(client, "me@empresa.com")

        me_resp = client.get("/api/v1/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["user"]["email"] == "me@empresa.com"

    def test_mutating_request_requires_matching_csrf_header(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="csrf@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "csrf@empresa.com")

        payload = {"client_name": "Cliente Teste", "client_cnpj": "11444777000161", "total_value": 1000.0}

        # Missing CSRF header -> 403
        r_no_csrf = client.post("/api/v1/contracts/", json=payload)
        assert r_no_csrf.status_code == 403

        # Wrong CSRF header -> 403
        r_bad_csrf = client.post("/api/v1/contracts/", json=payload, headers={"X-CSRF-Token": "wrong-token"})
        assert r_bad_csrf.status_code == 403

        # Valid CSRF header -> 200
        r_ok = client.post("/api/v1/contracts/", json=payload, headers={"X-CSRF-Token": csrf})
        assert r_ok.status_code == 200

    def test_refresh_rotates_tokens_and_rejects_replay_and_logout_revokes_session(self, app_context):
        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="session@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "session@empresa.com")
        old_access = client.cookies.get("access_token")
        old_refresh = client.cookies.get("refresh_token")

        # Refresh rotates cookies
        ref_resp = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
        assert ref_resp.status_code == 200, ref_resp.text
        new_csrf = ref_resp.cookies.get("csrf_token") or ref_resp.json().get("csrf_token")
        new_access = client.cookies.get("access_token")
        new_refresh = client.cookies.get("refresh_token")
        assert new_refresh != old_refresh

        # Replaying rotated old refresh token returns 401
        replay_ref = client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": old_refresh, "csrf_token": new_csrf},
            headers={"X-CSRF-Token": new_csrf},
        )
        assert replay_ref.status_code == 401

        # Logout revokes current access + refresh and clears cookies
        logout_resp = client.post(
            "/api/v1/auth/logout",
            cookies={"access_token": new_access, "refresh_token": new_refresh, "csrf_token": new_csrf},
            headers={"X-CSRF-Token": new_csrf},
        )
        assert logout_resp.status_code == 200
        set_cookies = logout_resp.headers.get_list("set-cookie")
        assert any("access_token=" in h and "max-age=0" in h.lower() for h in set_cookies)

        # Replaying logged-out access token returns 401
        replay_access = client.get("/api/v1/auth/me", cookies={"access_token": new_access})
        assert replay_access.status_code == 401
        # Old access token before refresh also cannot be used if revoked or logout cleared; test fresh login+logout
        assert old_access is not None

    def test_refresh_error_responses_actually_emit_cookie_clearing_headers(self, app_context):
        from datetime import datetime, timedelta, timezone

        from app.models.auth_session import RefreshToken
        from app.models.user import User

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="clearme@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "clearme@empresa.com")

        def _assert_clears_all_auth_cookies(resp) -> None:
            set_cookies = resp.headers.get_list("set-cookie")
            for name in ("access_token", "refresh_token", "csrf_token"):
                matching = [h for h in set_cookies if h.startswith(f"{name}=")]
                assert matching, f"Expected Set-Cookie clearing {name}, got: {set_cookies}"
                assert any("max-age=0" in h.lower() for h in matching), (
                    f"Expected Max-Age=0 for {name}, got: {matching}"
                )

        # 1. Invalid / unknown refresh token -> 401 + clear cookies
        r_invalid = client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": "unknown.token.value", "csrf_token": csrf},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_invalid.status_code == 401
        _assert_clears_all_auth_cookies(r_invalid)

        # 2. Expired refresh token -> 401 + clear cookies
        _, csrf2 = login_client(client, "clearme@empresa.com")
        expired_refresh = client.cookies.get("refresh_token")
        with app_context["SessionAuth"]() as db:
            row = db.query(RefreshToken).order_by(RefreshToken.id.desc()).first()
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.commit()

        r_expired = client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": expired_refresh, "csrf_token": csrf2},
            headers={"X-CSRF-Token": csrf2},
        )
        assert r_expired.status_code == 401
        _assert_clears_all_auth_cookies(r_expired)

        # 3. Replayed / already-revoked refresh token -> 401 + clear cookies
        r_replayed = client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": expired_refresh, "csrf_token": csrf2},
            headers={"X-CSRF-Token": csrf2},
        )
        assert r_replayed.status_code == 401
        _assert_clears_all_auth_cookies(r_replayed)

        # 4. Inactive user during refresh -> 401 + clear cookies
        _, csrf3 = login_client(client, "clearme@empresa.com")
        valid_refresh = client.cookies.get("refresh_token")
        with app_context["SessionAuth"]() as db:
            user = db.query(User).filter(User.email == "clearme@empresa.com").first()
            user.is_active = False
            db.commit()

        r_inactive = client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": valid_refresh, "csrf_token": csrf3},
            headers={"X-CSRF-Token": csrf3},
        )
        assert r_inactive.status_code == 401
        _assert_clears_all_auth_cookies(r_inactive)

    def test_cross_site_csrf_bootstrap_enables_refresh_after_access_token_expiry(self, app_context):
        from datetime import timedelta

        from app.core.security import create_access_token

        client = app_context["client"]
        t_id, u_id = create_user_and_tenant(
            app_context["SessionAuth"],
            email="crosssite@empresa.com",
            tenant_cnpj="11222333000181",
        )
        login_client(client, "crosssite@empresa.com")
        valid_refresh = client.cookies.get("refresh_token")
        assert valid_refresh

        # Simulate SPA reload after 15-min access_token expiry with no in-memory CSRF token
        expired_access = create_access_token(subject=u_id, tenant_id=t_id, expires_delta=timedelta(seconds=-5))
        client.cookies.clear()
        client.cookies.set("access_token", expired_access)
        client.cookies.set("refresh_token", valid_refresh)

        # /me fails with 401 and /refresh without CSRF fails with 403
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/refresh").status_code == 403

        # Bootstrap CSRF token from allowed cross-site origin
        csrf_resp = client.get(
            "/api/v1/auth/csrf",
            headers={"Origin": "https://app.example.com"},
        )
        assert csrf_resp.status_code == 200, csrf_resp.text
        assert csrf_resp.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert csrf_resp.headers.get("access-control-allow-credentials") == "true"
        assert "no-store" in (csrf_resp.headers.get("cache-control") or "").lower()
        bootstrapped_csrf = csrf_resp.json()["csrf_token"]
        assert bootstrapped_csrf

        # Now refresh succeeds 200 and restores authenticated session
        ref_resp = client.post(
            "/api/v1/auth/refresh",
            headers={"X-CSRF-Token": bootstrapped_csrf, "Origin": "https://app.example.com"},
        )
        assert ref_resp.status_code == 200, ref_resp.text
        assert client.get("/api/v1/auth/me").status_code == 200

    def test_concurrent_refresh_rotation_is_atomic_and_revokes_replay(
        self, app_context, monkeypatch
    ):
        from datetime import datetime, timezone

        from sqlalchemy.orm import Query

        from app.models.auth_session import RefreshToken

        client = app_context["client"]
        create_user_and_tenant(
            app_context["SessionAuth"],
            email="race_refresh@empresa.com",
            tenant_cnpj="11222333000181",
        )
        _, csrf = login_client(client, "race_refresh@empresa.com")
        captured_refresh = client.cookies.get("refresh_token")

        # Simulate a concurrent worker consuming the exact same refresh token right before UPDATE
        original_update = Query.update
        injected = {"done": False}

        def race_update(self, values, *args, **kwargs):
            if not injected["done"] and "revoked_at" in values:
                injected["done"] = True
                with app_context["SessionAuth"]() as other_db:
                    other_db.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).update(
                        {"revoked_at": datetime.now(timezone.utc)}
                    )
                    other_db.commit()
            return original_update(self, values, *args, **kwargs)

        monkeypatch.setattr(Query, "update", race_update)

        resp = client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": captured_refresh, "csrf_token": csrf},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 401, f"Expected atomic race rejection 401, got {resp.status_code}: {resp.text}"
        set_cookies = resp.headers.get_list("set-cookie")
        assert any(h.startswith("refresh_token=") and "max-age=0" in h.lower() for h in set_cookies)
        with app_context["SessionAuth"]() as db:
            # Must not have minted a new unrevoked refresh token
            assert db.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count() == 0

    def test_cors_preflight_allowlist_and_credentials(self, app_context):
        client = app_context["client"]

        allowed = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
            },
        )
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert allowed.headers.get("access-control-allow-credentials") == "true"

        disallowed = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "https://evil.attacker.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert disallowed.headers.get("access-control-allow-origin") is None
