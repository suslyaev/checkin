"""Run with STUDIO_ENABLED=True and False in separate Django processes."""

from unittest import skipIf, skipUnless

from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles import finders
from django.test import Client, SimpleTestCase, TestCase
from django.urls import NoReverseMatch, reverse

from event.models import (
    Action,
    ActionLog,
    CompanyContact,
    Contact,
    CustomUser,
    ModuleInstance,
)


@skipIf(settings.STUDIO_ENABLED, "Studio enabled")
class DisabledTests(SimpleTestCase):
    def test_routes_disabled(self):
        for path in (
            "/studio/",
            "/studio/admin/",
            "/studio/table/",
            "/studio/guest-edit/1/",
        ):
            self.assertEqual(self.client.get(path).status_code, 404)
        with self.assertRaises(NoReverseMatch):
            reverse("studio:home")
        self.assertEqual(reverse("admin:index"), "/admin/")


@skipUnless(settings.STUDIO_ENABLED, "Studio disabled")
class StudioTests(TestCase):
    def test_public_icons(self):
        client = Client()
        icon = client.get("/favicon.ico")
        self.assertEqual(icon.status_code, 200)
        self.assertEqual(icon["Content-Type"], "image/x-icon")
        self.assertTrue(b"".join(icon.streaming_content).startswith(b"\x00\x00\x01\x00"))
        for path in ("/", "/studio/", "/admin/login/", "/studio/admin/login/"):
            self.assertContains(client.get(path), 'href="/favicon.ico"')


    @classmethod
    def setUpTestData(cls):
        cls.user = CustomUser.objects.create_superuser(phone="+79990000001")
        cls.other = CustomUser.objects.create_user(phone="+79990000002", is_staff=True)
        cls.event = ModuleInstance.objects.create(name="Тест", is_visible=True)
        cls.company = CompanyContact.objects.create(name="Альфа")
        cls.contact = Contact.objects.create(
            last_name="Тест", first_name="Гость", company=cls.company
        )
        cls.action = Action.objects.create(
            event=cls.event, contact=cls.contact, action_type="registered"
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_template_and_reverse_isolation(self):
        from .admin_site import site

        self.assertEqual(set(site._registry), set(admin.site._registry))
        self.assertIsNot(site._registry[Action], admin.site._registry[Action])
        self.assertEqual(reverse("studio:admin:index"), "/studio/admin/")
        for prefix in ("/studio", "", "/studio", ""):
            response = self.client.get(prefix + "/admin/")
            self.assertEqual(response.url, prefix + "/admin/event/moduleinstance/")
            for path in (
                "/admin/event/contact/",
                "/admin/event/moduleinstance/add/",
                "/table/",
                "/",
            ):
                with self.subTest(prefix=prefix, path=path):
                    response = self.client.get(prefix + path)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(
                        b"/static/studio/" in response.content, bool(prefix)
                    )
            response = self.client.get(prefix + "/admin/event/contact/")
            self.assertContains(
                response, 'data-ajax--url="' + prefix + '/admin/autocomplete/"'
            )
            self.assertContains(
                response, prefix + f"/admin/event/contact/{self.contact.pk}/change/"
            )
        self.assertEqual(reverse("admin:index"), "/admin/")

    def test_card_layout_in_initial_html(self):
        for model in ("contact", "action", "moduleinstance"):
            path = f"/admin/event/{model}/"
            with self.subTest(model=model):
                marker = '<table id="result_list" class="cards">'
                response = self.client.get("/studio" + path)
                self.assertContains(response, marker)
                self.assertContains(response, 'class="condensed preview')
                self.assertNotContains(self.client.get(path), marker)

    def test_staged_import_in_studio(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        path = "/admin/staged-import/contacts/"
        upload = self.client.get("/studio" + path)
        self.assertNotContains(upload, 'href="/studio/table/"')
        self.assertContains(upload, "studio/import.css")
        self.assertNotContains(self.client.get(path), "studio/import.css")
        data = ("Фамилия,Имя,Категория\n" + "".join(
            f"Иванов{i},Иван,Гость\n" for i in range(8)
        )).encode()
        response = self.client.post(
            "/studio" + path, {"file": SimpleUploadedFile("contacts.csv", data)},
            follow=True,
        )
        self.assertContains(response, 'class="import-stats"')
        self.assertContains(response, 'id="staged-import-form"')
        self.assertContains(response, 'value="import"')

        self.assertContains(response, 'Строки (8)')
        self.assertNotContains(response, 'Загружено строк:')

    def test_transfer_forms(self):
        for model in ("action", "contact"):
            for operation in ("import", "export"):
                path = f"/admin/event/{model}/{operation}/"
                with self.subTest(path=path):
                    page = self.client.get("/studio" + path)
                    self.assertContains(page, "studio/transfer.css")
                    self.assertContains(page, 'name="format"')
                    self.assertNotContains(self.client.get(path), "studio/transfer.css")

    def test_pages_and_assets(self):
        self.assertTrue(finders.find("studio/studio.css"))
        self.assertTrue(finders.find("studio/guests.js"))
        for path in (
            "portal/",
            "admin-info/",
            "admin/staged-import/contacts/",
            "admin/event/contact/import/",
            f"admin/event/action/{self.action.pk}/change/",
            f"admin/event/moduleinstance/{self.event.pk}/history/",
            f"admin/event/moduleinstance/{self.event.pk}/guests-table/",
            f"entry/{self.event.pk}/",
            f"event/instance/{self.event.pk}/checkins/",
            f"event/checkins/{self.action.pk}/detail/",
        ):
            with self.subTest(path=path):
                response = self.client.get("/studio/" + path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(b"/studio/assets/", response.content)
        for model in admin.site._registry:
            opts = model._meta
            with self.subTest(model=opts.label):
                url = reverse(
                    f"studio:admin:{opts.app_label}_{opts.model_name}_changelist"
                )
                self.assertContains(self.client.get(url), "/static/studio/studio.js")

    def test_shared_session_and_login(self):
        anon = Client()
        self.assertEqual(
            anon.get("/studio/admin/").url, "/studio/admin/login/?next=/studio/admin/"
        )
        self.assertEqual(anon.get("/admin/").url, "/admin/login/?next=/admin/")
        self.assertContains(anon.get("/studio/"), "Вход в Studio")
        self.assertNotContains(anon.get("/"), "Вход в Studio")
        self.assertEqual(self.client.post("/studio/logout/").url, "/studio/")
        self.assertIn("/admin/login/", self.client.get("/admin/").url)

    def test_filter_compatibility(self):
        b = CompanyContact.objects.create(name="Бета")
        Contact.objects.create(first_name="Другой", last_name="Контакт", company=b)
        Contact.objects.create(first_name="Без", last_name="Компании")
        for prefix in ("", "/studio"):
            result = self.client.get(
                prefix + "/admin/event/contact/",
                {"company__pk__in": f"{b.pk},{self.company.pk}"},
            )
            self.assertEqual(result.context["cl"].result_count, 2)

    def test_guest_update_conflict_and_log(self):
        url = f"/studio/guest-edit/{self.event.pk}/"
        body = {
            "id": self.action.pk,
            "contact_id": self.contact.pk,
            "before": {"action_type": "registered"},
            "changes": {"action_type": "visited"},
        }
        self.assertEqual(
            self.client.post(url, body, content_type="application/json").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(url, body, content_type="application/json").status_code,
            409,
        )
        self.assertEqual(
            ActionLog.objects.get(action=self.action).new_status, "visited"
        )
        self.contact.refresh_from_db()
        self.assertEqual(self.contact.company_id, self.company.pk)
        self.assertContains(
            self.client.get(f"/studio/admin/event/action/{self.action.pk}/change/"),
            "studio/history.js",
        )

    def test_guest_create_edit_delete(self):
        url = f"/studio/guest-edit/{self.event.pk}/"

        def post(body):
            return self.client.post(url, body, content_type="application/json")

        body = {
            "changes": {
                "first_name": "Анна",
                "last_name": "Иванова",
                "company": "Альфа",
            }
        }
        row = post(body).json()["row"]
        self.assertEqual(post(body).status_code, 409)
        ref = {"id": row["id"], "contact_id": row["contact_id"]}
        self.assertEqual(
            post(
                dict(ref, before={"nickname": ""}, changes={"nickname": "тест"})
            ).status_code,
            200,
        )
        self.assertEqual(post(dict(ref, remove=True)).status_code, 200)
        self.assertFalse(Action.objects.filter(pk=row["id"]).exists())
        self.assertEqual(Contact.objects.get(pk=row["contact_id"]).nickname, "тест")

    def test_permissions_and_csrf(self):
        url = f"/studio/guest-edit/{self.event.pk}/"
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(
            strict.post(url, {}, content_type="application/json").status_code, 403
        )
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.post(url, {}, content_type="application/json").status_code, 403
        )
        self.assertEqual(
            self.client.get(
                f"/studio/admin/event/moduleinstance/{self.event.pk}/guests-data/"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/studio/entry/{self.event.pk}/").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/studio/actions/?event_id={self.event.pk}").status_code,
            404,
        )
        self.assertNotContains(self.client.get("/studio/"), self.event.name)
