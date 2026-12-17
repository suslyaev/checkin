import base64
import hashlib
from urllib.parse import parse_qs, urlencode, urlsplit

from django.core.exceptions import PermissionDenied
from django.test import TransactionTestCase
from starlette.testclient import TestClient

from event.models import CustomUser, MCPAccess

from .access import authenticate, issue
from .http import app, issuer


class RemoteTests(TransactionTestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_superuser("+70000000000")
        self.client.force_login(self.user)

    def test_keys(self):
        path = "/studio/mcp/"
        response = self.client.post(
            path, {"action": "create", "name": "Ноутбук", "write": "1"}
        )
        self.assertEqual(response.status_code, 200)
        raw = response.context["secret"]
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotContains(self.client.get(path), raw)
        key = authenticate(raw, remote=True)
        self.assertTrue(key.write)
        other = CustomUser.objects.create_superuser("+70000000001")
        self.client.force_login(other)
        self.assertEqual(
            self.client.post(path, {"action": "rotate", "id": key.pk}).status_code, 404
        )
        self.client.force_login(self.user)
        new = self.client.post(path, {"action": "rotate", "id": key.pk}).context[
            "secret"
        ]
        with self.assertRaises(PermissionDenied):
            authenticate(raw)
        self.client.post(path, {"action": "revoke", "id": authenticate(new).pk})
        with self.assertRaises(PermissionDenied):
            authenticate(new)

    def test_chatgpt(self):
        callback = "https://chatgpt.com/connector_platform_oauth_redirect"

        def register(uri):
            return self.client.post(
                "/mcp-oauth/register",
                {"redirect_uris": [uri]},
                content_type="application/json",
            )

        self.assertEqual(register("https://example.org").status_code, 400)
        cid = register(callback).json()["client_id"]
        verifier = "a" * 64
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        common = {
            "client_id": cid,
            "redirect_uri": callback,
            "resource": issuer + "/mcp",
        }
        url = "/studio/admin/mcp-authorize/?" + urlencode(
            dict(
                **common,
                state="test",
                response_type="code",
                code_challenge_method="S256",
                code_challenge=challenge,
                scope="attendly",
            )
        )
        self.client.logout()
        self.assertTrue(
            self.client.get(url).url.startswith("/studio/admin/login/?next=")
        )
        self.client.force_login(self.user)
        consent = self.client.get(url)
        self.assertContains(consent, "Подключить ChatGPT")
        result = self.client.post(
            url, {"decision": "allow", "binding": consent.context["binding"]}
        )
        query = parse_qs(urlsplit(result.url).query)
        self.assertEqual(query["state"], ["test"])
        params = dict(
            **common,
            code=query["code"][0],
            grant_type="authorization_code",
            code_verifier=verifier,
        )
        uri = "/mcp-oauth/token"
        self.assertEqual(
            self.client.post(uri, {**params, "code_verifier": "b" * 64}).status_code,
            400,
        )
        raw = self.client.post(uri, params).json()["access_token"]
        self.assertEqual(self.client.post(uri, params).status_code, 400)
        self.assertFalse(authenticate(raw, remote=True).write)
        self.assertEqual(MCPAccess.objects.count(), 1)
        with TestClient(app, base_url=issuer) as http:
            self.assertEqual(http.post("/mcp").status_code, 401)

            def rpc(token, method, **params):
                return http.post(
                    "/mcp",
                    headers={
                        "Authorization": "Bearer " + token,
                        "Accept": "application/json, text/event-stream",
                    },
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": method,
                        "params": params,
                    },
                )

            def names(token):
                return [
                    t["name"]
                    for t in rpc(token, "tools/list").json()["result"]["tools"]
                ]

            info = rpc(
                raw,
                "initialize",
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo={"name": "test", "version": "1"},
            ).json()["result"]["serverInfo"]
            self.assertEqual(info["websiteUrl"], issuer + "/")
            self.assertEqual(
                info["icons"][0]["src"], issuer + "/static/img/attendly-192.png"
            )
            self.assertNotIn("check_in", names(raw))
            write = issue(self.user, "desk", True)
            self.assertIn("check_in", names(write))
            params = {"changes": {"name": "Remote test"}}
            self.assertTrue(
                rpc(raw, "tools/call", name="save_event", arguments=params).json()[
                    "result"
                ]["isError"]
            )
            created = rpc(
                write, "tools/call", name="save_event", arguments=params
            ).json()["result"]
            self.assertFalse(created.get("isError"), created)
            result = rpc(raw, "tools/call", name="list_events", arguments={}).json()[
                "result"
            ]
            self.assertFalse(result.get("isError"), result)
            self.client.post(
                "/studio/mcp/",
                {"action": "revoke", "id": authenticate(raw, remote=True).pk},
            )
            self.assertEqual(rpc(raw, "tools/list").status_code, 401)
