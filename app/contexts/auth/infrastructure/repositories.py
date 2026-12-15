from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.contexts.auth.domain.models import User


class OAuthAccountConflict(Exception):
    pass


class GoogleUserRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.db.get(User, user_id)

    async def get_by_google_id(self, google_id: str) -> User | None:
        return await self.db.scalar(select(User).where(User.google_id == google_id))

    async def get_by_email(self, email: str) -> User | None:
        return await self.db.scalar(select(User).where(User.email == email))

    async def create(self, google_id: str, email: str, name: str | None) -> User:
        user = User(google_id=google_id, email=email, name=name)
        self.db.add(user)
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            existing_user = await self.get_by_google_id(google_id)
            if existing_user is not None and existing_user.email == email:
                return existing_user
            raise OAuthAccountConflict from error
        await self.db.refresh(user)
        return user
