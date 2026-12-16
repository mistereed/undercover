"""Sign-ins for the tests: tokens signed with a key of our own, in place of Supabase's,
and the public key to check them with."""

import time
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

KEY = ec.generate_private_key(ec.SECP256R1())
EMAILS = {
    "Dana": "dana.whitfield@undercover.example",
    "Marcus": "marcus.oyelaran@undercover.example",
    "Priya": "priya.raman@undercover.example",
}


class PublicKeys:
    """Stands in for PyJWKClient."""

    def get_signing_key_from_jwt(self, _token):
        return SimpleNamespace(key=KEY.public_key())


def token(email, key=KEY, **claims):
    payload = {
        "email": email,
        "aud": "authenticated",
        "exp": int(time.time()) + 3600,
        **claims,
    }
    return jwt.encode(payload, key, algorithm="ES256")


def bearer(a_token):
    return {"Authorization": f"Bearer {a_token}"}


def as_(name):
    """The headers of a request by Dana, Marcus or Priya."""
    return bearer(token(EMAILS[name]))
