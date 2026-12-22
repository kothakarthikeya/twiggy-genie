"""Bearer-token verification for the Twiggy Genie remote MCP server."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from sqlalchemy.orm import Session

from app.models.user import User
from app.services.security import decode_access_token


class TwiggyTokenVerifier(TokenVerifier):
    """Verify HS256 JWT bearer tokens issued by POST /api/eval/token."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    async def verify_token(self, token: str) -> AccessToken | None:
        """Return an AccessToken when valid and user is active, else None (401)."""
        try:
            user_uuid, claims = decode_access_token(token)
        except ValueError:
            return None

        with self._session_factory() as db:
            user = db.get(User, user_uuid)
            if user is None or not user.is_active:
                return None

        return AccessToken(
            token=token,
            client_id=str(user_uuid),
            scopes=["twiggy:user"],
            expires_at=int(claims["exp"]) if "exp" in claims else None,
            subject=str(user_uuid),
        )


def get_authenticated_user(db: Session) -> User:
    """Resolve the current user strictly from the verified MCP bearer token.

    Never reads a user ID from tool arguments.
    """
    access_token = get_access_token()
    if access_token is None or not access_token.subject:
        raise ValueError("Authentication required: missing verified bearer token.")

    try:
        user_uuid = UUID(access_token.subject)
    except ValueError as exc:
        raise ValueError("Authentication failed: invalid token subject.") from exc

    user = db.get(User, user_uuid)
    if user is None or not user.is_active:
        raise ValueError("Authentication failed: user not found or inactive.")
    return user
