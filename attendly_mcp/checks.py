import os
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.test import TestCase

from event.management.commands.mcp_token import Command
from event.models import Action, ActionLog, CustomUser, ModuleInstance

from . import catalog, people
from . import operations as op
from .server import invoke


class MCPTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_superuser("12345")
        self.env = patch.dict(
            os.environ,
            ATTENDLY_MCP_TOKEN=Command().handle(self.user.pk, True),
            ATTENDLY_MCP_WRITE="1",
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.event = self.run_tool(op.save_event, changes=op.EventPatch(name="Вечер"))[
            "id"
        ]
        self.other = ModuleInstance.objects.create(name="Другой")
        self.row = self.run_tool(
            op.add_guest,
            event_id=self.event,
            changes=op.GuestPatch(last_name="Новикова", first_name="Ева"),
        )["row"]
        self.ids = {"event_id": self.event, "guest_id": self.row["id"]}

    def run_tool(self, fn, **kwargs):
        return invoke(fn, kwargs, fn in op.WRITE + catalog.WRITE + people.WRITE)

    def test_door(self):
        self.assertTrue(self.run_tool(op.check_in, **self.ids)["changed"])
        self.assertFalse(self.run_tool(op.check_in, **self.ids)["changed"])
        self.assertEqual(
            self.run_tool(op.event_stats, event_id=self.event)["statuses"]["visited"], 1
        )
        self.run_tool(op.undo_check_in, **self.ids)
        self.assertEqual(
            self.run_tool(op.history, **self.ids)["items"][0]["new_status"],
            "registered",
        )
        self.assertEqual(ActionLog.objects.filter(create_user=self.user).count(), 2)

    def test_scope(self):
        user = CustomUser.objects.create_user("456", is_staff=True)
        user.groups.add(Group.objects.create(name="Модератор"))
        user.user_permissions.set(
            Permission.objects.filter(
                codename__in=["view_moduleinstance", "view_action"]
            )
        )
        os.environ["ATTENDLY_MCP_TOKEN"] = Command().handle(user.pk, True)
        ModuleInstance.objects.get(pk=self.event).checkers.add(user)
        self.assertEqual(len(self.run_tool(op.list_events)["items"]), 1)
        self.run_tool(op.check_in, **self.ids)
        with self.assertRaises(ValueError):
            self.run_tool(op.event_stats, event_id=self.other.pk)
        with self.assertRaises(ValueError):
            self.run_tool(
                op.set_status,
                event_id=self.event,
                guest_ids=[self.row["id"]],
                expected="visited",
                status="cancelled",
            )
        user.set_unusable_password()
        user.save()
        with self.assertRaises(ValueError):
            self.run_tool(op.list_events)

    def test_atomic(self):
        with self.assertRaises(ValueError):
            self.run_tool(
                op.set_status,
                event_id=self.event,
                guest_ids=[self.row["id"], 9999],
                expected="announced",
                status="registered",
            )
        self.assertFalse(ActionLog.objects.exists())
        self.assertEqual(Action.objects.get().action_type, "announced")
        os.environ["ATTENDLY_MCP_WRITE"] = "0"
        with self.assertRaises(ValueError):
            self.run_tool(op.check_in, **self.ids)

    def test_edit_copy_remove(self):
        ids = dict(**self.ids, contact_id=self.row["contact_id"])
        edit = dict(
            **ids,
            before=op.GuestPatch(comment=""),
            changes=op.GuestPatch(comment="VIP"),
        )
        self.run_tool(op.edit_guest, **edit)
        with self.assertRaises(ValueError):
            self.run_tool(op.edit_guest, **edit)
        self.assertEqual(
            self.run_tool(op.list_guests, **self.ids)["items"][0]["comment"], "VIP"
        )
        for n in (1, 0):
            self.assertEqual(
                self.run_tool(
                    op.copy_guests,
                    source_event_id=self.event,
                    target_event_id=self.other.pk,
                )["added"],
                n,
            )
        self.run_tool(op.remove_guest, **ids, confirm=True)
        self.assertEqual(Action.objects.get().event_id, self.other.pk)

    def test_team_delete(self):
        user = CustomUser.objects.create_user("789", is_staff=True)
        user.groups.add(Group.objects.create(name="Модератор"))
        team = {"event_id": self.event, "role": "checkers"}
        self.run_tool(op.assign_staff, **team, user_id=user.pk, operation="add")
        self.assertEqual(
            self.run_tool(op.event_team, **team)["items"][0]["id"], user.pk
        )
        self.run_tool(op.assign_staff, **team, user_id=user.pk, operation="remove")
        with self.assertRaises(ValueError):
            self.run_tool(
                op.delete_event,
                event_id=self.event,
                confirm_name="Вечер",
                expected_guests=0,
            )
        self.run_tool(
            op.delete_event,
            event_id=self.event,
            confirm_name="Вечер",
            expected_guests=1,
        )
        self.assertFalse(Action.objects.exists())

    def test_key_scope(self):
        os.environ["ATTENDLY_MCP_TOKEN"] = Command().handle(self.user.pk, False)
        self.run_tool(op.list_events)
        with self.assertRaises(ValueError):
            self.run_tool(op.check_in, **self.ids)

    def test_catalog(self):
        entry = self.run_tool(
            catalog.save_entry,
            directory="community",
            changes=catalog.Entry(name="Клуб"),
        )
        args = {"community_id": entry["id"], "contact_id": self.row["contact_id"]}
        self.run_tool(catalog.change_membership, **args, operation="add")
        remove = {
            "directory": "community",
            "entry_id": entry["id"],
            "confirm_name": "Клуб",
        }
        with self.assertRaises(ValueError):
            self.run_tool(catalog.delete_entry, **remove)
        self.run_tool(catalog.change_membership, **args, operation="remove")
        self.run_tool(catalog.delete_entry, **remove)

    def test_import(self):
        row = op.ImportGuest(
            changes=op.GuestPatch(last_name="Тест", first_name="А", company="ООО")
        )
        args = {"event_id": self.event, "rows": [row]}
        self.run_tool(op.import_guests, **args)
        self.assertEqual(Action.objects.count(), 1)
        self.run_tool(op.import_guests, **args, preview=False)
        groups = self.run_tool(
            op.attendance_breakdown, event_id=self.event, group_by="company"
        )
        self.assertEqual(len(groups["items"]), 2)

    def test_people(self):
        from event.models import ContactDuplicateConflict

        group = Group.objects.create(name="Менеджер")
        self.run_tool(
            people.save_staff,
            first_name="А",
            last_name="Б",
            phone="+70000000001",
            role=group.name,
        )
        self.assertEqual(len(self.run_tool(people.list_staff)["items"]), 1)
        contact = self.run_tool(
            people.save_contact,
            changes=people.ContactPatch(first_name="А", last_name="Б"),
        )
        pair = ContactDuplicateConflict.objects.create(
            contact_a_id=self.row["contact_id"], contact_b_id=contact["contact_id"]
        )
        self.run_tool(people.review_duplicate, pair_id=pair.pk, status="duplicate")
        self.run_tool(
            people.merge_pair,
            pair_id=pair.pk,
            keep_id=self.row["contact_id"],
            confirm_delete_id=contact["contact_id"],
        )
        self.assertFalse(ContactDuplicateConflict.objects.exists())
