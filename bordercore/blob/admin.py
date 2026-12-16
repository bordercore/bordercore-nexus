"""Django admin configuration for the blob app.

This module registers the Blob, BlobTemplate, and MetaData models with Django's
admin interface, allowing administrators to manage blobs, blob templates, and
metadata through the admin panel.
"""

from typing import Any, cast

from django import forms
from django.contrib import admin
from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse

from blob.document_revisions import (RevisionConflict, document_edit,
                                     parse_expected_revision,
                                     record_initial_revision)
from blob.models import Blob, BlobTemplate, MetaData


class BlobAdminForm(forms.ModelForm):
    content = forms.CharField(required=False, strip=False, widget=forms.Textarea)
    expected_revision = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Blob
        fields = "__all__"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["expected_revision"] = self.instance.revision

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if self.instance.pk:
            expected = parse_expected_revision(data.get("expected_revision"))
            if expected != self.instance.revision:
                raise forms.ValidationError("This document changed. Your draft is preserved below; reload in another tab to reconcile it.")
        return data


@admin.register(Blob)
class BlobAdmin(admin.ModelAdmin):
    """Record one revision for an admin edit, including its related tags."""

    readonly_fields = ("revision", "content_format")
    form = BlobAdminForm

    def get_readonly_fields(self, request: HttpRequest, obj: Blob | None = None) -> tuple[str, ...]:
        return (*self.readonly_fields, "user") if obj else self.readonly_fields

    def changeform_view(self, request: HttpRequest, object_id: str | None = None,
                        form_url: str = "", extra_context: dict[str, Any] | None = None) -> HttpResponse:
        obj = self.get_object(request, object_id) if object_id else None
        if request.method == "POST" and obj is not None and self.has_change_permission(request, obj):
            try:
                expected = parse_expected_revision(request.POST.get("expected_revision"))
                with document_edit(obj, expected_revision=expected,
                                   author=cast(User, request.user), client="django-admin"):
                    return super().changeform_view(request, object_id, form_url, extra_context)
            except (forms.ValidationError, RevisionConflict):
                # The bound form reports the stale/missing token without losing input.
                return super().changeform_view(request, object_id, form_url, extra_context)
        return super().changeform_view(request, object_id, form_url, extra_context)

    def save_model(self, request: HttpRequest, obj: Blob, form: Any, change: bool) -> None:
        User.objects.select_for_update().get(pk=obj.user_id)
        super().save_model(request, obj, form, change)

    def save_related(self, request: HttpRequest, form: Any,
                     formsets: Any, change: bool) -> None:
        super().save_related(request, form, formsets, change)
        if not change:
            record_initial_revision(form.instance, author=cast(User, request.user), client="django-admin")


admin.site.register(BlobTemplate)
admin.site.register(MetaData)
