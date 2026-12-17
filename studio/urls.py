"""The root resolver also includes these routes under the studio namespace."""

from django.urls import include, path

from attendly_mcp.oauth import authorize
from config import views as portal

from . import guest_edit, mcp_keys, views
from .admin_site import site

routes = [
    path("admin/mcp-authorize/", authorize, name="mcp_authorize"),
    path("mcp/", mcp_keys.keys, name="mcp_keys"),
    path("", views.schedule, name="home"),
    path("portal/", portal.home, name="portal"),
    path("entry/<int:pk>/", views.entry, name="entry"),
    path(
        "guest-edit/<int:pk>/",
        site.admin_view(guest_edit.edit),
        name="studio_guest_edit",
    ),
    path("admin/", site.urls),
    path("table/", include("table.urls")),
    path("event/", include("event.urls")),
    path("logout/", portal.custom_logout, name="logout"),
    path("events-list/", portal.get_user_events, name="events-list"),
    path("admin-info/", views.admin_info, name="admin-info"),
    path("actions/", portal.ActionView.as_view(), name="actions"),
    path(
        "available-contacts/",
        portal.AvailableContactsView.as_view(),
        name="available_contacts",
    ),
    path("api/contacts/", portal.ContactCreateView.as_view(), name="contact_create"),
    path("api/companies/", portal.CompaniesView.as_view(), name="companies"),
    path("api/categories/", portal.CategoriesView.as_view(), name="categories"),
    path("api/types/", portal.TypeGuestView.as_view(), name="types"),
]

urlpatterns = [path("studio/", include(routes))]
