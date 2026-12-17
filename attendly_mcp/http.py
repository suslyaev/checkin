"""Run behind an HTTPS reverse proxy, bound only to loopback."""

import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import close_old_connections
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from .access import authenticate, origin
from .server import make_server, remote_token

issuer = origin()
if not issuer or not settings.STUDIO_ENABLED or settings.DEBUG:
    raise RuntimeError(
        "Remote MCP requires MCP_PUBLIC_ORIGIN, STUDIO_ENABLED=True and DEBUG=False"
    )

security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=[urlsplit(issuer).netloc],
    allowed_origins=[issuer],
)
apps = {
    write: make_server(write, security).streamable_http_app() for write in (False, True)
}


@asynccontextmanager
async def lifespan(app):
    async with (
        apps[False].router.lifespan_context(apps[False]),
        apps[True].router.lifespan_context(apps[True]),
    ):
        yield


@sync_to_async
def can_write(raw):
    close_old_connections()
    try:
        return authenticate(raw, remote=True).write
    finally:
        close_old_connections()


class Endpoint:
    async def __call__(self, scope, receive, send):
        request = Request(scope)
        headers = request.headers
        if (
            headers.get("host") != urlsplit(issuer).netloc
            or headers.get("origin", issuer) != issuer
        ):
            return await Response(status_code=403)(scope, receive, send)
        scheme, _, raw = headers.get("authorization", "").partition(" ")
        try:
            if scheme.lower() != "bearer" or not raw or len(raw) > 128:
                raise PermissionDenied
            write = await can_write(raw)
        except PermissionDenied:
            return await Response(
                status_code=401,
                headers={
                    "WWW-Authenticate": f'Bearer resource_metadata="{issuer}/.well-known/oauth-protected-resource/mcp", scope="attendly"',
                    "Cache-Control": "no-store",
                },
            )(scope, receive, send)
        token = remote_token.set(raw)
        try:
            await apps[write](scope, receive, send)
        finally:
            remote_token.reset(token)


app = Starlette(routes=[Route("/mcp", Endpoint())], lifespan=lifespan)
