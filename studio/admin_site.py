"""Use the same ModelAdmin classes, with a separate instance per site."""

from django.contrib import admin
from django.urls import reverse

from event.admin import CustomAdminSite


class StudioSite(CustomAdminSite):
    site_url = "/studio/"

    def get_app_list(self, request, app_label=None):
        groups = super().get_app_list(request, app_label)
        for group in groups:
            group["app_url"] = reverse("admin:app_list", kwargs={"app_label": "event"})
        return groups


site = StudioSite(name="studio_admin")
for model, model_admin in admin.site._registry.items():
    site.register(model, type(model_admin))
