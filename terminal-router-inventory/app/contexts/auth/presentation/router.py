import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any
from urllib.parse import urlparse

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.contexts.auth.application.services import GoogleAuthService
from app.contexts.auth.domain.models import User
from app.contexts.auth.domain.schemas import AuthTokenResponse, AuthUserRead
from app.contexts.auth.infrastructure.google_oauth import (
    OAuthConfigurationError,
    OAuthIdentityError,
    OAuthProviderError,
)
from app.contexts.auth.infrastructure.repositories import OAuthAccountConflict
from app.contexts.shared.application.dependencies import get_google_auth_service
from app.contexts.shared.infrastructure.config import settings
from app.contexts.shared.infrastructure.database import get_db_session

auth_router = APIRouter(prefix="/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


def create_access_token(user_id: int) -> str:
    payload: dict[str, Any] = {
        "user_id": user_id,
        "exp": datetime.now(timezone.utc)
        + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    if credentials is None:
        raise _unauthorized()

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.secret_key,
            algorithms=["HS256"],
        )
    except jwt.PyJWTError:
        raise _unauthorized() from None

    user_id = payload.get("user_id")
    if type(user_id) is not int:
        raise _unauthorized()

    user = await db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


@auth_router.get("/google/login")
def google_login(
    request: Request,
    oauth_service: Annotated[GoogleAuthService, Depends(get_google_auth_service)],
) -> RedirectResponse:
    request_host = request.url.hostname
    callback_host = urlparse(oauth_service.redirect_uri).hostname
    local_hosts = {"localhost", "127.0.0.1"}
    if (
        request_host in local_hosts
        and callback_host in local_hosts
        and request_host != callback_host
    ):
        netloc = callback_host
        if request.url.port is not None:
            netloc = f"{netloc}:{request.url.port}"
        return RedirectResponse(str(request.url.replace(netloc=netloc)))

    state = secrets.token_urlsafe(32)
    try:
        authorization_url = oauth_service.get_authorization_url(state)
    except OAuthConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    response = RedirectResponse(authorization_url)
    response.set_cookie(
        "google_oauth_state",
        state,
        max_age=600,
        path="/auth/google/callback",
        secure=oauth_service.redirect_uri.startswith("https://"),
        httponly=True,
        samesite="lax",
    )
    return response


@auth_router.get("/google/callback", response_model=AuthTokenResponse)
async def google_callback(
    response: Response,
    oauth_service: Annotated[GoogleAuthService, Depends(get_google_auth_service)],
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
    state_cookie: Annotated[
        str | None,
        Cookie(alias="google_oauth_state"),
    ] = None,
) -> AuthTokenResponse:
    cookie_path = "/auth/google/callback"
    if (
        error
        or not state
        or not state_cookie
        or not hmac.compare_digest(state, state_cookie)
    ):
        response.delete_cookie("google_oauth_state", path=cookie_path)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth state",
        )
    response.delete_cookie("google_oauth_state", path=cookie_path)
    if not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAuth authorization code is missing",
        )

    try:
        user = await oauth_service.login_with_code(code)
    except OAuthConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OAuthIdentityError:
        raise HTTPException(
            status_code=401,
            detail="Google did not return a verified email identity",
        ) from None
    except OAuthProviderError as error:
        raise HTTPException(
            status_code=502,
            detail="Google OAuth request failed",
        ) from error
    except OAuthAccountConflict:
        raise HTTPException(
            status_code=409,
            detail="Google account is already linked to another user",
        ) from None

    return AuthTokenResponse(
        user_id=user.id,
        email=user.email,
        name=user.name,
        access_token=create_access_token(user.id),
    )


@auth_router.get("/me", response_model=AuthUserRead)
async def current_user(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    return user
