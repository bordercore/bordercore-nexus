"""
Models for the collection system.

This module defines Collection (a user-created grouping of Blobs and Bookmarks)
and CollectionObject (the through-table linking Collections to their contents).
Collections support tags, favorites, thumbnails, and paginated browsing of their
contents.
"""

from __future__ import unicode_literals

import logging
import re
import uuid
from random import randint
from typing import TYPE_CHECKING, Any

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import CheckConstraint, F, Q, UniqueConstraint
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

if TYPE_CHECKING:
    from blob.models import Blob
    from bookmark.models import Bookmark

from collection.services import (delete_collection_thumbnail,
                                 publish_create_collection_thumbnail)
from lib.exceptions import DuplicateObjectError
from lib.mixins import ElasticsearchMixin, SortOrderMixin, TimeStampedModel
from tag.models import Tag

log = logging.getLogger(f"bordercore.{__name__}")

BLOB_COUNT_PER_PAGE = 30


class Collection(ElasticsearchMixin, TimeStampedModel):
    """
    A user-created grouping of Blobs and Bookmarks organized around a theme.

    Collections allow users to organize their content (Blobs and Bookmarks) into
    logical groups. Each Collection can have tags, a description, favorite status,
    and automatically generates a thumbnail cover image. Collections support
    paginated browsing, filtering by tags, and random ordering of contents.
    """

    uuid = models.UUIDField(default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    tags = models.ManyToManyField(Tag)
    description = models.TextField(blank=True, default="")
    is_favorite = models.BooleanField(default=False)

    class Meta:
        ordering = ("-modified", "-created")
        indexes = [
            models.Index(fields=["user", "-created"]),
        ]

    def __str__(self) -> str:
        """Return string representation of the collection.

        Returns:
            The name of the collection.
        """
        return self.name

    def get_absolute_url(self) -> str:
        """Return the canonical URL for viewing this collection.

        Returns:
            The detail page URL for this collection.
        """
        return reverse("collection:detail", kwargs={"uuid": self.uuid})

    @property
    def cover_url(self) -> str:
        """Return the URL for this collection's thumbnail cover image.

        Returns:
            The S3 URL path to the collection's cover thumbnail.
        """
        return f"{settings.COVER_URL}collections/{self.uuid}.jpg"

    def add_object(self, object: "Blob | Bookmark") -> None:
        """Add a Blob or Bookmark to this collection.

        Creates a CollectionObject linking this collection to the provided object.
        If the object is already in the collection, raises DuplicateObjectError.
        After adding, updates the collection's modified timestamp and regenerates
        the thumbnail.

        Args:
            object: A Blob or Bookmark instance to add to the collection.

        Raises:
            DuplicateObjectError: If the object is already in this collection.
            ValueError: If the object is not a Blob or Bookmark.
        """
        Blob = apps.get_model("blob.Blob")
        Bookmark = apps.get_model("bookmark.Bookmark")

        if isinstance(object, Bookmark):
            if CollectionObject.objects.filter(collection=self, bookmark=object).exists():
                raise DuplicateObjectError
            co = CollectionObject(collection=self, bookmark=object)
        elif isinstance(object, Blob):
            if CollectionObject.objects.filter(collection=self, blob=object).exists():
                raise DuplicateObjectError
            co = CollectionObject(collection=self, blob=object)
        else:
            raise ValueError(f"Unsupported type: {type(object)}")
        co.save()

        self.modified = timezone.now()
        self.save(update_fields=["modified"])

        self.create_collection_thumbnail()

    def remove_object(self, object_uuid: str) -> None:
        """Remove a Blob or Bookmark from this collection by UUID.

        Finds the CollectionObject linking this collection to the object with the
        given UUID and deletes it. Updates the collection's modified timestamp
        and regenerates the thumbnail.

        Args:
            object_uuid: The UUID (as string) of the Blob or Bookmark to remove.

        Raises:
            CollectionObject.DoesNotExist: If no object with that UUID exists
                in this collection.
        """
        co = CollectionObject.objects.get(
            Q(blob__uuid=object_uuid) | Q(bookmark__uuid=object_uuid),
            collection__uuid=self.uuid
        )
        co.delete()

        self.modified = timezone.now()
        self.save(update_fields=["modified"])

        self.create_collection_thumbnail()

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save the collection and optionally re-index in Elasticsearch.

        Args:
            *args: Variable length argument list.
            **kwargs: May include 'index_es' to skip indexing (default True).
        """
        # Remove any custom parameters before calling the parent class
        index_es = kwargs.pop("index_es", True)

        super().save(*args, **kwargs)

        # Index the collection in Elasticsearch
        if index_es:
            self.index_es_document()

    # Alias for backward compatibility with callers using the old name
    index_collection = ElasticsearchMixin.index_es_document

    @property
    def elasticsearch_document(self) -> dict[str, Any]:
        """Build the dict representation for Elasticsearch indexing.

        Returns:
            Dictionary containing the collection data formatted for Elasticsearch indexing.
        """
        tags = list(self.tags.values_list("name", flat=True))

        return {
            "_index": settings.ELASTICSEARCH_INDEX,
            "_id": self.uuid,
            "_source": {
                "bordercore_id": self.id,
                "uuid": self.uuid,
                "name": self.name,
                "tags": tags,
                "description": self.description,
                "is_favorite": self.is_favorite,
                "importance": 10 if self.is_favorite else 1,
                "last_modified": self.modified,
                "doctype": "collection",
                "date": {"gte": self.created.strftime("%Y-%m-%d %H:%M:%S"), "lte": self.created.strftime("%Y-%m-%d %H:%M:%S")},
                "date_unixtime": str(int(self.created.timestamp())),
                "user_id": self.user_id,
                **settings.ELASTICSEARCH_EXTRA_FIELDS
            }
        }

    def delete(
            self,
            using: Any | None = None,
            keep_parents: bool = False,
    ) -> tuple[int, dict[str, int]]:
        """Delete this collection, its S3 thumbnail, and remove it from Elasticsearch.

        Defers S3 thumbnail cleanup and Elasticsearch deletion until after the
        transaction commits. If the transaction rolls back, cleanup is not performed.

        Args:
            using: Database alias (unused).
            keep_parents: Whether to keep parent objects (unused).

        Returns:
            A tuple of (number of objects deleted, dict of deletion counts by model).
        """
        collection_uuid = str(self.uuid)

        # Schedule ES deletion
        self.delete_from_elasticsearch()

        result = super().delete(using=using, keep_parents=keep_parents)

        # S3 cleanup deferred until after transaction commits
        def s3_cleanup() -> None:
            try:
                delete_collection_thumbnail(collection_uuid)
            except Exception as e:
                log.error("Failed to delete collection %s thumbnail from S3: %s", collection_uuid, e)

        transaction.on_commit(s3_cleanup)
        return result

    def get_tags(self) -> str:
        """Return a comma-separated string of this collection's tag names.

        Returns:
            Comma-separated human-readable list of tag names.
        """
        return ", ".join(self.tags.values_list("name", flat=True))

    def get_blob(self, position: int, direction: str, randomize: bool = False, tag_name: str | None = None) -> dict[str, str | None | int] | None:
        """Return metadata for a Blob in this collection by position or direction.

        Retrieves a Blob from the collection's contents, optionally filtered by
        tag. Can return a random Blob, or navigate forward/backward from a given
        position. Wraps around at the ends of the list.

        Args:
            position: Current index into the filtered list of Blobs.
            direction: Either "next" or "previous" for sequential navigation.
                Ignored if randomize=True.
            randomize: If True, return a random Blob instead of using position/direction.
            tag_name: Optional tag name to filter the collection's Blobs.

        Returns:
            A dict containing:
            - "url": Media URL path to the Blob file.
            - "content_type": MIME type of the Blob (if available).
            - "index": The position index of the returned Blob.
            Returns None if the CollectionObject has no associated Blob.
        """
        so = CollectionObject.objects.filter(
            collection=self
        ).select_related(
            "blob"
        ).select_related(
            "blob__user"
        )

        if tag_name:
            so = so.filter(blob__tags__name=tag_name)

        # Filter to only CollectionObjects that have a blob (not bookmarks)
        so = so.filter(blob__isnull=False)

        count = so.count()
        if count == 0:
            return None

        if randomize:
            position = randint(0, count - 1)
            collection_object = so[position]
        else:
            if direction == "next":
                position = 0 if position == count - 1 else position + 1
            elif direction == "previous":
                position = count - 1 if position == 0 else position - 1
            if not 0 <= position < count:
                position = 0
            collection_object = so[position]

        if collection_object.blob is None:
            return None

        blob_obj = collection_object.blob

        content_type = None
        try:
            content_type = blob_obj.get_elasticsearch_info()["content_type"]
        except Exception:
            log.warning("Can't get content type for uuid=%s", blob_obj.uuid)

        return {
            "url": f"{settings.MEDIA_URL}blobs/{blob_obj.url}",
            "content_type": content_type,
            "index": position
        }

    def get_object_list(self, limit: int = BLOB_COUNT_PER_PAGE, page_number: int = 1, random_order: bool = False, tag: str | None = None) -> dict[str, Any]:
        """Return a paginated list of objects in this collection.

        Retrieves the collection's contents (Blobs and Bookmarks) with optional
        tag filtering and random ordering. Returns pagination metadata along with
        the object list for rendering collection detail pages.

        Args:
            limit: Number of objects per page.
            page_number: Which page to return (1-indexed).
            random_order: If True, randomize the order of objects.
            tag: Optional tag name to filter the collection's Blobs.

        Returns:
            A dict containing:
            - "object_list": List of dicts, each with object properties (uuid,
              name, url, cover_url, etc.) plus any note from CollectionObject.
            - "paginator": Dict with pagination info (page_number, has_next,
              has_previous, next_page_number, previous_page_number, count).
        """
        object_list = []

        queryset = CollectionObject.objects.filter(
            collection=self
        ).select_related(
            "blob", "bookmark"
        ).prefetch_related(
            "blob__tags", "bookmark__tags"
        )

        if tag:
            queryset = queryset.filter(blob__tags__name=tag)

        if random_order:
            queryset = queryset.order_by("?")
        else:
            # Explicitly order by sort_order to ensure consistent ordering
            queryset = queryset.order_by("sort_order")

        paginator = Paginator(queryset, limit)
        page = paginator.page(page_number)

        for so_object in page.object_list:
            object_list.append({
                "note": so_object.note,
                **so_object.get_properties()
            })

        paginator_info = {
            "page_number": page_number,
            "has_next": page.has_next(),
            "has_previous": page.has_previous(),
            "next_page_number": page.next_page_number() if page.has_next() else None,
            "previous_page_number": page.previous_page_number() if page.has_previous() else None,
            "count": paginator.count
        }

        return {
            "object_list": object_list,
            "paginator": paginator_info
        }

    def get_recent_images(self, limit: int = 4) -> Any:
        """Return the most recent blob CollectionObjects for thumbnail use.

        Returns up to `limit` blob members of this collection (bookmarks
        excluded), ordered by creation date descending. Every blob has a
        `cover.jpg` generated by the per-blob thumbnail Lambda regardless
        of source type (image, video, PDF, text), so consumers can build
        previews without inspecting file extensions.

        Args:
            limit: Maximum number of objects to return.

        Returns:
            A lazy QuerySet of dicts, each containing "uuid" and "file"
            fields from the most recently created Blobs.
        """
        queryset = self.collectionobject_set.filter(
            blob__isnull=False,
        ).values(
            uuid=F("blob__uuid"),
            file=F("blob__file"),
        ).order_by(
            "-blob__created",
        )[:limit]
        return queryset

    def create_collection_thumbnail(self) -> None:
        """Trigger generation of a new cover thumbnail for this collection.

        Publishes an SNS message to the collection thumbnail creation topic,
        which triggers an AWS Lambda function to generate a fresh cover image
        based on the collection's current contents.
        """
        # Defer the SNS publish until the surrounding transaction commits so a
        # rollback (e.g. collection.views.create_blob wraps add_object in
        # transaction.atomic) doesn't trigger thumbnail generation for a
        # blob/membership that no longer exists. Outside an atomic block,
        # on_commit runs the callback immediately.
        uuid = str(self.uuid)
        transaction.on_commit(lambda: publish_create_collection_thumbnail(uuid))


class CollectionObject(SortOrderMixin):
    """Join/association between a Collection and its contents (Blob or Bookmark).

    This model is the through-table linking Collections to their Blob and Bookmark
    contents. Each CollectionObject represents one item in a collection and maintains
    a sort_order for custom ordering. A CollectionObject must reference exactly one
    of blob or bookmark (not both, not neither).

    Attributes:
        collection: The Collection this object belongs to.
        blob: Optional Blob in this collection.
        bookmark: Optional Bookmark in this collection.
        created: Timestamp when this object was added to the collection.
        sort_order: (inherited from SortOrderMixin) used for ordering items.
    """

    collection = models.ForeignKey("collection.Collection", null=True, on_delete=models.CASCADE)
    blob = models.ForeignKey("blob.Blob", null=True, on_delete=models.CASCADE)
    bookmark = models.ForeignKey("bookmark.Bookmark", null=True, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    field_name = "collection"

    class Meta:
        ordering = ("sort_order",)
        constraints = [
            # 1. Integrity Constraint: Ensure one AND ONLY one target is set (XOR logic)
            CheckConstraint(
                condition=(
                    Q(blob__isnull=False, bookmark__isnull=True) |
                    Q(blob__isnull=True, bookmark__isnull=False)
                ),
                name="collection_object_has_exactly_one_target"
            ),
            # 2. Uniqueness Constraint: Prevent duplicate Blobs in the same collection
            UniqueConstraint(
                fields=["collection", "blob"],
                condition=Q(blob__isnull=False),
                name="unique_collection_blob"
            ),
            # 3. Uniqueness Constraint: Prevent duplicate Bookmarks in the same collection
            UniqueConstraint(
                fields=["collection", "bookmark"],
                condition=Q(bookmark__isnull=False),
                name="unique_collection_bookmark"
            )
        ]

    def __str__(self) -> str:
        """Return string representation of this collection object.

        Returns:
            A string describing the collection and its linked object.
        """
        return f"SortOrder: {self.collection}, {self.blob}, {self.bookmark}"

    def get_object_type(self) -> str:
        """Return the type of object this CollectionObject references.

        Returns:
            Either "blob", "bookmark", or "unknown" depending on which foreign
            key is set.
        """
        if self.blob is not None:
            return "blob"
        if self.bookmark is not None:
            return "bookmark"
        return "unknown"

    def get_properties(self) -> dict[str, Any]:
        """Return a dict of properties for the linked Blob or Bookmark.

        Extracts relevant fields (uuid, name, url, cover URLs, etc.) from the
        linked object and formats them for display in collection views.

        Returns:
            A dict containing object metadata:
            - "so_id": This CollectionObject's ID.
            - "type": Object type ("blob" or "bookmark").
            - "id", "uuid", "name", "url": Standard object identifiers.
            - For Blobs: "filename", "sha1sum", "cover_url", "cover_url_large".
            - For Bookmarks: "favicon_url".

        Raises:
            ValueError: If neither blob nor bookmark is set.
        """
        if self.blob is not None:
            return {
                "so_id": self.id,
                "type": self.get_object_type(),
                "id": self.blob.id,
                "uuid": self.blob.uuid,
                "filename": self.blob.file.name,
                "name": re.sub("[\n\r]", "", self.blob.name) if self.blob.name else "",
                "url": reverse("blob:detail", kwargs={"uuid": self.blob.uuid}),
                "edit_url": reverse("blob:update", kwargs={"uuid": self.blob.uuid}),
                "sha1sum": self.blob.sha1sum,
                "cover_url": self.blob.cover_url_small,
                "cover_url_large": self.blob.get_cover_url(),
                "tags": [tag.name for tag in self.blob.tags.all()[:3]],
            }
        if self.bookmark is not None:
            return {
                "so_id": self.id,
                "type": self.get_object_type(),
                "id": self.bookmark.id,
                "uuid": self.bookmark.uuid,
                "name": self.bookmark.name,
                "url": self.bookmark.url,
                "edit_url": reverse("bookmark:update", kwargs={"uuid": self.bookmark.uuid}),
                "favicon_url": self.bookmark.get_favicon_img_tag(size=16),
                "tags": [tag.name for tag in self.bookmark.tags.all()[:3]],
            }
        raise ValueError(f"Unsupported object: {self}")


@receiver(pre_delete, sender=CollectionObject)
def remove_object(sender: type[CollectionObject], instance: CollectionObject, **kwargs: Any) -> None:
    """Signal handler to clean up a CollectionObject before deletion.

    This delegates to the instance's `handle_delete()` so that any extra
    teardown logic (e.g. removing sort orders, updating collection timestamps)
    runs.

    Args:
        sender: The model class (CollectionObject).
        instance: The CollectionObject instance being deleted.
        **kwargs: Additional signal metadata (unused).
    """
    instance.handle_delete()
