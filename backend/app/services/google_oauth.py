import asyncio
import ssl
from dataclasses import dataclass
from urllib.parse import urlencode

import certifi
import httpx
import jwt

from app.core.config import get_settings

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]

_jwks = jwt.PyJWKClient(JWKS_URL, ssl_context=ssl.create_default_context(cafile=certifi.where()))


class GoogleAuthError(Exception):
    pass


@dataclass
class GoogleIdentity:
    sub: str
    email: str
    name: str


def redirect_uri() -> str:
    return f"{get_settings().api_url}/auth/google/callback"


def build_authorize_url(state: str) -> str:
    query = urlencode(
        {
            "client_id": get_settings().google_client_id,
            "redirect_uri": redirect_uri(),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _verify_id_token(id_token: str) -> dict[str, object]:
    key = _jwks.get_signing_key_from_jwt(id_token)
    return jwt.decode(
        id_token,
        key.key,
        algorithms=["RS256"],
        audience=get_settings().google_client_id,
        issuer=ISSUERS,
    )


async def fetch_identity(code: str) -> GoogleIdentity:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=10) as http:
        resp = await http.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": redirect_uri(),
                "grant_type": "authorization_code",
            },
        )
    if resp.status_code != 200:
        raise GoogleAuthError("Google rejected the authorization code")
    id_token = resp.json().get("id_token")
    if not id_token:
        raise GoogleAuthError("Google did not return an id_token")
    try:
        claims = await asyncio.to_thread(_verify_id_token, id_token)
    except jwt.PyJWTError as exc:
        raise GoogleAuthError("Could not verify the Google id_token") from exc
    email = claims.get("email")
    if not isinstance(email, str) or not claims.get("email_verified"):
        raise GoogleAuthError("Google account has no verified email")
    return GoogleIdentity(
        sub=str(claims["sub"]), email=email.lower(), name=str(claims.get("name") or "")
    )
