from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from attendly_mcp.access import issue, origin


@never_cache
@require_http_methods(["GET", "POST"])
def keys(request):
    u = request.user
    if not (u.is_active and u.is_staff):
        raise PermissionDenied
    rows = u.mcp_access.filter(challenge="")
    raw = None
    if request.method == "POST":
        action = request.POST.get("action")
        with transaction.atomic():
            if action == "create":
                name = request.POST.get("name", "").strip()
                if not 1 <= len(name) <= 80:
                    return HttpResponseBadRequest("Укажите название до 80 символов.")
                raw = issue(u, name, request.POST.get("write") == "1")
            elif (
                action in ("rotate", "revoke")
                and request.POST.get("id", "").isdecimal()
            ):
                key = get_object_or_404(rows.select_for_update(), pk=request.POST["id"])
                if action == "rotate":
                    if key.oauth:
                        raise PermissionDenied
                    raw = issue(u, key.name, key.write)
                key.delete()
                if action == "revoke":
                    messages.success(request, "Доступ отозван.")
                    return redirect("/studio/mcp/")
            else:
                return HttpResponseBadRequest()
    return render(
        request,
        "mcp_keys.html",
        {
            "keys": rows.order_by("-created"),
            "secret": raw,
            "endpoint": origin() + "/mcp" if origin() else "",
            "now": timezone.now(),
            "session_hash": u.get_session_auth_hash(),
        },
    )
