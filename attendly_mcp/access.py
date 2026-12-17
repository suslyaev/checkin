"""Shared credentials for Studio, stdio and Streamable HTTP. No SDK dependency."""

import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from event.models import MCPAccess


def origin():
    url = settings.MCP_PUBLIC_ORIGIN
    parsed = urlsplit(url)
    if url and (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise ImproperlyConfigured("MCP_PUBLIC_ORIGIN must be an HTTPS origin")
    return url


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def issue(user, name, write, *, challenge="", client_hash=""):
    raw = ("code_" if challenge else "atd_") + secrets.token_urlsafe(32)
    MCPAccess.objects.create(
        user=user,
        name=name,
        write=write,
        digest=digest(raw),
        session_hash=user.get_session_auth_hash(),
        oauth=bool(challenge),
        challenge=challenge,
        client_hash=client_hash,
        audience=origin(),
        expires=timezone.now()
        + (timedelta(minutes=3) if challenge else timedelta(days=30)),
    )
    return raw


def valid_session(key):
    return (
        key.user.is_staff
        and key.user.is_active
        and constant_time_compare(key.session_hash, key.user.get_session_auth_hash())
    )


def authenticate(raw, remote=False):
    key = (
        MCPAccess.objects.select_related("user")
        .filter(digest=digest(raw), expires__gt=timezone.now(), challenge="")
        .first()
    )
    if (
        not key
        or not valid_session(key)
        or (remote and (not origin() or key.audience != origin()))
        or (key.oauth and not remote)
    ):
        raise PermissionDenied
    return key
