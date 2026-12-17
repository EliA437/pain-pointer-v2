import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services import google_oauth


@pytest.fixture
def signing_key(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        google_oauth._jwks,
        "get_signing_key_from_jwt",
        lambda _token: SimpleNamespace(key=private_key.public_key()),
    )
    return private_key


def make_token(key, **overrides):
    claims = {
        "iss": "https://accounts.google.com",
        "aud": "test-client-id",
        "sub": "g-1",
        "email": "a@example.com",
        "email_verified": True,
        "exp": int(time.time()) + 300,
        **overrides,
    }
    return jwt.encode(claims, key, algorithm="RS256")


def test_accepts_valid_google_token(signing_key):
    claims = google_oauth._verify_id_token(make_token(signing_key))
    assert claims["sub"] == "g-1"


@pytest.mark.parametrize(
    "overrides",
    [{"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": int(time.time()) - 10}],
)
def test_rejects_bad_tokens(signing_key, overrides):
    with pytest.raises(jwt.PyJWTError):
        google_oauth._verify_id_token(make_token(signing_key, **overrides))


def test_rejects_token_signed_by_another_key(signing_key):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(jwt.PyJWTError):
        google_oauth._verify_id_token(make_token(other))


def test_real_google_keys_are_fetchable():
    # Guards against the RS256 'cryptography' dependency going missing.
    assert google_oauth._jwks.get_signing_keys()
