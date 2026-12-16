"""REST API serializers for the Bordercore application.

Defines Django REST Framework serializers for all core models, including
blobs, bookmarks, collections, feeds, music, tags, todos, and more.
"""

import hashlib
from pathlib import Path
from typing import Any

from rest_framework import serializers

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction

from accounts.models import User
from blob.document_revisions import (document_edit, parse_expected_revision,
                                     record_initial_revision)
from blob.models import ILLEGAL_FILENAMES, Blob
from bookmark.models import Bookmark
from collection.models import Collection
from drill.models import Question
from feed.models import Feed, FeedItem
from fitness.models import Exercise
from music.models import Album, Playlist, PlaylistItem, Song, SongSource
from node.models import Node
from quote.models import Quote
from reminder.models import Reminder
from tag.models import Tag, TagAlias
from todo.models import Todo


class AlbumSerializer(serializers.ModelSerializer):
    """Serializer for the Album model."""

    class Meta:
        model = Album
        fields = ["artist", "compilation", "note", "original_release_year",
                  "tags", "title", "year"]


class BlobFileField(serializers.RelatedField):
    """Related field that extracts just the filename from a blob's file path."""

    def to_representation(self, value: Any) -> str:
        """Return the filename component of the file path.

        Args:
            value: The file field value.

        Returns:
            The filename without directory components.
        """
        return Path(value.name).name


class BlobUploadField(serializers.FileField):
    """Accept uploaded bytes while retaining the API's filename-only response."""

    def to_representation(self, value: Any) -> str:
        return Path(value.name).name


class BlobMetaDataField(serializers.RelatedField):
    """Related field that serializes a MetaData instance as a name-value dict."""

    def to_representation(self, value: Any) -> dict[str, Any]:
        """Return a single-entry dict mapping the metadata name to its value.

        Args:
            value: The MetaData instance.

        Returns:
            Dict with one key-value pair from the metadata.
        """
        return {
            value.name: value.value
        }


class BlobTagsField(serializers.RelatedField):
    """Related field that serializes tags by name and accepts raw tag data."""

    def to_representation(self, value: Any) -> str:
        """Return the tag name.

        Args:
            value: The Tag instance.

        Returns:
            The tag's name string.
        """
        return value.name

    def to_internal_value(self, data: Any) -> Any:
        """Pass through raw tag data for processing during create/update.

        Args:
            data: The raw input data.

        Returns:
            The data unchanged.
        """
        return data


class BlobUserSerializer(serializers.ModelSerializer):
    """Minimal user serializer that exposes only the user ID."""

    class Meta:
        model = User
        fields = ["id"]


class RevisionedBlobSerializerMixin(serializers.ModelSerializer):
    """Require the editor's base revision even for partial or field-filtered writes."""

    def get_search_text(self, obj: Blob) -> str:
        from blob.document_rendering import document_text
        return document_text(obj)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is not None:
            try:
                attrs["expected_revision"] = parse_expected_revision(attrs.get("expected_revision"))
            except DjangoValidationError as exc:
                raise serializers.ValidationError({"expected_revision": exc.messages}) from exc
        else:
            attrs.pop("expected_revision", None)
        return super().validate(attrs)


class BlobSerializer(RevisionedBlobSerializerMixin):
    """Full serializer for the Blob model with dynamic field selection.

    Supports an optional ``fields`` query parameter to restrict which fields
    are returned in the response.
    """

    content = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    search_text = serializers.SerializerMethodField()
    expected_revision = serializers.JSONField(write_only=True, required=False)
    user = BlobUserSerializer(read_only=True, default=serializers.CurrentUserDefault())
    uuid = serializers.UUIDField(read_only=True)
    file = BlobUploadField(required=False, max_length=255)
    metadata = BlobMetaDataField(many=True, read_only=True)
    sha1sum = serializers.CharField(required=False)
    tags = BlobTagsField(queryset=Tag.objects.all(), many=True, required=False)

    class Meta:
        model = Blob
        fields = ["expected_revision", "search_text", "created", "content", "content_format", "revision", "date", "file", "id", "importance",
                  "is_note", "math_support", "metadata", "modified", "name",
                  "note", "sha1sum", "tags", "user", "uuid"]
        read_only_fields = ["revision"]
        # Drop the auto-generated UniqueTogetherValidator for the
        # (sha1sum, user) constraint. It forces sha1sum to be required on
        # write, which blocks creating notes (they have no file/sha1sum). The
        # database UniqueConstraint still enforces uniqueness for real hashes.
        validators: list = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize the serializer, optionally filtering fields.

        If the request includes a ``fields`` query parameter (comma-separated),
        only those fields are kept in the serializer output.

        Args:
            *args: Positional arguments passed to the parent.
            **kwargs: Keyword arguments passed to the parent.
        """
        super(BlobSerializer, self).__init__(*args, **kwargs)

        if "request" in self.context and self.context["request"].method in ("GET", "HEAD"):
            fields = self.context["request"].query_params.get("fields")
            if fields:
                fields = fields.split(",")
                # Drop any fields that are not specified in the `fields` argument.
                allowed = set(fields)
                existing = set(self.fields.keys())
                for field_name in existing - allowed:
                    self.fields.pop(field_name)

    def _tags_from_names(self, names: Any, user: Any) -> list[Tag]:
        """Resolve tag names to Tag instances, creating any that don't exist.

        Args:
            names: Iterable of tag name strings from the request.
            user: The user who owns the tags.

        Returns:
            List of Tag instances; blank names are skipped.
        """
        tags = []
        for name in names:
            name = str(name).strip()
            if name:
                tags.append(Tag.objects.get_or_create(name=name, user=user)[0])
        return tags

    def validate_file(self, value: UploadedFile) -> UploadedFile:
        if self.instance is not None:
            raise serializers.ValidationError(
                "File uploads are only supported when creating a blob."
            )
        if value.name in ILLEGAL_FILENAMES:
            raise serializers.ValidationError("This filename is reserved for blob cover images.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        if attrs.get("file") is not None and attrs.get("is_note"):
            raise serializers.ValidationError({"is_note": "A file upload cannot be a note."})
        return attrs

    def update(self, instance: Blob, validated_data: dict[str, Any]) -> Blob:
        """Update a blob, associating tags by name (creating them as needed).

        Args:
            instance: The blob being updated.
            validated_data: Validated data, with ``tags`` as a list of names.

        Returns:
            The updated Blob instance.
        """
        tags = validated_data.pop("tags", None)
        with document_edit(instance, expected_revision=validated_data.pop("expected_revision"),
                           author=self.context["request"].user, client="rest-api", schedule_index=False) as current:
            current = super().update(current, validated_data)
            if tags is not None:
                current.tags.set(self._tags_from_names(tags, current.user))
        transaction.on_commit(current.index_blob, robust=True)
        return current

    def create(self, validated_data: dict[str, Any]) -> Blob:
        """Create a blob owned by the requesting user, resolving tags by name.

        The ``user`` field is read-only, so it is taken from the request
        rather than the request body.

        Args:
            validated_data: Validated data, with ``tags`` as a list of names.

        Returns:
            The newly created Blob instance.
        """
        tags = validated_data.pop("tags", None)
        validated_data["user"] = self.context["request"].user
        with transaction.atomic():
            User.objects.select_for_update().get(pk=validated_data["user"].pk)
            uploaded_file = validated_data.get("file")
            if uploaded_file is not None:
                hasher = hashlib.sha1()
                for chunk in uploaded_file.chunks():
                    hasher.update(chunk)
                uploaded_file.seek(0)
                validated_data["sha1sum"] = hasher.hexdigest()
                # Check under the owner lock, before Model.save uploads to S3.
                # Other owners may store the same bytes without revealing them.
                if Blob.objects.filter(user=validated_data["user"], sha1sum=hasher.hexdigest()).exists():
                    raise serializers.ValidationError({"file": "This file already exists."})
            instance = super().create(validated_data)
            if uploaded_file is not None:
                # Multipart uploads carry no original filesystem timestamp.
                # Use creation time so API uploads meet the S3 metadata contract.
                instance.file_modified = int(instance.created.timestamp())
                instance.set_s3_metadata_file_modified()
            if tags is not None:
                instance.tags.set(self._tags_from_names(tags, instance.user))
            record_initial_revision(instance, author=instance.user, client="rest-api")
            transaction.on_commit(instance.index_blob, robust=True)
        return instance


class BlobSha1sumSerializer(RevisionedBlobSerializerMixin):
    """Blob serializer that uses sha1sum as the lookup field."""

    user = serializers.PrimaryKeyRelatedField(read_only=True)
    content = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    search_text = serializers.SerializerMethodField()
    expected_revision = serializers.JSONField(write_only=True, required=False)
    file = BlobFileField(read_only=True)
    metadata = BlobMetaDataField(many=True, read_only=True)
    tags = BlobTagsField(many=True, read_only=True)

    class Meta:
        model = Blob
        fields = ["expected_revision", "search_text", "created", "content", "content_format", "revision", "date", "file", "id", "importance",
                  "is_note", "math_support", "metadata", "modified",
                  "name", "note", "sha1sum", "tags", "user", "uuid"]
        read_only_fields = ["revision"]

    def update(self, instance: Blob, validated_data: dict[str, Any]) -> Blob:
        """Track edits through the alternate SHA-1 lookup route as well."""
        with document_edit(instance, expected_revision=validated_data.pop("expected_revision"),
                           author=self.context["request"].user, client="rest-api-sha1", schedule_index=False) as current:
            current = super().update(current, validated_data)
        transaction.on_commit(current.index_blob, robust=True)
        return current

    def create(self, validated_data: dict[str, Any]) -> Blob:
        validated_data["user"] = self.context["request"].user
        with transaction.atomic():
            User.objects.select_for_update().get(pk=validated_data["user"].pk)
            instance = super().create(validated_data)
            record_initial_revision(instance, author=self.context["request"].user, client="rest-api-sha1")
            transaction.on_commit(instance.index_blob, robust=True)
        return instance


class BookmarkSerializer(serializers.ModelSerializer):
    """Serializer for the Bookmark model."""

    user = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = Bookmark
        fields = ["daily", "importance", "is_pinned", "last_check",
                  "last_response_code", "note", "name", "url", "user", "uuid"]


class MobileBookmarkSerializer(serializers.ModelSerializer):
    """Serializer for mobile apps with denormalized tag and media data."""

    tags = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()
    favicon_url = serializers.SerializerMethodField()
    video_duration = serializers.SerializerMethodField()

    class Meta:
        model = Bookmark
        fields = ["uuid", "name", "url", "note", "created", "last_response_code",
                  "importance", "is_pinned", "tags", "thumbnail_url", "favicon_url",
                  "video_duration"]

    def get_tags(self, obj: Bookmark) -> list[str]:
        """Return the bookmark's tag names as a list.

        Args:
            obj: The Bookmark instance.

        Returns:
            List of tag name strings.
        """
        prefetched = getattr(obj, "_prefetched_objects_cache", {})
        if "tags" in prefetched:
            return [tag.name for tag in prefetched["tags"]]
        return [tag.name for tag in obj.tags.all()]

    def get_thumbnail_url(self, obj: Bookmark) -> str:
        """Return the bookmark's thumbnail URL, or empty string if absent.

        Args:
            obj: The Bookmark instance.

        Returns:
            Thumbnail URL string.
        """
        return obj.thumbnail_url or ""

    def get_favicon_url(self, obj: Bookmark) -> str:
        """Return the favicon URL for the bookmark's domain.

        Args:
            obj: The Bookmark instance.

        Returns:
            Favicon URL string.
        """
        return Bookmark.get_favicon_url_static(obj.url) or ""

    def get_video_duration(self, obj: Bookmark) -> str | None:
        """Return the video duration if the bookmark links to a video.

        Args:
            obj: The Bookmark instance.

        Returns:
            Duration string, or None.
        """
        return obj.video_duration


class PinnedTagSerializer(serializers.ModelSerializer):
    """Serializer for pinned tags with bookmark counts."""

    bookmark_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Tag
        fields = ["name", "bookmark_count"]


class FitnessExerciseSerializer(serializers.ModelSerializer):
    last_active = serializers.DateTimeField(required=False, allow_null=True)
    muscle_group = serializers.SerializerMethodField()
    schedule = serializers.SerializerMethodField()
    schedule_days = serializers.SerializerMethodField()
    frequency = serializers.SerializerMethodField()
    delta_days = serializers.SerializerMethodField()
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = Exercise
        fields = [
            "uuid",
            "name",
            "muscle_group",
            "last_active",
            "delta_days",
            "overdue",
            "schedule",
            "schedule_days",
            "frequency",
        ]

    def get_muscle_group(self, obj: Exercise) -> str:
        muscle = obj.muscle.first()
        if not muscle:
            return ""
        return str(muscle.muscle_group)

    def get_schedule_days(self, obj: Exercise) -> str:
        return str(getattr(obj, "schedule_days", ""))

    def get_schedule(self, obj: Exercise) -> list[bool]:
        schedule = getattr(obj, "schedule", None)
        if not schedule:
            return []
        return [bool(day) for day in schedule[:7]]

    def get_frequency(self, obj: Exercise) -> str:
        frequency = getattr(obj, "frequency", None)
        if not frequency:
            return ""
        days = getattr(frequency, "days", 0)
        if days <= 0:
            return ""
        return f"{days} day{'s' if days != 1 else ''}"

    def get_delta_days(self, obj: Exercise) -> int | None:
        return getattr(obj, "delta_days", None)

    def get_overdue(self, obj: Exercise) -> int:
        return int(getattr(obj, "overdue", 0))


class TagSerializer(serializers.ModelSerializer):
    """Serializer for the Tag model."""

    class Meta:
        model = Tag
        fields = ["id", "is_meta", "name", "url", "user"]

    def update(self, instance: Tag, validated_data: dict[str, Any]) -> Tag:
        for name, value in validated_data.items():
            setattr(instance, name, value)
        try:
            instance.save(update_fields=list(validated_data), revision_author=self.context["request"].user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"detail": exc.messages}) from exc
        return instance


class CollectionSerializer(serializers.ModelSerializer):
    """Serializer for the Collection model with nested tags."""

    tags = TagSerializer(many=True, required=False)

    class Meta:
        model = Collection
        fields = ["description", "is_favorite", "name", "tags"]


class FeedSerializer(serializers.ModelSerializer):
    """Serializer for the Feed model."""

    class Meta:
        model = Feed
        fields = ["homepage", "last_check", "last_response_code", "name", "url"]


class FeedItemSerializer(serializers.ModelSerializer):
    """Serializer for the FeedItem model with a nested feed."""

    feed = FeedSerializer()

    class Meta:
        model = FeedItem
        fields = ["feed", "title", "url"]


class NodeSerializer(serializers.ModelSerializer):
    """Serializer for the Node model."""

    user = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = Node
        fields = ["name", "note", "is_pinned", "user"]


class QuestionSerializer(serializers.ModelSerializer):
    """Serializer for the spaced-repetition Question model."""

    class Meta:
        model = Question
        fields = ["answer", "interval", "last_reviewed",
                  "question", "tags", "times_failed", "user"]


class QuoteSerializer(serializers.ModelSerializer):
    """Serializer for the Quote model."""

    class Meta:
        model = Quote
        fields = ["quote", "source", "user"]


class SongSerializer(serializers.ModelSerializer):
    """Serializer for the Song model."""

    class Meta:
        model = Song
        fields = ["album", "artist", "last_time_played", "length", "note",
                  "original_album", "original_year", "source", "tags",
                  "times_played", "title", "track", "uuid", "year"]


class SongSourceSerializer(serializers.ModelSerializer):
    """Serializer for the SongSource model."""

    class Meta:
        model = SongSource
        fields = ["description", "name"]


class PlaylistSerializer(serializers.ModelSerializer):
    """Serializer for the Playlist model."""

    class Meta:
        model = Playlist
        fields = ["uuid", "name", "note", "size", "parameters", "type"]


class PlaylistItemSerializer(serializers.ModelSerializer):
    """Serializer for the PlaylistItem model."""

    class Meta:
        model = PlaylistItem
        fields = ["uuid", "playlist", "song"]


class TagAliasSerializer(serializers.ModelSerializer):
    """Serializer for the TagAlias model with a nested tag."""

    tag = TagSerializer()

    class Meta:
        model = TagAlias
        fields = ["uuid", "name", "tag", "user"]


class TodoSerializer(serializers.ModelSerializer):
    """Serializer for the Todo model with tag creation on write."""

    user = serializers.HiddenField(default=serializers.CurrentUserDefault())
    tags = BlobTagsField(queryset=Tag.objects.all(), many=True, required=False)
    due_date = serializers.DateTimeField(required=False, allow_null=True, input_formats=["%Y-%m-%d"])

    class Meta:
        model = Todo
        fields = ["due_date", "id", "note", "tags", "name", "priority", "url", "user", "uuid"]

    def create(self, validated_data: dict[str, Any]) -> Todo:
        """Create a new Todo, associating tags by name (creating if needed).

        Args:
            validated_data: Validated serializer data including optional tags.

        Returns:
            The newly created Todo instance.
        """
        tags = validated_data.pop("tags", None)

        # We need to save the task first before adding the m2m
        #  tags field, so don't index in Elasticsearch just yet.
        instance = Todo(**validated_data)
        instance.save(index_es=False)

        if tags:
            instance.tags.set(
                [
                    Tag.objects.get_or_create(name=x, user=self.context["request"].user)[0]
                    for x in
                    tags[0].split(",")
                    if x != ""
                ]
            )

        # Save the task again with any tags and index in Elasticsearch
        instance.save()
        return instance

    def update(self, instance: Todo, validated_data: dict[str, Any]) -> Todo:
        """Update an existing Todo and reassign its tags.

        Args:
            instance: The existing Todo instance to update.
            validated_data: Validated serializer data.

        Returns:
            The updated Todo instance.
        """
        tags = validated_data.pop("tags", None)

        instance.name = validated_data.get("name", instance.name)
        instance.note = validated_data.get("note", instance.note)
        instance.priority = validated_data.get("priority", instance.priority)
        instance.url = validated_data.get("url", instance.url)
        instance.due_date = validated_data.get("due_date", instance.due_date)

        if tags:
            instance.tags.set(
                [
                    Tag.objects.get_or_create(name=x, user=instance.user)[0]
                    for x in
                    tags[0].split(",")
                    if x != ""
                ]
            )
        instance.save()
        return instance


class ReminderSerializer(serializers.ModelSerializer):
    """Serialize reminder objects for mobile reminder list/detail views."""

    schedule_description = serializers.SerializerMethodField()

    class Meta:
        model = Reminder
        fields = [
            "uuid",
            "name",
            "note",
            "is_active",
            "ios_notification",
            "schedule_type",
            "schedule_description",
            "next_trigger_at",
            "created",
        ]

    def get_schedule_description(self, obj: Reminder) -> str:
        """Return a human-readable schedule description.

        Args:
            obj: Reminder instance being serialized.

        Returns:
            Human-readable schedule text.
        """
        return obj.get_schedule_description()
