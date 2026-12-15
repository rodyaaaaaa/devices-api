from app.contexts.auth.domain.models import User
from app.contexts.auth.infrastructure.google_oauth import GoogleOAuthProvider
from app.contexts.auth.infrastructure.repositories import (
    GoogleUserRepository,
    OAuthAccountConflict,
)


class GoogleAuthService:
    def __init__(
        self,
        provider: GoogleOAuthProvider,
        repository: GoogleUserRepository,
    ):
        self.provider = provider
        self.repository = repository

    @property
    def redirect_uri(self) -> str:
        return self.provider.redirect_uri

    def get_authorization_url(self, state: str) -> str:
        return self.provider.get_authorization_url(state)

    async def login_with_code(self, code: str) -> User:
        profile = await self.provider.login_profile(code)
        user = await self.repository.get_by_google_id(profile.google_id)
        if user is not None:
            return user

        user = await self.repository.get_by_email(profile.email)
        if user is not None:
            raise OAuthAccountConflict

        return await self.repository.create(
            profile.google_id,
            profile.email,
            profile.name,
        )
