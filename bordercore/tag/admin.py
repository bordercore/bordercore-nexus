"""Django admin configuration for the Tag app."""

from typing import Any

from django.contrib import admin

from tag.models import Tag, TagAlias


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    def save_model(self, request: Any, obj: Tag, form: Any, change: bool) -> None:
        obj.save(revision_author=request.user)

    def delete_model(self, request: Any, obj: Tag) -> None:
        obj.delete(revision_author=request.user)

    def delete_queryset(self, request: Any, queryset: Any) -> None:
        for tag in queryset.order_by("user_id", "pk"):
            tag.delete(revision_author=request.user)


admin.site.register(TagAlias)
