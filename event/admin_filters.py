"""Multi-value foreign-key filters for the published django-admin-autocomplete-filter."""

from admin_auto_filters.filters import AutocompleteFilter
from django import forms
from django.contrib.admin import SimpleListFilter
from django.contrib.admin.widgets import AutocompleteSelectMultiple


class AutocompleteFilterMultiple(AutocompleteFilter):
    """Keep the existing field__pk__in=a,b URLs without a local package fork."""

    def __init__(self, request, params, model, model_admin):
        self.parameter_name = f"{self.field_name}__pk__in"
        SimpleListFilter.__init__(self, request, params, model, model_admin)
        relation = model._meta.get_field(self.field_name)
        field = forms.ModelMultipleChoiceField(
            queryset=relation.related_model._default_manager.all(),
            widget=AutocompleteSelectMultiple(relation, model_admin.admin_site),
            required=False,
        )
        self._add_media(model_admin, field.widget)
        self.ids = [
            part for part in (self.value() or "").split(",") if part.isdecimal()
        ]
        self.rendered_widget = field.widget.render(
            self.parameter_name,
            self.ids,
            attrs={"id": f"id-{self.parameter_name}-dal-filter"},
        )

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(**{self.parameter_name: self.ids})
        return queryset
