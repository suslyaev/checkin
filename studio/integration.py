"""Isolate URL reversal and template caches for the two admin interfaces."""

from pathlib import Path

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.template.backends.django import DjangoTemplates as BaseTemplates
from django.urls import get_urlconf
from django.utils.deprecation import MiddlewareMixin

URLCONF = "studio.urls"


class StudioMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if settings.STUDIO_ENABLED and request.path_info.startswith("/studio/"):
            # Django sets the request-local resolver before calling the view.
            # Existing reverse("admin:...") and {% url %} now stay inside Studio.
            request.urlconf = URLCONF

    def process_view(self, request, view_func, view_args, view_kwargs):
        if getattr(request, "urlconf", None) != URLCONF:
            return None
        from .access import check_access

        path = request.path_info
        if path not in ("/studio/", "/studio/portal/") and not path.startswith(
            "/studio/admin/"
        ):
            if not request.user.is_authenticated:
                return redirect_to_login(
                    request.get_full_path(),
                    "/studio/admin/login/"
                    if path.startswith("/studio/table/")
                    else "/studio/",
                )
        check_access(request)


class DjangoTemplates(BaseTemplates):
    """Keep the default backend for classic pages and use a distinct cached engine for Studio."""

    def __init__(self, params):
        super().__init__(params)
        options = params["OPTIONS"]
        self.studio = BaseTemplates(
            {
                **params,
                "DIRS": [Path(__file__).parent / "ui", *params["DIRS"]],
                "OPTIONS": {
                    **options,
                    "context_processors": [
                        *options["context_processors"],
                        "studio.views.navigation",
                    ],
                },
            }
        )

    def get_template(self, template_name):
        if get_urlconf() == URLCONF:
            return self.studio.get_template(template_name)
        return super().get_template(template_name)
