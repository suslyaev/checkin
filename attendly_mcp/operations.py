import json
from datetime import datetime
from typing import Annotated, Literal

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.forms.models import model_to_dict
from django.test import RequestFactory
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from config.views import ActionView
from event.models import STATUS_MODEL, Action, ActionLog, Contact, ModuleInstance
from studio import guest_edit
from studio.admin_site import site

Status = Literal["announced", "invited", "registered", "visited", "cancelled"]
Limit = Annotated[int, Field(ge=1, le=100)]
Offset = Annotated[int, Field(ge=0)]
events_admin = site._registry[ModuleInstance]
actions_admin = site._registry[Action]
contacts_admin = site._registry[Contact]
event_fields = ("name", "address", "date_start", "date_end", "is_visible")


def require(ok):
    if not ok:
        raise PermissionDenied


def events(r):
    require(events_admin.has_view_or_change_permission(r))
    allowed = ActionView()._get_user_events(r.user)
    return ModuleInstance.objects.filter(
        pk__in=allowed, id__in=events_admin.get_queryset(r).values("pk")
    )


def actions(r, event_id):
    event = events(r).get(pk=event_id)
    require(events_admin.has_view_or_change_permission(r, event))
    require(actions_admin.has_view_or_change_permission(r))
    return actions_admin.get_queryset(r).filter(event=event)


def page(qs, offset, limit, serialize):
    rows = list(qs[offset : offset + limit + 1])
    return {
        "items": [serialize(x) for x in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


def event_row(obj):
    return {"id": obj.pk, **model_to_dict(obj, fields=event_fields)}


def list_events(r, search: str = "", offset: Offset = 0, limit: Limit = 30):
    """Доступные мероприятия по названию или адресу, включая скрытые."""
    qs = events(r)
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(address__icontains=search))
    return page(qs.order_by("-date_start", "-pk"), offset, limit, event_row)


def event_stats(r, event_id: PositiveInt):
    """Карточка мероприятия и текущие количества по статусам, включая чекины."""
    qs = actions(r, event_id)
    counts = dict.fromkeys(dict(STATUS_MODEL), 0)
    counts.update(
        dict(qs.order_by().values_list("action_type").annotate(n=Count("pk")))
    )
    return {
        "event": event_row(events(r).get(pk=event_id)),
        "total": sum(counts.values()),
        "statuses": counts,
    }


def search_people(qs, search, prefix=""):
    for word in search.split():
        condition = Q()
        for name in guest_edit.names:
            condition |= Q(**{prefix + name + "__icontains": word})
        qs = qs.filter(condition)
    return qs


def search_contacts(r, search: str, offset: Offset = 0, limit: Limit = 30):
    """Поиск по ФИО или никнейму в общей базе контактов для добавления гостя."""
    require(contacts_admin.has_view_or_change_permission(r))
    qs = search_people(contacts_admin.get_queryset(r), search)
    return page(
        qs.order_by("pk"),
        offset,
        limit,
        lambda c: {"contact_id": c.pk, **model_to_dict(c, fields=guest_edit.names)},
    )


def guest_row(a):
    result = {"id": a.pk, "contact_id": a.contact_id, "updated": a.update_date}
    result.update({k: guest_edit.read(a.contact, a, k) for k in guest_edit.fields})
    return result


def list_guests(
    r,
    event_id: PositiveInt,
    search: str = "",
    status: Status | None = None,
    guest_id: PositiveInt | None = None,
    offset: Offset = 0,
    limit: Limit = 30,
):
    """Гости мероприятия. Для списка чекинов укажите visited. id строки — guest_id."""
    qs = actions(r, event_id).filter(contact__isnull=False)
    if guest_id:
        qs = qs.filter(pk=guest_id)
    if status:
        qs = qs.filter(action_type=status)
    qs = search_people(qs, search, "contact__").select_related(
        "contact__company",
        "contact__type_guest",
        "contact__category",
        "contact__producer",
    )
    return page(qs.order_by("pk"), offset, limit, guest_row)


def history(
    r,
    event_id: PositiveInt,
    guest_id: PositiveInt | None = None,
    offset: Offset = 0,
    limit: Limit = 30,
):
    """Журнал переходов статусов мероприятия или гостя, от новых к старым."""
    require(r.user.has_perm("event.view_actionlog"))
    qs = actions(r, event_id)
    if guest_id:
        qs = qs.filter(pk=guest_id)
    logs = ActionLog.objects.filter(action__in=qs).order_by("-pk")
    return page(
        logs.values(
            "action_id", "old_status", "new_status", "create_date", "create_user_id"
        ),
        offset,
        limit,
        dict,
    )


def transition(r, event_id, guest_id, target, expected=None, door=False):
    a = actions(r, event_id).select_for_update().get(pk=guest_id, contact__isnull=False)
    require(
        actions_admin.has_change_permission(r, a)
        or (door and a.event.checkers.filter(pk=r.user.pk).exists())
    )
    old = a.action_type
    if old != target:
        if expected and old != expected:
            raise ValueError(f"Текущий статус {old}. Обновите список.")
        if door and old == "cancelled":
            raise ValueError("Сначала восстановите участие.")
        a.action_type = target
        a.update_user = r.user
        a.save()
    return {
        "event_id": event_id,
        "guest_id": guest_id,
        "previous": old,
        "status": target,
        "changed": old != target,
    }


def check_in(r, event_id: PositiveInt, guest_id: PositiveInt):
    """Отметить посещение. Повторный чекин не меняет данные."""
    return transition(r, event_id, guest_id, "visited", door=True)


def undo_check_in(r, event_id: PositiveInt, guest_id: PositiveInt):
    """Снять чекин, вернуть visited в registered. Участие сохраняется."""
    return transition(r, event_id, guest_id, "registered", "visited", door=True)


def set_status(
    r,
    event_id: PositiveInt,
    guest_ids: Annotated[list[PositiveInt], Field(min_length=1, max_length=100)],
    expected: Status,
    status: Status,
):
    """Сменить статус одного или нескольких гостей атомарно. cancelled отменяет участие."""
    return {
        "results": [
            transition(r, event_id, pk, status, expected)
            for pk in sorted(set(guest_ids))
        ]
    }


class GuestPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    last_name: str | None = None
    first_name: str | None = None
    middle_name: str | None = None
    nickname: str | None = None
    company: str | None = None
    category: str | None = None
    type_guest: str | None = None
    producer: str | None = None
    comment: str | None = None
    action_type: Status | None = None


def studio_edit(r, event_id, **payload):
    # Call Studio's existing validated, conflict-aware write handler without HTTP.
    request = RequestFactory().post("/", data=payload, content_type="application/json")
    request.user = r.user
    response = guest_edit.edit(request, event_id)
    data = json.loads(response.content)
    if response.status_code != 200:
        raise ValueError(data["error"])
    return data


def add_guest(
    r,
    event_id: PositiveInt,
    changes: GuestPatch,
    contact_id: PositiveInt | None = None,
    new_person: bool = False,
):
    """Добавить контакт по ID или создать по имени и фамилии. new_person разрешает тёзку."""
    actions(r, event_id)
    patch = changes.model_dump(exclude_none=True)
    if patch.get("action_type", "announced") != "announced":
        require(actions_admin.has_change_permission(r))
    return studio_edit(
        r, event_id, contact_id=contact_id, changes=patch, new_person=new_person
    )


def edit_guest(
    r,
    event_id: PositiveInt,
    guest_id: PositiveInt,
    contact_id: PositiveInt,
    before: GuestPatch,
    changes: GuestPatch,
):
    """Передайте прежние и новые значения изменяемых полей. Данные контакта общие для всех событий."""
    actions(r, event_id).get(pk=guest_id)
    patch = changes.model_dump(exclude_none=True)
    if not patch:
        raise ValueError("Нет изменений.")
    return studio_edit(
        r,
        event_id,
        id=guest_id,
        contact_id=contact_id,
        before=before.model_dump(exclude_none=True),
        changes=patch,
    )


def remove_guest(
    r,
    event_id: PositiveInt,
    guest_id: PositiveInt,
    contact_id: PositiveInt,
    confirm: Literal[True],
):
    """После подтверждения удалить запись и её журнал без удаления контакта. Для отказа используйте cancelled."""
    actions(r, event_id).get(pk=guest_id)
    return studio_edit(r, event_id, id=guest_id, contact_id=contact_id, remove=confirm)


def copy_guests(r, source_event_id: PositiveInt, target_event_id: PositiveInt):
    """Скопировать всех отсутствующих гостей с комментариями как announced, как в админке."""
    require(actions_admin.has_add_permission(r))
    source = events(r).get(pk=source_event_id)
    target = events(r).select_for_update().get(pk=target_event_id)
    for event in (source, target):
        require(events_admin.has_change_permission(r, event))
        require(
            actions(r, event.pk).count() == Action.objects.filter(event=event).count()
        )
    count = events_admin._copy_invitations_from_event(r.user, source, [target])[target]
    return {"added": count}


class EventPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    address: str | None = None
    is_visible: bool | None = None
    date_start: datetime | None = None
    date_end: datetime | None = None


def save_event(r, changes: EventPatch, event_id: PositiveInt | None = None):
    """Создать мероприятие с name или обновить указанные поля по event_id. Даты ISO 8601 с часовым поясом."""
    if event_id:
        obj = events(r).select_for_update().get(pk=event_id)
        require(events_admin.has_change_permission(r, obj))
    else:
        require(events_admin.has_add_permission(r))
        obj = ModuleInstance()
    for field, value in changes.model_dump(exclude_unset=True).items():
        if isinstance(value, datetime) and timezone.is_naive(value):
            raise ValueError("Укажите часовой пояс.")
        setattr(obj, field, value)
    obj.full_clean()
    if obj.date_start and obj.date_end and obj.date_end < obj.date_start:
        raise ValueError("Окончание раньше начала.")
    obj.save()
    if not event_id and r.user.groups.filter(name="Менеджер").exists():
        obj.managers.add(r.user)
    require(events(r).filter(pk=obj.pk).exists())
    return event_row(obj)


Role = Literal["managers", "producers", "checkers"]


def event_team(
    r,
    event_id: PositiveInt,
    role: Role,
    candidates: bool = False,
    offset: Offset = 0,
    limit: Limit = 30,
):
    """Сотрудники мероприятия по роли. candidates=true показывает допустимые назначения."""
    event = events(r).get(pk=event_id)
    require(events_admin.has_view_or_change_permission(r, event))
    if candidates:
        require(events_admin.has_change_permission(r, event))
        qs = events_admin.formfield_for_manytomany(
            ModuleInstance._meta.get_field(role), r
        ).queryset
    else:
        qs = getattr(event, role).all()
    return page(
        qs.order_by("pk").values("id", "first_name", "last_name"), offset, limit, dict
    )


def assign_staff(
    r,
    event_id: PositiveInt,
    role: Role,
    user_id: PositiveInt,
    operation: Literal["add", "remove"],
):
    """Назначить или снять менеджера, продюсера или модератора. Меняет доступ к мероприятию."""
    event = events(r).select_for_update().get(pk=event_id)
    require(events_admin.has_change_permission(r, event))
    team = getattr(event, role)
    if operation == "add":
        candidates = events_admin.formfield_for_manytomany(
            ModuleInstance._meta.get_field(role), r
        )
        team.add(candidates.queryset.get(pk=user_id, is_active=True))
    else:
        team.remove(team.get(pk=user_id))
    return {
        "event_id": event_id,
        "role": role,
        "user_id": user_id,
        "operation": operation,
    }


def delete_event(r, event_id: PositiveInt, confirm_name: str, expected_guests: Offset):
    """Необратимо удалить мероприятие, записи гостей и историю. Подтвердите точное название и число записей."""
    event = events(r).select_for_update().get(pk=event_id)
    require(events_admin.has_delete_permission(r, event))
    _, _, missing, protected = events_admin.get_deleted_objects([event], r)
    require(not missing and not protected)
    if event.name != confirm_name or event.action_set.count() != expected_guests:
        raise ValueError("Проверьте название и число гостей.")
    events_admin.log_deletion(r, event, str(event))
    events_admin.delete_model(r, event)
    return {"deleted_event_id": event_id}


class ImportGuest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_id: PositiveInt | None = None
    changes: GuestPatch


def import_guests(
    r,
    event_id: PositiveInt,
    rows: Annotated[list[ImportGuest], Field(min_length=1, max_length=100)],
    preview: bool = True,
):
    """Загрузить строки гостей одной транзакцией. По умолчанию пробный прогон без сохранения."""
    from django.db import transaction

    added = []
    with transaction.atomic():
        for i, row in enumerate(rows, 1):
            try:
                result = add_guest(r, event_id, row.changes, row.contact_id)
            except ValueError as exc:
                raise ValueError(f"Строка {i}. {exc}") from None
            added.append(result["row"]["id"])
        if preview:
            transaction.set_rollback(True)
    return {
        "preview": preview,
        "count": len(added),
        "guest_ids": [] if preview else added,
    }


def attendance_breakdown(
    r,
    event_id: PositiveInt,
    group_by: Literal["company", "category", "type_guest", "producer"],
    offset: Offset = 0,
    limit: Limit = 30,
):
    """Число гостей и чекинов по компаниям, категориям, типам гостей или продюсерам."""
    prefix = "contact__" + group_by
    labels = ["first_name", "last_name"] if group_by == "producer" else ["name"]
    rows = (
        actions(r, event_id)
        .values(prefix + "_id", *[prefix + "__" + key for key in labels])
        .annotate(
            total=Count("pk"), visited=Count("pk", filter=Q(action_type="visited"))
        )
        .order_by("-total", prefix + "_id")
    )
    return page(rows, offset, limit, dict)


READ = [
    list_events,
    event_stats,
    list_guests,
    history,
    search_contacts,
    event_team,
    attendance_breakdown,
]
WRITE = [
    check_in,
    undo_check_in,
    set_status,
    add_guest,
    edit_guest,
    remove_guest,
    copy_guests,
    save_event,
    assign_staff,
    delete_event,
    import_guests,
]
