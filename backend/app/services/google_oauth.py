"""Continue with Google, for patients (product review 2.5).

OpenID Connect authorization-code flow. The browser goes to Google with a random
`state` and `nonce`; Google sends it back with a one-time code; this server swaps the
code for an ID token directly with Google, authenticated by the client secret.

The ID token's signature is not checked against Google's keys, and that is the
standard's own allowance: a token received straight from the token endpoint over TLS,
in answer to a request carrying our client secret, may be trusted on the strength of
that TLS connection (OpenID Connect Core 1.0, section 3.1.3.7, item 6). Everything
else is checked: issuer, audience, expiry, nonce, and that Google has verified the
email address.

Off until GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are both set; the button stays
hidden and the endpoints answer 404 until then.
"""

import time
from urllib.parse import urlencode

import httpx
import jwt

from app.config import get_settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - a URL, not a secret
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
CALLBACK_PATH = "/api/auth/patient/google/callback"


class GoogleError(Exception):
    """Google sign-in could not be completed. The message is for the logs, not the user."""


def enabled() -> bool:
    s = get_settings()
    return bool(s.google_client_id.strip() and s.google_client_secret.strip())


def redirect_uri() -> str:
    """Where Google sends the browser back. Must match the OAuth client's setting exactly."""
    s = get_settings()
    if s.google_redirect_uri.strip():
        return s.google_redirect_uri.strip()
    return s.public_origin + CALLBACK_PATH


def authorize_url(state: str, nonce: str) -> str:
    s = get_settings()
    return (
        AUTH_URL
        + "?"
        + urlencode(
            {
                "client_id": s.google_client_id.strip(),
                "redirect_uri": redirect_uri(),
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "nonce": nonce,
                "prompt": "select_account",
            }
        )
    )


async def _post_token(form: dict) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(TOKEN_URL, data=form)
    if r.status_code != 200:
        raise GoogleError(f"token endpoint answered {r.status_code}")
    return r.json()


async def exchange(code: str, *, nonce: str) -> dict:
    """Swap the one-time code for the person's verified identity: {email, name, sub}."""
    if not code:
        raise GoogleError("no code")
    s = get_settings()
    data = await _post_token(
        {
            "code": code,
            "client_id": s.google_client_id.strip(),
            "client_secret": s.google_client_secret.strip(),
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
        }
    )
    token = data.get("id_token")
    if not token:
        raise GoogleError("no id_token")
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError as e:
        raise GoogleError(f"unreadable id_token: {e}") from e
    aud = claims.get("aud")
    if claims.get("iss") not in ISSUERS:
        raise GoogleError("wrong issuer")
    if s.google_client_id.strip() not in (aud if isinstance(aud, list) else [aud]):
        raise GoogleError("wrong audience")
    if not isinstance(claims.get("exp"), int | float) or claims["exp"] < time.time():
        raise GoogleError("expired")
    if claims.get("nonce") != nonce:
        raise GoogleError("nonce mismatch")
    email = (claims.get("email") or "").strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise GoogleError("email not verified by Google")
    return {"email": email, "name": (claims.get("name") or "").strip(), "sub": str(claims.get("sub") or "")}
