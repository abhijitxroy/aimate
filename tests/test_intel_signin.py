import base64
import hashlib
import json
import tempfile
import time
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.access import change_role, issue
from app.intel_signin import CALLBACK, IntelSignIn, normalize_identifier
from test_app import Store, create_app


class IntelSignInTests(unittest.TestCase):
    issuer = "https://identity.example"
    origin = "http://127.0.0.1:8765"
    client_id = "aimate-test"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(directory.name)
        self.addCleanup(self.store.db.close)
        self.grant = issue(self.store, {"name": "Intel test user", "role": "viewer"})["id"]
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claim_overrides = {}
        self.provider_overrides = {}
        self.exchanges = 0
        signin = IntelSignIn(self.issuer, self.client_id, "", self.origin,
                           {"approved-subject": (self.grant, {"sample.id", "00123456"})},
                           transport=httpx.MockTransport(self.provider))
        with patch.object(IntelSignIn, "from_environment", return_value=signin):
            self.app = create_app(self.store, demo=False)
        self.client = self.enterContext(TestClient(self.app, base_url=self.origin))

    def provider(self, request):
        path = request.url.path
        if path in self.provider_overrides:
            return httpx.Response(200, json=self.provider_overrides[path])
        if path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={
                "issuer": self.issuer, "authorization_endpoint": self.issuer + "/authorize",
                "token_endpoint": self.issuer + "/token", "jwks_uri": self.issuer + "/keys",
            })
        if path == "/keys":
            key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
            return httpx.Response(200, json={"keys": [{**key, "kid": "test-key", "use": "sig"}]})
        self.assertEqual(path, "/token")
        self.exchanges += 1
        fields = parse_qs(request.content.decode())
        verifier = fields["code_verifier"][0]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(challenge, self.authorization["code_challenge"][0])
        self.assertEqual(fields["redirect_uri"], [self.origin + CALLBACK])
        claims = {"iss": self.issuer, "sub": "approved-subject", "aud": self.client_id,
                  "nonce": self.authorization["nonce"][0], "iat": int(time.time()),
                  "exp": int(time.time()) + 60, **self.claim_overrides}
        return httpx.Response(200, json={"id_token": jwt.encode(claims, self.key, algorithm="RS256",
                                                               headers={"kid": "test-key"})})

    def start(self, identifier):
        response = self.client.post("/api/auth/intel/start", json={"identifier": identifier})
        self.assertEqual(response.status_code, 200)
        self.authorization = parse_qs(urlsplit(response.json()["authorization_url"]).query)
        self.assertEqual(self.authorization["code_challenge_method"], ["S256"])
        return self.authorization["state"][0]

    def finish(self, state, client=None):
        return (client or self.client).get(
            CALLBACK, params={"state": state, "code": "synthetic-code"},
            headers={"sec-fetch-site": "cross-site"}, follow_redirects=False)

    def test_email_user_id_and_wwid_use_one_grant_and_revocation(self):
        self.assertTrue(self.client.get("/api/mode").json()["intel_signin"])
        for identifier, hint in [(" Sample.ID@INTEL.com ", "sample.id@intel.com"),
                                 ("sample.id", "sample.id@intel.com"), ("00123456", "00123456")]:
            state = self.start(identifier)
            self.assertEqual(self.authorization["login_hint"], [hint])
            self.assertEqual(self.finish(state).headers["location"], "/")
            session = self.client.get("/api/state").json()
            self.assertEqual(session["access"]["role"], "viewer")
            self.assertTrue(session["workspace"]["personal"])
        self.store.execute("UPDATE access_grants SET revoked=1 WHERE id=?", (self.grant,))
        self.assertEqual(self.client.get("/api/state").status_code, 401)
        self.assertEqual(self.finish(self.start("sample.id")).headers["location"], "/?intel_signin=failed")

    def test_callback_checks_browser_nonce_subject_audience_and_alias(self):
        state = self.start("sample.id")
        with TestClient(self.app, base_url=self.origin, follow_redirects=False) as other:
            self.assertEqual(self.finish(state, other).headers["location"], "/?intel_signin=failed")
        self.assertEqual(self.exchanges, 0)
        self.claim_overrides = {"nonce": "wrong"}
        self.assertEqual(self.finish(state).headers["location"], "/?intel_signin=failed")
        self.assertEqual(self.finish(state).headers["location"], "/?intel_signin=failed")
        self.assertEqual(self.exchanges, 1)
        for overrides, identifier in [({"sub": "unassigned"}, "sample.id"),
                                      ({"aud": "another-client"}, "sample.id"),
                                      ({}, "wrong-identifier")]:
            self.claim_overrides = overrides
            self.assertEqual(self.finish(self.start(identifier)).headers["location"], "/?intel_signin=failed")
        self.assertEqual(self.client.get("/api/state").status_code, 401)

    def test_signin_uses_current_grant_and_keeps_owner_boundaries(self):
        owner_chat = self.store.new_conversation("Owner-only fixture")
        state = self.start("sample.id")
        change_role(self.store, self.grant, "developer")
        self.assertEqual(self.finish(state).headers["location"], "/")
        session = self.client.get("/api/state").json()
        self.assertEqual(session["access"]["role"], "developer")
        self.assertTrue(session["workspace"]["personal"])
        self.assertEqual(self.client.get("/api/audit").status_code, 200)
        for path in ("/api/access/grants", "/api/vault/status"):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.get(f"/api/conversations/{owner_chat}").status_code, 400)

        change_role(self.store, self.grant, "reviewer")
        self.assertEqual(self.client.get("/api/state").json()["access"]["role"], "reviewer")
        self.assertEqual(self.client.get("/api/audit").status_code, 403)
        denial = self.client.post("/api/actions/example/confirm",
                                  headers={"X-CSRF-Token": session["csrf"]})
        self.assertEqual(denial.status_code, 403)
        self.assertIn("changes are disabled", denial.json()["detail"])

    def test_disabled_keeps_existing_sign_in_and_rejects_other_domains(self):
        with self.assertRaises(ValueError):
            normalize_identifier("sample.id@example.com")
        with patch.dict("os.environ", {"AIMATE_INTEL_SIGNIN": "0"}):
            with TestClient(create_app(self.store, demo=False), base_url=self.origin) as local:
                self.assertNotIn("intel_signin", local.get("/api/mode").json())
                self.assertEqual(local.post("/api/auth/intel/start", json={"identifier": "sample.id"}).status_code, 404)
                self.assertEqual(local.post("/api/login", json={"password": self.store.password}).status_code, 200)

    def test_identity_link_never_opens_owner_role(self):
        self.assertEqual(self.finish(self.start("sample.id")).headers["location"], "/")
        self.store.execute("UPDATE access_grants SET role='admin' WHERE id=?", (self.grant,))
        self.assertEqual(self.client.get("/api/state").status_code, 401)
        self.assertEqual(self.finish(self.start("sample.id")).headers["location"], "/?intel_signin=failed")

    def test_malformed_provider_documents_fail_without_creating_a_session(self):
        self.provider_overrides = {"/.well-known/openid-configuration": {
            "issuer": self.issuer, "authorization_endpoint": {"url": "https://identity.example"}}}
        start = self.client.post("/api/auth/intel/start", json={"identifier": "sample.id"})
        self.assertEqual(start.status_code, 502)
        for path, payload in [("/keys", {"keys": [None]}), ("/token", {"id_token": ["invalid"]})]:
            with self.subTest(path=path):
                self.provider_overrides = {path: payload}
                state = self.start("sample.id")
                for _ in range(2):
                    self.assertEqual(self.finish(state).headers["location"], "/?intel_signin=failed")
                self.assertEqual(self.client.get("/api/state").status_code, 401)
