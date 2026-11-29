# Copyright 2025-2026 sec.hn.cn (X.U zx) <xuzhongxin@sec.hn.cn>
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Verify that a static client can use Flask sessions without a Jinja page."""

from types import SimpleNamespace

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from modules import access
from modules.core.web_security import install_security
from modules.user_management.routes import auth_routes


def test_cookie_login_csrf_and_logout_without_loading_legacy_html(monkeypatch):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="fixture-key", TESTING=True)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1)
    install_security(app)
    app.register_blueprint(auth_routes.auth_bp)

    viewer = {"id": 22, "username": "viewer", "nickname": None, "email": None}
    principal = SimpleNamespace(
        id=22, username="viewer", roles=("viewer",), is_anonymous=False, is_admin=False
    )
    monkeypatch.setattr(access, "get_principal", lambda user_id: principal if user_id == 22 else None)
    monkeypatch.setattr(auth_routes.auth_service, "login", lambda *_: {"user": viewer})
    monkeypatch.setattr(auth_routes.user_service, "get_user", lambda _: viewer)
    monkeypatch.setattr(auth_routes.perm_service, "get_user_visible_menus", lambda _: [])

    origin = "https://dbcheck.test"
    upstream = "http://dbcheck.test"
    client = app.test_client()
    assert client.get("/api/um/auth/status", base_url=upstream).status_code == 401

    def login(browser_origin):
        return client.post(
            "/api/um/auth/login",
            base_url=upstream,
            headers={"Origin": browser_origin, "X-Forwarded-Proto": "https"},
            json={"username": "viewer", "password": "fixture"},
        )

    assert login("https://another.test").status_code == 403
    assert login(origin).status_code == 200

    status = client.get("/api/um/auth/status", base_url=upstream)
    assert "no-store" in status.headers["Cache-Control"]
    token = status.get_json()["data"]["csrf_token"]
    assert len(token) == 64
    assert client.post("/api/um/auth/logout", base_url=upstream).status_code == 403
    assert client.post(
        "/api/um/auth/logout", base_url=upstream, headers={"X-CSRF-Token": token}
    ).status_code == 200
    assert client.get("/api/um/auth/status", base_url=upstream).status_code == 401
