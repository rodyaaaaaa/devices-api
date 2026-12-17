import asyncio
import hashlib
import hmac
import logging
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.modules.auth.models import EmailOtp, User
from app.modules.auth.views import (
    AuthTokenResponse,
    AuthUserRead,
    EmailOtpRequest,
    EmailOtpVerify,
)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)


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


def send_email(email: str, code: str) -> None:
    if not settings.smtp_host or not settings.smtp_from:
        return
    message = EmailMessage()
    message["Subject"] = "Your login code"
    message["From"] = settings.smtp_from
    message["To"] = email
    message.set_content(f"Your login code is {code}. It expires in 10 minutes.")

    if settings.smtp_use_ssl:
        with smtplib.SMTP_SSL(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=ssl.create_default_context(),
        ) as smtp:
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
        return

    with smtplib.SMTP(
        settings.smtp_host,
        settings.smtp_port,
        timeout=settings.smtp_timeout_seconds,
    ) as smtp:
        smtp.ehlo()
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


@auth_router.post("/request")
async def request_email_otp(
    payload: EmailOtpRequest,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    email = payload.email.strip().lower()
    now = datetime.now(timezone.utc)
    latest = await db.scalar(
        select(EmailOtp)
        .where(EmailOtp.email == email)
        .order_by(EmailOtp.created_at.desc())
        .limit(1)
    )
    if (
        latest is None
        or latest.created_at.replace(tzinfo=timezone.utc)
        <= now - timedelta(minutes=1)
    ):
        code = str(secrets.randbelow(900000) + 100000)
        otp = EmailOtp(
            email=email,
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=now + timedelta(minutes=10),
            attempts=0,
        )
        db.add(otp)
        await db.commit()
        try:
            await asyncio.to_thread(send_email, email, code)
        except (smtplib.SMTPException, OSError, ssl.SSLError):
            logger.exception("Email OTP delivery failed")
        else:
            logger.info("Email OTP delivered")
    return {"message": "If an account exists for this email, a verification code has been sent"}


@auth_router.post("/verify", response_model=AuthTokenResponse)
async def verify_email_otp(
    payload: EmailOtpVerify,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthTokenResponse:
    email = payload.email.strip().lower()
    now = datetime.now(timezone.utc)
    otp = await db.scalar(
        select(EmailOtp)
        .where(EmailOtp.email == email, EmailOtp.expires_at > now)
        .order_by(EmailOtp.created_at.desc())
        .limit(1)
    )
    if otp is None or otp.attempts >= 5:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid code")

    supplied_hash = hashlib.sha256(payload.code.encode()).digest()
    stored_hash = bytes.fromhex(otp.code_hash)
    if not hmac.compare_digest(supplied_hash, stored_hash):
        otp.attempts += 1
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid code")

    await db.delete(otp)
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, name=None)
        db.add(user)
    await db.commit()
    await db.refresh(user)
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
