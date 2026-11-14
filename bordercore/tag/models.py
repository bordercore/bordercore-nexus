"""
Models for tagging system including tags, tag-todo, tag-bookmark, tag-habit relations, and tag aliases.

This module defines:
- `Tag`: A label assigned to items such as bookmarks, todos, and habits.
- `TagTodo` / `TagBookmark` / `TagHabit`: Intermediate models to assign and sort tags.
- `TagAlias`: An alternate name for a tag.
It includes logic for ensuring lowercase names, preventing name collisions, and user pinning.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from django.apps import apps
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Count, Model, Q
from django.db.models.functions import Lower
from django.db.models.query import QuerySet
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from lib.mixins import SortOrderMixin

if TYPE_CHECKING:
    from bookmark.models import Bookmark
    from habit.models import Habit
    from todo.models import Todo


class TagQuerySet(models.QuerySet):
    """Identity changes must take the document revision path."""

    def update(self, **kwargs: Any) -> int:
        if {"name", "user", "user_id"}.intersection(kwargs):
            raise ValidationError("Rename tags with Tag.save() so document revisions are recorded.")
        return super().update(**kwargs)

    def delete(self) -> tuple[int, dict[str, int]]:
        total = 0
        counts: dict[str, int] = {}
        with transaction.atomic():
            for tag in self.order_by("user_id", "pk"):
                deleted, per_model = tag.delete()
                total += deleted
                for model, count in per_model.items():
                    counts[model] = counts.get(model, 0) + count
        return total, counts


class Tag(models.Model):
    """
    A tag is a user-defined label that can be assigned to bookmarks, todos,
    and other items. Tags can be pinned, marked as meta.
    """
    name = models.TextField()
    is_meta = models.BooleanField(default=False)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    objects = TagQuerySet.as_manager()

    bookmarks: models.ManyToManyField["Bookmark", "TagBookmark"] = models.ManyToManyField(
        "bookmark.Bookmark", through="TagBookmark"
    )
    todos: models.ManyToManyField["Todo", "TagTodo"] = models.ManyToManyField(
        "todo.Todo", through="TagTodo"
    )
    habits: models.ManyToManyField["Habit", "TagHabit"] = models.ManyToManyField(
        "habit.Habit", through="TagHabit"
    )

    def __str__(self) -> str:
        return self.name

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["name", "user"],
                name="tag_unique_name_user",
            ),
            models.CheckConstraint(
                name="check_no_commas",
                condition=~Q(name__contains=",")
            ),
            models.CheckConstraint(
                name="check_name_is_lowercase",
                condition=Q(name=Lower("name"))
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        """
        Validates that no TagAlias exists with the same name for this user before saving.
        """
        actor = kwargs.pop("revision_author", None)
        if TagAlias.objects.filter(name=self.name, user=self.user).exists():
            raise ValidationError(f"An alias with this same name already exists: {self}")
        if self._state.adding:
            super().save(*args, **kwargs)
            return
        from blob.document_revisions import tag_document_edits

        with transaction.atomic():
            previous = Tag.objects.get(pk=self.pk)
            if self.user_id != previous.user_id:
                raise ValidationError("A tag's owner cannot be changed.")
            # Hold the owner lock even for metadata-only saves: they must not
            # accidentally save a stale name after a concurrent rename.
            User.objects.select_for_update().get(pk=previous.user_id)
            previous.refresh_from_db()
            fields = kwargs.get("update_fields")
            changes_name = (fields is None or "name" in fields) and self.name != previous.name
            if changes_name:
                with tag_document_edits(previous, author=actor, operation=f"Rename to {self.name}:"):
                    super().save(*args, **kwargs)
            else:
                super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        from blob.document_revisions import tag_document_edits

        actor = kwargs.pop("revision_author", None)
        with tag_document_edits(self, author=actor, operation="Delete"):
            return super().delete(*args, **kwargs)

    def get_related_counts(self) -> QuerySet:
        """
        Returns a QuerySet with annotation counts of all related models for this tag.

        Returns:
            A QuerySet of annotated counts.
        """
        return Tag.objects.filter(pk=self.pk) \
                          .annotate(
                              Count("blob", distinct=True),
                              Count("bookmark", distinct=True),
                              Count("album", distinct=True),
                              Count("collection", distinct=True),
                              Count("todo", distinct=True),
                              Count("question", distinct=True),
                              Count("song", distinct=True)
                          ).values()

    def pin(self) -> None:
        """
        Pin this tag to the current user's user profile using the UserTag model.
        """
        UserTag = apps.get_model("accounts", "UserTag")
        c = UserTag(userprofile=self.user.userprofile, tag=self)
        c.save()

    def unpin(self) -> None:
        """
        Unpin this tag from the current user's user profile.
        """
        UserTag = apps.get_model("accounts", "UserTag")
        sort_order_user_tag = UserTag.objects.get(userprofile=self.user.userprofile, tag=self)
        sort_order_user_tag.delete()

    def is_pinned_for(self, user: User) -> bool:
        """
        Return True if this tag is pinned for the given user.
        """
        UserTag = apps.get_model("accounts", "UserTag")
        return UserTag.objects.filter(userprofile=user.userprofile, tag=self).exists()

    @staticmethod
    def get_meta_tags(user: User) -> list[str]:
        """
        Get all distinct meta tags for the given user, using cache if available.

        Args:
            user: The user for whom to retrieve meta tags.

        Returns:
            A list of tag names marked as meta.
        """
        cache_key = f"meta_tags_{user.id}"
        tag_names = cache.get(cache_key)
        if tag_names is None:
            tag_names = list(
                Tag.objects.filter(user=user, blob__user=user, is_meta=True)
                .distinct("name")
                .values_list("name", flat=True)
            )
            cache.set(cache_key, tag_names, timeout=300)
        return tag_names


class TagTodo(SortOrderMixin):
    """
    Intermediate model linking Tags and Todos with sortable ordering.
    """
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)
    todo = models.ForeignKey("todo.Todo", on_delete=models.CASCADE)

    field_name = "tag"

    def __str__(self) -> str:
        return f"SortOrder: {self.tag}, {self.todo}"

    class Meta:
        ordering = ("sort_order",)
        constraints = [
            models.UniqueConstraint(
                fields=["tag", "todo"],
                name="tagtodo_unique_tag_todo",
            ),
        ]


@receiver(pre_delete, sender=TagTodo)
def remove_todo(sender: type[Model], instance: TagTodo, **kwargs: Any) -> None:
    """
    Signal handler to clean up when a TagTodo is deleted.
    """
    instance.handle_delete()


class TagBookmark(SortOrderMixin):
    """
    Intermediate model linking Tags and Bookmarks with sortable ordering.
    """
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)
    bookmark = models.ForeignKey("bookmark.Bookmark", on_delete=models.CASCADE)

    field_name = "tag"

    def __str__(self) -> str:
        return f"SortOrder: {self.tag}, {self.bookmark}"

    class Meta:
        ordering = ("sort_order",)
        constraints = [
            models.UniqueConstraint(
                fields=["tag", "bookmark"],
                name="tagbookmark_unique_tag_bookmark",
            ),
        ]


@receiver(pre_delete, sender=TagBookmark)
def remove_bookmark(sender: type[Model], instance: TagBookmark, **kwargs: Any) -> None:
    """
    Signal handler to clean up when a TagBookmark is deleted.
    """
    instance.handle_delete()


class TagHabit(SortOrderMixin):
    """
    Intermediate model linking Tags and Habits with sortable ordering.
    """
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)
    habit = models.ForeignKey("habit.Habit", on_delete=models.CASCADE)

    field_name = "tag"

    def __str__(self) -> str:
        return f"SortOrder: {self.tag}, {self.habit}"

    class Meta:
        ordering = ("sort_order",)
        constraints = [
            models.UniqueConstraint(
                fields=["tag", "habit"],
                name="taghabit_unique_tag_habit",
            ),
        ]


@receiver(pre_delete, sender=TagHabit)
def remove_habit(sender: type[Model], instance: TagHabit, **kwargs: Any) -> None:
    """
    Signal handler to clean up when a TagHabit is deleted.
    """
    instance.handle_delete()


class TagAlias(models.Model):
    """
    Represents an alternate name (alias) for a Tag.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False)
    name = models.TextField(unique=True)
    tag = models.OneToOneField(Tag, on_delete=models.PROTECT)
    user = models.ForeignKey(User, on_delete=models.PROTECT)

    def __str__(self) -> str:
        return self.name

    class Meta:
        verbose_name_plural = "Tag Aliases"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Normalize the alias name and enforce the tag/alias name invariant.

        The name is lowercased to match Tag.name (forced lowercase by a
        CheckConstraint) so aliases stay discoverable via the case-sensitive
        search lookups. Saving is also blocked when a Tag with the same name
        already exists for this user — the inverse of the guard in Tag.save() —
        so the invariant holds regardless of entry point (view, shell, admin).
        """
        self.name = self.name.lower()
        if Tag.objects.filter(name=self.name, user=self.user).exists():
            raise ValidationError(f"A tag with this same name already exists: {self}")
        super().save(*args, **kwargs)
