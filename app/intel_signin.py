"""Optional Intel OpenID Connect sign-in for explicitly assigned AiMate access."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import ssl
import time
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.access import ROLES

CALLBACK = "/auth/intel/callback"
COOKIE = "aimate_intel_signin"
LIFETIME = 300
DELEGATED_ROLES = ROLES - {"admin"}


def normalize_identifier(value):
    if not isinstance(value, str) or len(value) > 254:
        raise ValueError("Enter your Intel user ID, WWID or Intel email.")
    identifier = value.strip().lower().removesuffix("@intel.com")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", identifier):
        raise ValueError("Enter your Intel user ID, WWID or Intel email.")
    return identifier


def https_url(value):
    if not isinstance(value, str):
        raise ValueError("Intel SSO requires HTTPS provider URLs.")
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("Intel SSO requires HTTPS provider URLs.")
    return value


class IntelSignIn:
    @classmethod
    def from_environment(cls, public_url):
        if os.environ.get("AIMATE_INTEL_SIGNIN") != "1":
            return None
        issuer = https_url(os.environ.get("AIMATE_INTEL_OIDC_ISSUER", "").strip())
        client_id = os.environ.get("AIMATE_INTEL_OIDC_CLIENT_ID", "").strip()
        client_secret = os.environ.get("AIMATE_INTEL_OIDC_CLIENT_SECRET", "")
        origin = os.environ.get("AIMATE_INTEL_SIGNIN_ORIGIN", public_url).strip().rstrip("/")
        loopback = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost)(?::[0-9]+)?", origin)
        if not client_id or (origin != public_url if public_url else not loopback):
            raise ValueError("Intel SSO needs its client ID and the AiMate origin registered with its provider.")
        try:
            rows = json.loads(os.environ.get("AIMATE_INTEL_SIGNIN_BINDINGS", "[]"))
            if not isinstance(rows, list) or not rows:
                raise ValueError
            bindings = {}
            grants = set()
            assigned_identifiers = set()
            for row in rows:
                subject, grant = row["subject"], row["grant"]
                aliases = row["identifiers"]
                if (not isinstance(subject, str) or not subject or subject in bindings
                        or not isinstance(grant, str) or not grant or grant in grants
                        or not isinstance(aliases, list) or not aliases):
                    raise ValueError
                identifiers = frozenset(normalize_identifier(alias) for alias in aliases)
                if identifiers & assigned_identifiers:
                    raise ValueError
                bindings[subject] = (grant, identifiers)
                assigned_identifiers.update(identifiers)
                grants.add(grant)
        except (KeyError, TypeError, ValueError):
            raise ValueError("Intel SSO needs valid subject, grant and identifier bindings.") from None
        return cls(issuer, client_id, client_secret, origin, bindings)

    def __init__(self, issuer, client_id, client_secret, origin, bindings, transport=None):
        self.issuer = issuer
        self.client_id = client_id
        self.client_secret = client_secret
        self.origin = origin
        self.bindings = bindings
        self.transport = transport
        self.pending = {}
        self.secure = origin.startswith("https://")

    def client(self):
        return httpx.AsyncClient(timeout=12, verify=ssl.create_default_context(), transport=self.transport)

    async def metadata(self, client):
        response = await client.get(self.issuer.rstrip("/") + "/.well-known/openid-configuration")
        response.raise_for_status()
        metadata = response.json()
        if metadata["issuer"] != self.issuer:
            raise ValueError("Unexpected Intel SSO issuer.")
        for field in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            https_url(metadata[field])
        return metadata

    async def subject(self, client, metadata, token, nonce):
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise ValueError("Unsupported Intel SSO signing key.")
        response = await client.get(metadata["jwks_uri"])
        response.raise_for_status()
        jwks = response.json()["keys"]
        if not isinstance(jwks, list) or any(not isinstance(key, dict) for key in jwks):
            raise ValueError("Invalid Intel SSO key set.")
        keys = [key for key in jwks if key.get("kid") == header["kid"]
                and key.get("use", "sig") == "sig" and key.get("kty") == "RSA"]
        if len(keys) != 1:
            raise ValueError("Intel SSO signing key was not found.")
        claims = jwt.decode(token, jwt.PyJWK.from_dict(keys[0], algorithm="RS256").key,
                            algorithms=["RS256"], issuer=self.issuer, audience=self.client_id,
                            options={"require": ["iss", "sub", "aud", "exp", "iat", "nonce"]},
                            leeway=30)
        if (claims["nonce"] != nonce or
                (isinstance(claims["aud"], list) and len(claims["aud"]) > 1 and claims.get("azp") != self.client_id)
                or claims.get("azp", self.client_id) != self.client_id):
            raise ValueError("Intel SSO token did not match this sign-in.")
        return claims["sub"]

    def register(self, app, owner_store, issue_session, limit_login):
        @app.post("/api/auth/intel/start")
        async def start(request: Request):
            if not self.secure and f"http://{request.headers.get('host')}" != self.origin:
                raise HTTPException(400, "Open AiMate at its registered Intel sign-in address.")
            limit_login("intel:" + (request.client.host if request.client else "local"))
            body = await request.json()
            identifier = normalize_identifier(body.get("identifier") if isinstance(body, dict) else None)
            try:
                async with self.client() as client:
                    metadata = await self.metadata(client)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                raise HTTPException(502, "Intel sign-in is unavailable. Try again later.") from None
            now = time.monotonic()
            self.pending = {state: transaction for state, transaction in self.pending.items()
                            if transaction[0] > now}
            if len(self.pending) >= 256:
                raise HTTPException(429, "Too many Intel sign-ins are in progress. Try again shortly.")
            state, nonce, verifier, browser = (secrets.token_urlsafe(32) for _ in range(4))
            self.pending[state] = (now + LIFETIME, browser, nonce, verifier, identifier, metadata)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            params = {"response_type": "code", "client_id": self.client_id, "scope": "openid",
                      "redirect_uri": self.origin + CALLBACK, "state": state, "nonce": nonce,
                      "code_challenge": challenge, "code_challenge_method": "S256",
                      "login_hint": identifier if identifier.isdigit() else identifier + "@intel.com"}
            response = JSONResponse({"authorization_url": metadata["authorization_endpoint"] + "?" + urlencode(params)})
            response.set_cookie(COOKIE, browser, max_age=LIFETIME, secure=self.secure, httponly=True,
                                samesite="lax", path=CALLBACK)
            return response

        @app.get(CALLBACK)
        async def callback(request: Request):
            failed = RedirectResponse("/?intel_signin=failed", status_code=303)
            state = request.query_params.get("state", "")
            transaction = self.pending.get(state)
            if not transaction or not hmac.compare_digest(
                    request.cookies.get(COOKIE, "").encode(), transaction[1].encode()):
                return failed
            self.pending.pop(state)
            failed.delete_cookie(COOKIE, path=CALLBACK, secure=self.secure, httponly=True, samesite="lax")
            expires, _, nonce, verifier, identifier, metadata = transaction
            code = request.query_params.get("code")
            if not code or expires <= time.monotonic():
                return failed
            payload = {"grant_type": "authorization_code", "client_id": self.client_id,
                       "code": code, "redirect_uri": self.origin + CALLBACK, "code_verifier": verifier}
            if self.client_secret:
                payload["client_secret"] = self.client_secret
            try:
                async with self.client() as client:
                    token = await client.post(metadata["token_endpoint"], data=payload)
                    token.raise_for_status()
                    id_token = token.json()["id_token"]
                    if not isinstance(id_token, str):
                        raise ValueError("Invalid Intel SSO ID token.")
                    subject = await self.subject(client, metadata, id_token, nonce)
                grant_id, identifiers = self.bindings[subject]
            except (httpx.HTTPError, jwt.PyJWTError, KeyError, TypeError, ValueError):
                return failed
            if identifier not in identifiers:
                return failed
            rows = owner_store.rows("SELECT id,role,revoked,expires FROM access_grants WHERE id=?", (grant_id,))
            if (not rows or rows[0]["revoked"] or rows[0]["expires"] <= time.time()
                    or rows[0]["role"] not in DELEGATED_ROLES):
                return failed
            response = RedirectResponse("/", status_code=303)
            response.delete_cookie(COOKIE, path=CALLBACK, secure=self.secure, httponly=True, samesite="lax")
            issue_session(response, rows[0]["role"], rows[0]["id"], sso_subject=subject, sso_issuer=self.issuer)
            return response
