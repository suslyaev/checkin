from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from config.views import ActionView, home
from event.models import Action, ModuleInstance

from .admin_site import site


def navigation(request):
    if not request.user.is_active or not request.user.is_staff:
        return {}
    groups = site.get_app_list(request)
    return {
        "sections": groups,
        "shortcuts": [
            m
            for g in groups
            for m in g["models"]
            if m["object_name"] in ("Contact", "ModuleInstance", "Action")
            and m.get("admin_url")
        ],
    }


@never_cache
def schedule(request):
    u = request.user
    if not u.is_authenticated:
        return home(request)
    ma = site._registry[ModuleInstance]
    managing = u.is_staff and ma.has_view_or_change_permission(request)
    if managing:
        qs = ma.get_queryset(request)
    else:
        qs = ModuleInstance.objects.filter(is_visible=True)
        if not (u.is_superuser or u.groups.filter(name="Администратор").exists()):
            qs = qs.filter(Q(managers=u) | Q(checkers=u) | Q(producers=u)).distinct()
    q = request.GET.get("q", "").strip()[:120]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(address__icontains=q))
    now = timezone.now()
    scope = request.GET.get("when", "all")
    if scope == "next":
        qs = qs.filter(Q(date_start__gte=now) | Q(date_end__gte=now))
    elif scope == "past":
        qs = qs.filter(Q(date_end__lt=now) | Q(date_end=None, date_start__lt=now))
    elif scope == "today":
        qs = qs.filter(
            date_start__date=timezone.localdate() if settings.USE_TZ else now.date()
        )
    else:
        scope = "all"
    qs = qs.order_by(
        F("date_start").asc(nulls_last=True)
        if scope in ("next", "today")
        else F("date_start").desc(nulls_last=True),
        "-pk",
    )
    page = Paginator(qs, 8).get_page(request.GET.get("page"))
    items = list(page)
    stats = {
        r["event_id"]: r
        for r in Action.objects.filter(
            event_id__in=[i.pk for i in items],
            action_type__in=["registered", "visited"],
        )
        .values("event_id")
        .annotate(
            total=Count("contact", distinct=True),
            arrived=Count("contact", filter=Q(action_type="visited"), distinct=True),
        )
    }
    allowed = set(
        ActionView()
        ._get_user_events(u)
        .filter(pk__in=[i.pk for i in items])
        .values_list("pk", flat=True)
    )
    for i in items:
        i.entry = i.pk in allowed
        data = stats.get(i.pk, {})
        i.total = data.get("total", 0)
        i.arrived = data.get("arrived", 0)
        i.percent = round(i.arrived * 100 / i.total) if i.total else 0
        i.edit = managing and ma.has_view_or_change_permission(request, i)
        i.guests = (
            i.entry
            and i.edit
            and site._registry[Action].has_view_or_change_permission(request)
        )
    return render(
        request,
        "schedule.html",
        dict(
            items=items,
            page=page,
            q=q,
            scope=scope,
            create=managing and ma.has_add_permission(request),
            tabs=[
                ("all", "Все"),
                ("today", "Сегодня"),
                ("next", "Текущие и будущие"),
                ("past", "Прошедшие"),
            ],
        ),
    )


@never_cache
@login_required
def entry(request, pk):
    event = get_object_or_404(ActionView()._get_user_events(request.user), pk=pk)
    rows = Action.objects.filter(
        event=event, action_type__in=["registered", "visited"], contact__isnull=False
    ).select_related("contact", "contact__company", "contact__category")
    q = request.GET.get("q", "").strip()[:120]
    status = request.GET.get("status", "")
    if status in ("registered", "visited"):
        rows = rows.filter(action_type=status)
    else:
        status = ""
    for part in q.split()[:6]:
        rows = rows.filter(
            Q(contact__first_name__icontains=part)
            | Q(contact__last_name__icontains=part)
            | Q(contact__nickname__icontains=part)
            | Q(contact__company__name__icontains=part)
        )
    page = Paginator(
        rows.order_by("contact__last_name", "contact__first_name", "pk"), 30
    ).get_page(request.GET.get("page"))
    return render(
        request, "entry.html", dict(event=event, page=page, status=status, q=q)
    )


@login_required
def admin_info(request):

    group = request.user.groups.first()
    role = (
        group.name if group else ("Администратор" if request.user.is_superuser else "")
    )
    return JsonResponse([{"admin": role}], safe=False)
