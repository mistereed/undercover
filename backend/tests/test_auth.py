import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from backend import auth
from backend.tests.sign_in import EMAILS, as_, bearer, token

DANA = EMAILS["Dana"]
ACTIONS = {
    "/api/dispatches": {"n": 3},
    "/api/evaluations": {"eval_set": "evaluation", "tiny": True, "n": 3},
    "/api/claims/CLM-1001/sign-off": None,
}
NOT_SIGNED_IN = {
    "no token": {},
    "an expired token": bearer(token(DANA, exp=1)),
    "another key's token": bearer(token(DANA, ec.generate_private_key(ec.SECP256R1()))),
    "the wrong audience": bearer(token(DANA, aud="anon")),
    "not a token": bearer("nonsense"),
}


@pytest.mark.parametrize("path", ACTIONS)
@pytest.mark.parametrize("sign_in", NOT_SIGNED_IN)
def test_a_handlers_action_needs_a_valid_sign_in(client, path, sign_in):
    response = client.post(path, json=ACTIONS[path], headers=NOT_SIGNED_IN[sign_in])
    assert response.status_code == 401
    assert "ign in" in response.json()["detail"]


@pytest.mark.parametrize("path", ACTIONS)
def test_an_email_that_isnt_a_handlers_is_refused(client, path):
    stranger = bearer(token("someone@example.com"))
    response = client.post(path, json=ACTIONS[path], headers=stranger)
    assert response.status_code == 403
    assert response.json()["detail"] == (
        "someone@example.com isn't one of our claims handlers."
    )


def test_the_signed_in_handler(client):
    assert client.get("/api/me", headers=as_("Dana")).json() == {
        "handler_id": "HND-01",
        "name": "Dana Whitfield",
        "role": "Senior Claims Handler",
        "can_approve_over_limit": True,
    }
    marcus = client.get("/api/me", headers=as_("Marcus")).json()
    assert marcus["can_approve_over_limit"] is False
    assert client.get("/api/me").status_code == 401


def test_it_says_when_supabase_cant_be_reached(client, monkeypatch):
    class Unreachable:
        def get_signing_key_from_jwt(self, _token):
            raise jwt.PyJWKClientConnectionError("no route")

    monkeypatch.setattr(auth, "public_keys", Unreachable)
    response = client.get("/api/me", headers=as_("Dana"))
    assert response.status_code == 503
    assert "Supabase can't be reached" in response.json()["detail"]


def test_signing_off_takes_no_handler_id(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "requestBody" not in paths["/api/claims/{claim_id}/sign-off"]["post"]
