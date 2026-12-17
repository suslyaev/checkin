"""Small, event-scoped edits for the Studio guest list."""

import json

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from config.views import ActionView
from event.models import (
    STATUS_MODEL,
    Action,
    CategoryContact,
    CompanyContact,
    Contact,
    CustomUser,
    ModuleInstance,
    TypeGuestContact,
)

from .admin_site import site

refs = {
    "company": CompanyContact,
    "category": CategoryContact,
    "type_guest": TypeGuestContact,
}
names = ("last_name", "first_name", "middle_name", "nickname")
fields = (*names, *refs, "producer", "comment", "action_type")


def check(ok):
    if not ok:
        raise PermissionDenied


def fail(msg):
    raise ValidationError(msg)


def read(c, a, k):
    if k in refs:
        return getattr(getattr(c, k), "name", "")
    if k == "producer":
        return (
            f"{c.producer.last_name} {c.producer.first_name}" if c.producer_id else ""
        )
    return getattr(a if k in ("comment", "action_type") else c, k) or ""


@require_POST
def edit(request, pk):
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError()
        with transaction.atomic():
            aa = site._registry[Action]
            ca = site._registry[Contact]
            ma = site._registry[ModuleInstance]
            event = ma.get_queryset(request).get(pk=pk)
            check(ma.has_view_or_change_permission(request, event))
            check(ActionView()._get_user_events(request.user).filter(pk=pk).exists())
            existing = data.get("id")
            patch = data.get("changes", {})
            before = data.get("before", {})
            if (
                not isinstance(patch, dict)
                or not isinstance(before, dict)
                or any(
                    k not in fields or not isinstance(v, str) for k, v in patch.items()
                )
            ):
                raise ValueError()
            if existing:
                a = (
                    aa.get_queryset(request)
                    .select_for_update()
                    .get(pk=existing, event=event)
                )
                if a.contact_id != data.get("contact_id"):
                    fail("Контакт изменился. Обновите список.")
                if data.get("remove") is True:
                    check(aa.has_delete_permission(request, a))
                    a.delete()
                    return JsonResponse({"success": True})
                check(aa.has_change_permission(request, a))
                c = Contact.objects.select_for_update().get(pk=a.contact_id)
                if any(before.get(k) != read(c, a, k) for k in patch):
                    fail("Данные изменились. Обновите список перед сохранением.")
            else:
                check(aa.has_add_permission(request))
                a = Action(
                    event=event, create_user=request.user, action_type="announced"
                )
                if data.get("contact_id"):
                    c = (
                        ca.get_queryset(request)
                        .select_for_update()
                        .get(pk=data["contact_id"])
                    )
                    check(ca.has_view_or_change_permission(request, c))
                    if any(k not in ("comment", "action_type") for k in patch):
                        fail("Измените данные человека отдельно.")
                    if Action.objects.filter(event=event, contact=c).exists():
                        fail("Этот человек уже есть в списке мероприятия.")
                else:
                    check(ca.has_add_permission(request))
                    c = Contact()
            edits = {
                k: v.strip()
                for k, v in patch.items()
                if k not in ("comment", "action_type")
            }
            if edits and c.pk:
                check(ca.has_change_permission(request, c))
            for k, v in edits.items():
                if k in refs:
                    if len(v) > 100:
                        fail("Название справочника длиннее 100 символов.")
                    obj = refs[k].objects.filter(name=v).first() if v else None
                    if v and not obj:
                        check(site._registry[refs[k]].has_add_permission(request))
                        obj = refs[k].objects.get_or_create(name=v)[0]
                    setattr(c, k, obj)
                elif k == "producer":
                    if not v:
                        c.producer = None
                    else:
                        parts = v.split(maxsplit=1)
                        if len(parts) != 2:
                            fail("Выберите продюсера из справочника.")
                        matches = list(
                            CustomUser.objects.filter(
                                groups__name="Продюсер",
                                last_name__iexact=parts[0],
                                first_name__iexact=parts[1],
                            ).distinct()[:2]
                        )
                        if len(matches) != 1:
                            fail(
                                "Не удалось однозначно определить продюсера. Проверьте ФИО."
                            )
                        c.producer = matches[0]
                else:
                    if len(v) > 300:
                        fail("Слишком длинное значение.")
                    setattr(c, k, v)
            if not c.pk or edits:
                if not c.last_name or not c.first_name:
                    fail("Укажите фамилию и имя.")
                if not c.pk:
                    same = Contact.objects.filter(
                        last_name__iexact=c.last_name, first_name__iexact=c.first_name
                    )
                    if c.middle_name:
                        same = same.filter(middle_name__iexact=c.middle_name)
                    if same.exists() and not data.get("new_person"):
                        fail(
                            "Есть совпадение по ФИО. Найдите контакт через поиск или подтвердите создание тёзки."
                        )
                if c.pk:
                    # Contact.save() resizes the image on every call. This form edits no images.
                    Contact.objects.filter(pk=c.pk).update(
                        **{k: getattr(c, k) for k in edits}
                    )
                else:
                    c.save()
            a.contact = c
            if "action_type" in patch:
                if patch["action_type"] not in dict(STATUS_MODEL):
                    fail("Неизвестный статус.")
                a.action_type = patch["action_type"]
            if "comment" in patch:
                a.comment = patch["comment"]
            a.update_user = request.user
            a.save()
            return JsonResponse(
                {
                    "success": True,
                    "row": dict(
                        id=a.pk, contact_id=c.pk, **{k: read(c, a, k) for k in fields}
                    ),
                }
            )
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=409)
    except PermissionDenied:
        return JsonResponse({"error": "Нет прав на эту операцию."}, status=403)
    except (Action.DoesNotExist, Contact.DoesNotExist, ModuleInstance.DoesNotExist):
        return JsonResponse(
            {"error": "Запись недоступна. Обновите список."}, status=404
        )
    except (IntegrityError, TypeError, ValueError):
        return JsonResponse(
            {"error": "Не удалось сохранить. Проверьте заполненные поля."}, status=400
        )
