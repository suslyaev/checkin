"""Restrict shared portal handlers to the event and role of this request."""

import json

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404

from config.views import ActionView
from event.models import Action, ModuleInstance

from .admin_site import site


def check_access(request):
    match = request.resolver_match
    name = match.url_name
    user = request.user
    if not user.is_authenticated:
        return
    if name in {"event_guest_save", "event_guest_delete"}:
        # All Studio writes go through guest_edit.edit, including conflict checks.
        raise Http404
    if name in {
        "event_guests_table",
        "event_guests_data",
        "event_guest_autocomplete",
        "event_search_contacts",
    }:
        if not user.is_staff:
            raise PermissionDenied
        events = site._registry[ModuleInstance]
        event = get_object_or_404(
            events.get_queryset(request), pk=match.kwargs["event_id"]
        )
        if not events.has_view_or_change_permission(
            request, event
        ) or not site._registry[Action].has_view_or_change_permission(request):
            raise PermissionDenied
        if not ActionView()._get_user_events(user).filter(pk=event.pk).exists():
            raise PermissionDenied
    elif name in {
        "action_invited",
        "action_cancelled",
        "action_registered",
        "action_visited",
    }:
        actions = site._registry[Action]
        if not user.is_staff or not actions.has_change_permission(request):
            raise PermissionDenied
        get_object_or_404(actions.get_queryset(request), pk=match.kwargs["pk"])
    elif name in {
        "checkin_list",
        "checkin_detail",
        "confirm_checkin",
        "cancel_checkin",
    }:
        allowed = ActionView()._get_user_events(user)
        if name == "checkin_list":
            get_object_or_404(allowed, pk=match.kwargs["pk"])
        else:
            get_object_or_404(
                Action.objects.filter(event__in=allowed), pk=match.kwargs["pk"]
            )
    elif name in {"actions", "available_contacts", "contact_create"}:
        event_id = request.GET.get("event_id")
        if request.method == "POST":
            try:
                data = json.loads(request.body)
                if not isinstance(data, dict):
                    raise ValueError
                event_id = data.get("event")
                if (
                    name == "contact_create"
                    and not event_id
                    and not user.has_perm("event.add_contact")
                ):
                    raise PermissionDenied
            except ValueError:
                raise PermissionDenied
        if event_id:
            if not str(event_id).isdecimal():
                raise Http404
            get_object_or_404(ActionView()._get_user_events(user), pk=event_id)
