"""Who is signed in: the check on every action a handler takes.

The dashboard signs a handler in with Supabase Auth and sends the access token with
each action. Supabase signs it with a private key it keeps, so we check it with the
project's public keys and need no secret, then find the handler by the token's email.
"""

import os
from collections.abc import Callable
from functools import cache
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select

from backend import db

PUBLIC_KEYS = "/auth/v1/.well-known/jwks.json"
AUDIENCE = "authenticated"
ALGORITHMS = ["ES256", "RS256"]

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


class Handler(BaseModel):
    handler_id: str
    name: str
    role: str
    can_approve_over_limit: bool


@cache
def public_keys() -> jwt.PyJWKClient:
    """The project's public keys, with Supabase's address read once."""
    return jwt.PyJWKClient(os.environ["VITE_SUPABASE_URL"] + PUBLIC_KEYS)


def email_in(token: str) -> str:
    """Check a token's signature, expiry and audience, and return its email."""
    try:
        key = public_keys().get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            options={"require": ["exp", "email"]},
        )
    except jwt.PyJWKClientConnectionError as error:
        raise HTTPException(
            503, "Supabase can't be reached to check who is signed in. Try again."
        ) from error
    except jwt.PyJWTError as error:
        raise HTTPException(
            401, "Your sign-in isn't valid or has expired. Sign in again."
        ) from error
    return claims["email"]


def signed_in(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Handler:
    """Return the signed-in handler, or refuse. It gives its connection back before
    the operation takes one, as the backend has only four."""
    if credentials is None:
        raise HTTPException(401, "Sign in first.")
    email = email_in(credentials.credentials)
    with db.engine().connect() as conn:
        row = (
            conn.execute(select(db.handlers).where(db.handlers.c.email == email))
            .mappings()
            .first()
        )
    if row is None:
        raise HTTPException(403, f"{email} isn't one of our claims handlers.")
    return Handler(**row)


SignedIn = Annotated[Handler, Depends(signed_in)]


def senior_to(action: str) -> Callable[[Handler], Handler]:
    """Make the check for an action that only a handler who can sign off payouts over
    the limit may take, which says what the others can't do."""

    def senior(handler: SignedIn) -> Handler:
        if not handler.can_approve_over_limit:
            raise HTTPException(403, f"{handler.name} can't {action}")
        return handler

    return senior


@router.get("/api/me", operation_id="get_signed_in_handler")
def get_signed_in_handler(handler: SignedIn) -> Handler:
    """Get the signed-in handler, and whether they can sign off over the limit."""
    return handler
