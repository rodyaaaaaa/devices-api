from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx


class OAuthConfigurationError(Exception):
    pass


class OAuthProviderError(Exception):
    pass


class OAuthIdentityError(Exception):
    pass


@dataclass(frozen=True)
class GoogleProfile:
    google_id: str
    email: str
    name: str | None


class GoogleOAuthProvider:
    authorization_endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
    token_endpoint = "https://oauth2.googleapis.com/token"
    userinfo_endpoint = "https://www.googleapis.com/oauth2/v2/userinfo"
    scope = "openid email profile"

    def __init__(self, client_id: str, client_secret: str, redirect_uri: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri

    def get_authorization_url(self, state: str) -> str:
        self._require_configuration()
        return f"{self.authorization_endpoint}?{urlencode({
            'client_id': self.client_id,
            'redirect_uri': self.redirect_uri,
            'response_type': 'code',
            'scope': self.scope,
            'state': state,
        })}"

    async def login_profile(self, code: str) -> GoogleProfile:
        self._require_configuration()
        token_payload = await self._request_json(
            "POST",
            self.token_endpoint,
            data={
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        access_token = token_payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise OAuthProviderError("Google did not return an access token")

        profile_payload = await self._request_json(
            "GET",
            self.userinfo_endpoint,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if (
            profile_payload.get("email_verified") is not True
            and profile_payload.get("verified_email") is not True
        ):
            raise OAuthIdentityError("Google account email is not verified")

        google_id = profile_payload.get("sub") or profile_payload.get("id")
        email = profile_payload.get("email")
        name = profile_payload.get("name")
        if not isinstance(google_id, str) or not google_id:
            raise OAuthIdentityError("Google did not return a user ID")
        if (
            not isinstance(email, str)
            or "@" not in email
            or len(email) > 320
        ):
            raise OAuthIdentityError("Google did not return a valid email address")

        return GoogleProfile(
            google_id=google_id,
            email=email.lower(),
            name=name.strip() if isinstance(name, str) and name.strip() else None,
        )

    async def _request_json(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.request(method, url, **kwargs)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as error:
            raise OAuthProviderError("Google OAuth request failed") from error
        except ValueError as error:
            raise OAuthProviderError("Google returned invalid JSON") from error

        if not isinstance(payload, dict):
            raise OAuthProviderError("Google returned an invalid response")
        return payload

    def _require_configuration(self) -> None:
        if not self.client_id or not self.client_secret or not self.redirect_uri:
            raise OAuthConfigurationError("Google OAuth is not configured")
