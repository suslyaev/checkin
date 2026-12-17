"""Global contacts and staff. Access here is broader than an event guest list."""

from typing import Literal

from django.contrib.auth.models import Group
from pydantic import BaseModel, ConfigDict, PositiveInt

from event.contact_merge import merge_contacts
from event.models import (
    Contact,
    ContactDuplicateConflict,
    CustomUser,
)
from studio.admin_site import site

from .operations import Limit, Offset, contacts_admin, page, require

conflicts = site._registry[ContactDuplicateConflict]
staff = site._registry[CustomUser]
Decision = Literal["unprocessed", "duplicate", "not_duplicate"]


class ContactPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: str | None = None
    last_name: str | None = None
    middle_name: str | None = None
    nickname: str | None = None
    comment: str | None = None
    category_id: PositiveInt | None = None
    company_id: PositiveInt | None = None
    type_guest_id: PositiveInt | None = None
    producer_id: PositiveInt | None = None


def contact_details(r, contact_id: PositiveInt):
    """Общая карточка контакта. Комментарий здесь относится к человеку, а не к мероприятию."""
    obj = contacts_admin.get_queryset(r).get(pk=contact_id)
    require(contacts_admin.has_view_or_change_permission(r, obj))
    return {
        "contact_id": obj.pk,
        **{k: getattr(obj, k) for k in ContactPatch.model_fields},
    }


def save_contact(r, changes: ContactPatch, contact_id: PositiveInt | None = None):
    """Создать или обновить общую карточку. Справочники задаются идентификаторами."""
    if contact_id:
        obj = contacts_admin.get_queryset(r).select_for_update().get(pk=contact_id)
        require(contacts_admin.has_change_permission(r, obj))
    else:
        require(contacts_admin.has_add_permission(r))
        obj = Contact()
    patch = changes.model_dump(exclude_unset=True)
    if not patch:
        raise ValueError("Нет изменений.")
    if changes.producer_id:
        require(
            CustomUser.objects.filter(
                pk=changes.producer_id, groups__name="Продюсер", is_superuser=False
            ).exists()
        )
    for key, value in patch.items():
        setattr(obj, key, value)
    obj.full_clean(exclude=["photo"])
    if not contact_id or patch.keys() & {"first_name", "last_name", "middle_name"}:
        same = Contact.objects.filter(
            last_name__iexact=obj.last_name, first_name__iexact=obj.first_name
        )
        if obj.middle_name:
            same = same.filter(middle_name__iexact=obj.middle_name)
        if same.exclude(pk=obj.pk).exists():
            raise ValueError("Возможный дубль. Проверьте контакты.")
    if contact_id:
        Contact.objects.filter(pk=contact_id).update(**patch)
    else:
        obj.save()
    return {"contact_id": obj.pk}


def duplicate_pairs(
    r, status: Decision = "unprocessed", offset: Offset = 0, limit: Limit = 30
):
    """Возможные дубли контактов и причины совпадений."""
    require(
        conflicts.has_view_or_change_permission(r)
        and contacts_admin.has_view_or_change_permission(r)
    )
    qs = conflicts.get_queryset(r).filter(status=status).order_by("pk")
    return page(
        qs.values("id", "contact_a_id", "contact_b_id", "match_reason", "status"),
        offset,
        limit,
        dict,
    )


def review_duplicate(r, pair_id: PositiveInt, status: Decision):
    """Отметить результат проверки пары без объединения контактов."""
    pair = conflicts.get_queryset(r).select_for_update().get(pk=pair_id)
    require(conflicts.has_change_permission(r, pair))
    pair.status = status
    pair.save()
    return {"pair_id": pair_id, "status": status}


def merge_pair(
    r, pair_id: PositiveInt, keep_id: PositiveInt, confirm_delete_id: PositiveInt
):
    """Объединить подтверждённый дубль. Сохраняет поля основной карточки, переносит связи, удаляет вторую."""
    require(r.user.is_superuser)
    pair = (
        conflicts.get_queryset(r)
        .select_for_update()
        .get(pk=pair_id, status="duplicate")
    )
    if {keep_id, confirm_delete_id} != {pair.contact_a_id, pair.contact_b_id}:
        raise ValueError("Проверьте идентификаторы пары.")
    primary = pair.contact_a if pair.contact_a_id == keep_id else pair.contact_b
    duplicate = pair.contact_b if pair.contact_a_id == keep_id else pair.contact_a
    merge_contacts(
        primary,
        [duplicate],
        {k: getattr(primary, k) for k in ContactPatch.model_fields},
    )
    return {"contact_id": keep_id, "removed": confirm_delete_id}


def list_staff(r, offset: Offset = 0, limit: Limit = 30):
    """Сотрудники и их роли без паролей и ключей."""
    require(staff.has_view_or_change_permission(r))
    rows = staff.get_queryset(r).prefetch_related("groups").order_by("pk")
    return page(
        rows,
        offset,
        limit,
        lambda u: {
            "id": u.pk,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "active": u.is_active,
            "roles": [g.name for g in u.groups.all()],
        },
    )


def save_staff(
    r,
    first_name: str,
    last_name: str,
    phone: str,
    role: Literal["Администратор", "Менеджер", "Продюсер", "Модератор"],
    user_id: PositiveInt | None = None,
    active: bool = True,
):
    """Для суперпользователя. Создать сотрудника без пароля или заменить данные, активность и роль."""
    require(r.user.is_superuser)
    group = Group.objects.get(name=role)
    if user_id:
        obj = staff.get_queryset(r).select_for_update().get(pk=user_id, is_staff=True)
    else:
        obj = CustomUser(is_staff=True)
        obj.set_unusable_password()
    obj.phone = phone
    obj.first_name = first_name
    obj.last_name = last_name
    obj.is_active = active
    obj.full_clean()
    obj.save()
    obj.groups.set([group])
    return {"user_id": obj.pk, "role": role, "active": active}


READ = [contact_details, duplicate_pairs, list_staff]
WRITE = [save_contact, review_duplicate, merge_pair, save_staff]
