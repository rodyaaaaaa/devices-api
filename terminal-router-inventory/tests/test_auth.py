from typing import Annotated
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import Depends
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db_session
from app.dependencies import get_google_auth_service
from app.google_oauth import GoogleOAuthProvider, OAuthIdentityError
from app.main import app
from app.models import User


def test_google_authorization_url_contains_oauth_parameters() -> None:
    provider = GoogleOAuthProvider(
        "google-client",
        "google-secret",
        "http://localhost:8000/auth/google/callback",
    )

    url = urlparse(provider.get_authorization_url("oauth-state"))
    params = parse_qs(url.query)

    assert url.netloc == "accounts.google.com"
    assert params["client_id"] == ["google-client"]
    assert params["redirect_uri"] == ["http://localhost:8000/auth/google/callback"]
    assert params["scope"] == ["openid email profile"]
    assert params["state"] == ["oauth-state"]


@pytest.mark.asyncio
async def test_google_provider_rejects_unverified_email(monkeypatch) -> None:
    provider = GoogleOAuthProvider("client", "secret", "http://localhost/callback")

    async def fake_request_json(method: str, url: str, **kwargs):
        if method == "POST":
            return {"access_token": "provider-token"}
        return {
            "sub": "google-user-id",
            "email": "user@example.com",
            "email_verified": False,
        }

    monkeypatch.setattr(provider, "_request_json", fake_request_json)

    with pytest.raises(OAuthIdentityError):
        await provider.login_profile("authorization-code")


@pytest.mark.asyncio
async def test_google_callback_issues_bearer_token_for_protected_api(
    client: AsyncClient,
) -> None:
    app.dependency_overrides.pop(get_current_user)
    assert (await client.get("/devices/")).status_code == 401

    async def override_google_auth_service(
        db: Annotated[AsyncSession, Depends(get_db_session)],
    ):
        class FakeGoogleAuthService:
            redirect_uri = "http://localhost:8000/auth/google/callback"

            def get_authorization_url(self, state: str) -> str:
                return f"https://accounts.google.com/?state={state}"

            async def login_with_code(self, code: str) -> User:
                assert code == "test-code"
                user = User(
                    google_id="google-user-id",
                    email="user@example.com",
                    name="Test User",
                )
                db.add(user)
                await db.commit()
                await db.refresh(user)
                return user

        return FakeGoogleAuthService()

    app.dependency_overrides[get_google_auth_service] = override_google_auth_service
    login = await client.get("/auth/google/login", follow_redirects=False)
    assert login.status_code == 307
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

    callback = await client.get(
        "/auth/google/callback",
        params={"code": "test-code", "state": state},
    )
    assert callback.status_code == 200
    token = callback.json()["access_token"]

    profile = await client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert profile.status_code == 200
    assert profile.json()["email"] == "user@example.com"

    devices = await client.get(
        "/devices/",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert devices.status_code == 200
