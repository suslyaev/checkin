"""ChatGPT public client only. Authorization code + S256, no shared client secret."""

import base64
import hashlib
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.admin.views.decorators import staff_member_required
from django.core import signing
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from event.models import MCPAccess

from .access import digest, issue, origin, valid_session

SALT = "attendly.chatgpt.client.v1"
CALLBACK = re.compile(
    r"https://chatgpt\.com/(?:connector_platform_oauth_redirect|connector/oauth/[A-Za-z0-9_-]{1,128})"
)


def error(code="invalid_request"):
    return JsonResponse({"error": code}, status=400)


@require_GET
def resource(request):
    return JsonResponse(
        {
            "resource": origin() + "/mcp",
            "authorization_servers": [origin()],
            "scopes_supported": ["attendly"],
            "bearer_methods_supported": ["header"],
        }
    )


@require_GET
def metadata(request):
    base = origin()
    return JsonResponse(
        {
            "issuer": base,
            "registration_endpoint": base + "/mcp-oauth/register",
            "authorization_endpoint": base + "/studio/admin/mcp-authorize/",
            "token_endpoint": base + "/mcp-oauth/token",
            "authorization_response_iss_parameter_supported": True,
            "scopes_supported": ["attendly"],
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
        }
    )


@csrf_exempt
@require_POST
def register(request):
    try:
        data = json.loads(request.body)
        urls = data["redirect_uris"]
        if (
            not isinstance(urls, list)
            or len(urls) != 1
            or not CALLBACK.fullmatch(urls[0])
        ):
            return error("invalid_redirect_uri")
    except (ValueError, TypeError, KeyError):
        return error("invalid_client_metadata")
    client = signing.dumps([origin(), urls[0], secrets.token_urlsafe(12)], salt=SALT)
    return JsonResponse(
        {
            "client_id": client,
            "redirect_uris": urls,
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": "attendly",
        },
        status=201,
    )


def valid_client(params):
    try:
        issuer, callback, _ = signing.loads(params["client_id"], salt=SALT)
        return (
            issuer == origin()
            and callback == params["redirect_uri"]
            and params.get("resource") == origin() + "/mcp"
            and CALLBACK.fullmatch(callback)
        )
    except (KeyError, ValueError, signing.BadSignature):
        return False


@never_cache
@staff_member_required(login_url="/studio/admin/login/")
@require_http_methods(["GET", "POST"])
def authorize(request):
    if not origin():
        raise Http404
    p = request.GET
    challenge = p.get("code_challenge", "")
    if (
        not valid_client(p)
        or p.get("response_type") != "code"
        or p.get("code_challenge_method") != "S256"
        or not re.fullmatch("[a-zA-Z0-9_-]{43}", challenge)
        or p.get("scope", "attendly") != "attendly"
        or not 0 < len(p.get("state", "")) <= 1024
    ):
        return error()
    binding = digest(request.get_full_path())
    if request.method == "GET":
        request.session["mcp_consent"] = binding
        return render(request, "mcp_consent.html", {"binding": binding})
    if (
        request.session.pop("mcp_consent", None) != binding
        or request.POST.get("binding") != binding
    ):
        return error()
    result = {"state": p["state"], "iss": origin()}
    if request.POST.get("decision") == "allow":
        result["code"] = issue(
            request.user,
            "ChatGPT",
            request.POST.get("write") == "1",
            challenge=challenge,
            client_hash=digest(p["client_id"]),
        )
    else:
        result["error"] = "access_denied"
    return redirect(p["redirect_uri"] + "?" + urlencode(result))


@csrf_exempt
@never_cache
@require_POST
@transaction.atomic
def token(request):
    p = request.POST
    verifier = p.get("code_verifier", "")
    if (
        p.get("grant_type") != "authorization_code"
        or not valid_client(p)
        or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
    ):
        return error("invalid_grant")
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    key = (
        MCPAccess.objects.select_for_update()
        .select_related("user")
        .filter(
            oauth=True,
            digest=digest(p.get("code", "")),
            client_hash=digest(p["client_id"]),
            audience=origin(),
            expires__gt=timezone.now(),
        )
        .first()
    )
    if (
        not key
        or not valid_session(key)
        or not constant_time_compare(key.challenge, challenge)
    ):
        return error("invalid_grant")
    raw = "atd_" + secrets.token_urlsafe(32)
    changed = MCPAccess.objects.filter(pk=key.pk, challenge=challenge).update(
        digest=digest(raw), challenge="", expires=timezone.now() + timedelta(days=30)
    )
    if not changed:
        return error("invalid_grant")
    return JsonResponse(
        {
            "access_token": raw,
            "expires_in": 2592000,
            "token_type": "Bearer",
            "scope": "attendly",
        }
    )


urlpatterns = [
    path(".well-known/oauth-protected-resource/mcp", resource),
    path(".well-known/oauth-protected-resource", resource),
    path(".well-known/oauth-authorization-server", metadata),
    path("mcp-oauth/register", register),
    path("mcp-oauth/token", token),
]
