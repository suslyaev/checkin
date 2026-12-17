"""Explicit allowlist of editable directories. Never expose arbitrary Django models."""

from typing import Literal

from django.forms.models import model_to_dict
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from event.models import (
    CategoryContact,
    Community,
    CommunityMember,
    CompanyContact,
    Contact,
    KnownFirstName,
    KnownLastName,
    SocialNetwork,
    TypeGuestContact,
)
from studio.admin_site import site

from .operations import Limit, Offset, page, require

Directory = Literal[
    "company",
    "category",
    "type_guest",
    "community",
    "social_network",
    "known_first_name",
    "known_last_name",
]
directories = {
    "company": CompanyContact,
    "category": CategoryContact,
    "type_guest": TypeGuestContact,
    "community": Community,
    "social_network": SocialNetwork,
    "known_first_name": KnownFirstName,
    "known_last_name": KnownLastName,
}


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    comment: str | None = None
    color: str | None = Field(default=None, pattern=r"^#[a-fA-F0-9]{6}$")


def directory_entries(
    r, directory: Directory, search: str = "", offset: Offset = 0, limit: Limit = 30
):
    """Поиск в справочнике по названию. Возвращает ID, название и доступные свойства."""
    admin = site._registry[directories[directory]]
    require(admin.has_view_or_change_permission(r))
    rows = admin.get_queryset(r).filter(name__icontains=search).order_by("pk")
    return page(rows, offset, limit, lambda obj: {"id": obj.pk, **model_to_dict(obj)})


def save_entry(
    r, directory: Directory, changes: Entry, entry_id: PositiveInt | None = None
):
    """Добавить или изменить запись справочника. color (#RRGGBB) только для категорий и типов."""
    model = directories[directory]
    admin = site._registry[model]
    if entry_id:
        obj = model.objects.select_for_update().get(
            pk=entry_id, id__in=admin.get_queryset(r)
        )
        require(admin.has_change_permission(r, obj))
    else:
        require(admin.has_add_permission(r))
        obj = model()
    for key, value in changes.model_dump(exclude_unset=True).items():
        if key not in model_to_dict(obj):
            raise ValueError("Поле отсутствует в данном справочнике.")
        setattr(obj, key, value)
    obj.full_clean()
    obj.save()
    return {"id": obj.pk, **model_to_dict(obj)}


def delete_entry(r, directory: Directory, entry_id: PositiveInt, confirm_name: str):
    """Удалить неиспользуемую запись справочника после подтверждения её названия."""
    model = directories[directory]
    admin = site._registry[model]
    obj = model.objects.select_for_update().get(
        pk=entry_id, id__in=admin.get_queryset(r)
    )
    require(admin.has_delete_permission(r, obj))
    if obj.name != confirm_name or any(
        getattr(obj, rel.get_accessor_name()).exists()
        for rel in model._meta.related_objects
    ):
        raise ValueError("Проверьте название и связанные записи.")
    admin.log_deletion(r, obj, str(obj))
    admin.delete_model(r, obj)
    return {"deleted": entry_id}


def community_members(
    r, community_id: PositiveInt, offset: Offset = 0, limit: Limit = 30
):
    """Участники сообщества с идентификаторами контактов."""
    require(
        r.user.has_perms(
            ["event.view_community", "event.view_contact", "event.view_communitymember"]
        )
    )
    rows = CommunityMember.objects.filter(community_id=community_id).order_by("pk")
    return page(
        rows.values("contact_id", "contact__first_name", "contact__last_name"),
        offset,
        limit,
        dict,
    )


def change_membership(
    r,
    community_id: PositiveInt,
    contact_id: PositiveInt,
    operation: Literal["add", "remove"],
):
    """Добавить контакт в сообщество или исключить из него."""
    perm = "add" if operation == "add" else "delete"
    require(
        r.user.has_perms(
            [
                "event.change_community",
                "event.view_contact",
                f"event.{perm}_communitymember",
            ]
        )
    )
    community = Community.objects.select_for_update().get(pk=community_id)
    contact = site._registry[Contact].get_queryset(r).get(pk=contact_id)
    rows = CommunityMember.objects.filter(community=community, contact=contact)
    if operation == "add":
        _, changed = CommunityMember.objects.get_or_create(
            community=community, contact=contact
        )
    else:
        changed = bool(rows.delete()[0])
    return {"changed": changed}


READ = [directory_entries, community_members]
WRITE = [save_entry, delete_entry, change_membership]
