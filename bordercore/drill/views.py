"""Views for the drill application.

This module contains views for managing questions, study sessions,
and tag-related operations in the drill/flashcard system.
"""
from __future__ import annotations

import json
import logging
import random
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import unquote, urlparse

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from django import urls
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Count, F, Q
from django.db.models.query import QuerySet as QuerySetType
from django.forms import BaseModelForm
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic.detail import DetailView
from django.views.generic.edit import CreateView, DeleteView, UpdateView
from django.views.generic.list import ListView

from accounts.models import DrillTag
from blob.models import Blob
from bookmark.models import Bookmark
from drill.forms import QuestionForm
from drill.services import rephrase_question
from lib.decorators import validate_post_data
from lib.mixins import (FormRequestMixin, UserScopedQuerysetMixin,
                        get_user_object_or_404)
from lib.util import parse_title_from_url
from tag.models import Tag

from .models import VALID_RESPONSES, Question

log = logging.getLogger(f"bordercore.{__name__}")


def _humanize_ago(dt: datetime) -> str:
    """Humanize a past datetime as ``"5s"``/``"3m"``/``"2h"``/``"1d"``."""
    delta = timezone.now() - dt
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


PIP_DANGER_DAYS = 295
PIP_WARN_DAYS = 280


class DrillListView(LoginRequiredMixin, ListView):
    """View for displaying the drill question list page.

    Shows tags with their question counts, last reviewed dates, progress information,
    and study session progress.
    """

    template_name = "drill/drill_list.html"
    queryset = Question.objects.none()

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Get context data for the drill list view.

        Args:
            **kwargs: Additional keyword arguments.

        Returns:
            Context dictionary containing:
                - title: Page title
                - payload: Unified data dict for the React overview page
        """
        context = super().get_context_data(**kwargs)
        user = cast(User, self.request.user)
        qs = Question.objects

        local_today = timezone.localdate()
        today_start = timezone.make_aware(
            datetime.combine(local_today, datetime.min.time()),
            timezone.get_current_timezone(),
        )
        now = timezone.now()
        week_start = now - timedelta(days=7)

        # Every question count the page needs, in one aggregate. These were
        # four separate COUNTs over the same rows, and on a non-local database
        # the round trips cost far more than the scan. The totals are also
        # handed to the progress methods below, which would otherwise re-run
        # two of them.
        due = Q(interval__lte=now - F("last_reviewed")) | Q(last_reviewed__isnull=True)  # type: ignore[operator]
        totals = qs.filter(user=user).aggregate(
            all_total=Count("id"),
            favorites_total=Count("id", filter=Q(is_favorite=True)),
            favorites_remaining=Count("id", filter=Q(is_favorite=True) & due),
            recent_week=Count("id", filter=Q(created__gte=week_start)),
        )
        all_total = totals["all_total"]
        favorites_total = totals["favorites_total"]
        favorites_remaining = totals["favorites_remaining"]
        recent_week = totals["recent_week"]

        total_progress = qs.total_tag_progress(user, total=all_total)
        favorites_progress = qs.favorite_questions_progress(user, total=favorites_total)
        needs_review = total_progress["count"]

        reviewed_today, reviewed_week = qs.reviewed_counts(user, today_start, week_start)

        intervals = list(user.userprofile.drill_intervals or [])
        tags_needing, pinned_rows, muted_rows = qs.overview_tag_sections(user)
        today = local_today
        for r in tags_needing:
            last_dt = r.pop("last_reviewed_dt", None)
            r["overdueDays"] = (today - last_dt.date()).days if last_dt else None
            r["pip"] = (
                "danger" if (r["overdueDays"] or 0) > PIP_DANGER_DAYS
                else "warm" if (r["overdueDays"] or 0) > PIP_WARN_DAYS
                else "cool"
            )

        for r in pinned_rows:
            r.pop("last_reviewed_dt", None)
        for r in muted_rows:
            r.pop("last_reviewed_dt", None)

        featured_raw = qs.get_random_tag(user)
        featured: dict[str, Any] | None = None
        if featured_raw:
            featured = dict(featured_raw)
            featured.pop("last_reviewed_dt", None)
            featured["histo"] = qs.featured_tag_histogram(str(featured["name"]), user, weeks=12)

        next_due = qs.next_due_in(user)
        session = self.request.session.get("drill_study_session")
        session_payload = None
        if session:
            idx = Question.get_study_session_progress(self.request.session)
            session_payload = {
                "type": session.get("type"),
                "tag": session.get("tag"),
                "list": session.get("list", []),
                "current": session.get("current"),
                "completed": idx,
                "total": len(session.get("list", [])),
                "scopeLabel": session.get("type", "all"),
                "nextIn": next_due,
            }

        page_title = "Drill"
        # A node card can open the existing study dialog with an owned tag.
        # This only supplies form defaults; starting a session remains explicit.
        requested_tag = self.request.GET.get("study_tag")
        initial_study_tag = (
            Tag.objects.filter(user=user, name=requested_tag).values_list("name", flat=True).first()
            if requested_tag else None
        )
        payload = {
            "title": page_title,
            "initialStudyTag": initial_study_tag,
            "urls": {
                "drillList": reverse("drill:list"),
                "drillAdd": reverse("drill:add"),
                "startStudySession": reverse("drill:start_study_session"),
                "resume": reverse("drill:resume"),
                "getPinnedTags": reverse("drill:get_pinned_tags"),
                "pinTag": reverse("drill:pin_tag"),
                "unpinTag": reverse("drill:unpin_tag"),
                "sortPinnedTags": reverse("drill:sort_pinned_tags"),
                "getMutedTags": reverse("drill:get_muted_tags"),
                "muteTag": reverse("drill:mute_tag"),
                "unmuteTag": reverse("drill:unmute_tag"),
                "tagSearch": reverse("tag:search"),
                "featuredTagInfo": reverse("drill:featured_tag_info"),
            },
            "session": session_payload,
            "studyScope": [
                {"key": "all",       "label": "all questions", "count": all_total},
                {"key": "review",    "label": "needs review",  "count": needs_review},
                {"key": "favorites", "label": "favorites",     "count": favorites_total},
                {"key": "recent",    "label": "recent · 7d", "count": recent_week},
                {"key": "random",    "label": "random · 10",   "count": 10},
                {"key": "keyword",   "label": "keyword search","count": None},
            ],
            "intervals": intervals,
            "responsesByKind": qs.responses_by_kind(user),
            "totalProgress": {
                "pct": int(round(total_progress["percentage"])),
                "remaining": needs_review,
                "total": all_total,
                "reviewedToday": reviewed_today,
                "reviewedWeek": reviewed_week,
            },
            "favoritesProgress": {
                "pct": int(round(favorites_progress["percentage"])),
                "remaining": favorites_remaining,
                "total": favorites_total,
                "reviewedToday": reviewed_today,
                "reviewedWeek": reviewed_week,
            },
            "schedule": qs.schedule(user, span_days=3),
            "tagsNeedingReview": tags_needing,
            "pinned": pinned_rows,
            "muted": muted_rows,
            "featured": featured,
            "streak": qs.study_streak(user),
            "nextDue": next_due,
            "activity28d": qs.activity_heatmap(user, days=28),
            "recentResponses": [
                {
                    "question": r["question"],
                    "response": r["response"],
                    "ago": _humanize_ago(r["date"]),
                }
                for r in qs.recent_responses(user, n=5)
            ],
        }
        return {
            **context,
            "title": page_title,
            "payload": payload,
        }


class QuestionCreateView(LoginRequiredMixin, FormRequestMixin, CreateView):
    """View for creating a new question.

    Handles the creation of new drill questions, including saving tags
    and indexing the question in Elasticsearch.
    """

    template_name = "drill/question_edit.html"
    form_class = QuestionForm

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Get context data for the question creation form.

        Args:
            **kwargs: Additional keyword arguments.

        Returns:
            Context dictionary containing:
                - action: "New" to indicate creation mode
                - title: Page title
                - tags: Pre-populated tags if provided in initial data
                - recent_tags: List of most recently used tags
        """
        context = super().get_context_data(**kwargs)

        context["action"] = "New"
        context["title"] = "Drill :: New Question"

        # If we're adding a question with an initial tag value,
        # pre-populate the form with this tag.
        tags_value = context["form"]["tags"].value()
        if tags_value:
            context["tags"] = tags_value.split(",")
        else:
            context["tags"] = []

        # Get a list of the most recently used tags
        context["recent_tags"] = Question.objects.recent_tags(cast(User, self.request.user))[:10]

        return context

    def form_valid(self, form: BaseModelForm) -> HttpResponseRedirect:
        """Handle a valid form submission.

        Saves the question, associates it with the current user, saves tags,
        indexes the question in Elasticsearch, and handles related objects.

        Args:
            form: The validated question form.

        Returns:
            Redirect to the success URL with a success message.
        """
        obj = form.save(commit=False)
        obj.user = self.request.user
        obj.save()

        # Save the tags
        form.save_m2m()

        # Index the question and answer in Elasticsearch
        obj.index_question()

        handle_related_objects(obj, self.request)

        review_url = urls.reverse("drill:detail", kwargs={"uuid": obj.uuid})
        messages.add_message(
            self.request,
            messages.INFO, f"Question created. <a href='{review_url}'>Review it here</a>",
            extra_tags="noAutoHide"
        )
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self) -> str:
        """Get the URL to redirect to after successful form submission.

        Returns:
            URL for the question creation page.
        """
        return reverse("drill:add")


class QuestionDeleteView(LoginRequiredMixin, UserScopedQuerysetMixin, DeleteView):
    """View for deleting a question.

    Allows users to delete their own questions. Filters questions to
    only show those owned by the logged-in user.
    """

    model = Question
    slug_field = "uuid"
    slug_url_kwarg = "uuid"
    success_url = reverse_lazy("drill:add")

    def form_valid(self, form: BaseModelForm) -> HttpResponse:
        """Handle a valid deletion form submission.

        Args:
            form: The validated deletion form.

        Returns:
            Redirect to the success URL with a success message.
        """
        messages.add_message(
            self.request,
            messages.INFO,
            "Question deleted"
        )
        return super().form_valid(form)


def handle_related_objects(question: Question, request: HttpRequest) -> None:
    """Handle adding related objects to a question.

    Parses related object information from the request POST data and
    associates them with the question.

    Args:
        question: The Question instance to add related objects to.
        request: The HTTP request containing related object data in POST.
    """
    info = request.POST.get("related-objects", None)

    if not info:
        return

    try:
        related_objects = json.loads(info)
    except json.JSONDecodeError:
        log.warning("Invalid JSON in related-objects field")
        return

    for object_info in related_objects:
        object_uuid = object_info.get("uuid") if isinstance(object_info, dict) else None
        if object_uuid:
            question.add_related_object(object_uuid)


class QuestionDetailView(LoginRequiredMixin, UserScopedQuerysetMixin, DetailView):
    """View for displaying a question detail page.

    Shows a single question with its tags, progress information, intervals,
    and study session context.
    """

    model = Question
    slug_field = "uuid"
    slug_url_kwarg = "uuid"
    template_name = "drill/question.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Get context data for the question detail view.

        Args:
            **kwargs: Additional keyword arguments.

        Returns:
            Context dictionary containing:
                - tag_info: Progress information for all tags
                - question: The question object
                - title: Page title
                - tag_list: Comma-separated list of tag names
                - study_session_progress: Current study session progress
                - last_response: The last response recorded for this question
                - intervals: Question intervals with full data (description, days, interval_index)
                - reverse_question: Whether to show the question in reverse
                - sql_db: SQL database information if applicable
                - JSON versions of the above for React
        """
        context = super().get_context_data(**kwargs)

        tags = list(self.object.tags.all())
        tag_info = self.object.get_all_tags_progress()
        last_response = self.object.get_last_response()

        raw_intervals = self.object.get_intervals(description_only=False)
        intervals: dict[str, dict[str, Any]] = {}
        for key, value in raw_intervals.items():
            intervals[key] = {
                "description": value["description"],
                "days": value["interval"].days,
                "interval_index": value["interval_index"],
            }

        reverse_question = self.object.is_reversible and random.choice([True, False])
        sql_db = self.object.sql_db
        study_session = self.request.session.get("drill_study_session", None)
        study_session_progress = Question.get_study_session_progress(self.request.session)

        # Build question JSON for React
        question_json = {
            "uuid": str(self.object.uuid),
            "question": self.object.question,
            "answer": self.object.answer,
            "lastReviewed": (
                self.object.last_reviewed.strftime("%B %d, %Y")
                if self.object.last_reviewed else None
            ),
            "interval": self.object.interval.days,
            "intervalIndex": self.object.interval_index,
            "intervalCount": len(cast(User, self.request.user).userprofile.drill_intervals or []),
            "timesFailed": self.object.times_failed,
            "created": self.object.created.strftime("%B %d, %Y"),
            "needsReview": self.object.needs_review,
            "isFavorite": self.object.is_favorite,
            "isDisabled": self.object.is_disabled,
            "isReversible": self.object.is_reversible,
            "tags": [{"name": tag.name} for tag in tags],
        }

        # Build SQL db JSON if present
        sql_db_json = None
        if sql_db:
            sql_db_json = {"blob": {"uuid": str(sql_db.blob.uuid)}}

        return {
            **context,
            "tag_info": tag_info,
            "question": self.object,
            "title": "Drill :: Question Detail",
            "tag_list": ", ".join([x.name for x in tags]),
            "study_session_progress": study_session_progress,
            "last_response": last_response,
            "intervals": intervals,
            "reverse_question": reverse_question,
            "sql_db": sql_db,
            # JSON versions for React
            "question_json": json.dumps(question_json),
            "tag_info_json": json.dumps(tag_info),
            "intervals_json": json.dumps(intervals),
            "study_session_json": json.dumps(study_session) if study_session else "null",
            "sql_db_json": json.dumps(sql_db_json) if sql_db_json else "null",
        }


class QuestionUpdateView(LoginRequiredMixin, UserScopedQuerysetMixin, FormRequestMixin, UpdateView):
    """View for updating an existing question.

    Handles editing of drill questions, including updating tags
    and re-indexing the question in Elasticsearch.
    """

    model = Question
    slug_field = "uuid"
    slug_url_kwarg = "uuid"

    form_class = QuestionForm
    template_name = "drill/question_edit.html"

    def get_queryset(self) -> QuerySetType[Question]:
        """Limit updates to the current user's questions.

        Returns:
            QuerySet of Question objects for this user.
        """
        return super().get_queryset().prefetch_related("tags")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        """Get context data for the question edit form.

        Args:
            **kwargs: Additional keyword arguments.

        Returns:
            Context dictionary containing:
                - action: "Edit" to indicate edit mode
                - title: Page title
                - tags: List of current tag names
                - recent_tags: List of most recently used tags
        """
        context = super().get_context_data(**kwargs)
        context["action"] = "Edit"
        context["title"] = "Drill :: Edit Question"
        context["tags"] = [x.name for x in self.object.tags.all()]

        # Get a list of the most recently used tags
        context["recent_tags"] = Question.objects.recent_tags(cast(User, self.request.user))[:10]

        return context

    def form_valid(self, form: BaseModelForm) -> HttpResponseRedirect:
        """Handle a valid form submission.

        Updates the question, saves tags, and re-indexes the question
        in Elasticsearch.

        Args:
            form: The validated question form.

        Returns:
            HTTP redirect to the success URL.
        """
        # 'tags' is in QuestionForm.Meta.fields, so form.save() persists the
        # tag m2m via save_m2m() (mirroring QuestionCreateView).
        self.object = form.save()
        question = self.object

        # Index the question and answer in Elasticsearch
        question.index_question()

        review_url = urls.reverse("drill:detail", kwargs={"uuid": question.uuid})
        messages.add_message(
            self.request,
            messages.INFO,
            f"Question edited. <a href='{review_url}'>Review it here</a>",
            extra_tags="noAutoHide"
        )

        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self) -> str:
        """Get the URL to redirect to after successful form submission.

        Returns the return_url from POST if provided, otherwise redirects
        to the drill list page.

        Returns:
            URL to redirect to after successful update.
        """
        return_url = self.request.POST.get("return_url", "")
        if return_url and url_has_allowed_host_and_scheme(
            return_url,
            allowed_hosts={self.request.get_host()},
        ):
            return return_url
        return reverse("drill:list")


def _get_next_question_url(request: HttpRequest) -> str:
    """Advance the study session and return the URL for the next question.

    Args:
        request: The HTTP request containing the study session data.

    Returns:
        URL string for the next question detail page,
            or for the drill list if the session is complete.
    """
    if "drill_study_session" in request.session:
        request.session.modified = True

        current_index = request.session["drill_study_session"]["list"].index(request.session["drill_study_session"]["current"])
        if current_index + 1 == len(request.session["drill_study_session"]["list"]):
            messages.add_message(request, messages.INFO, "Study session over.")
            request.session.pop("drill_study_session")
            return reverse("drill:list")
        next_index = current_index + 1
        next_question = request.session["drill_study_session"]["list"][next_index]
        request.session["drill_study_session"]["current"] = next_question
        return reverse("drill:detail", kwargs={"uuid": next_question})

    return reverse("drill:list")


@login_required
def get_next_question(request: HttpRequest) -> HttpResponseRedirect:
    """Get the next question in the current study session.

    Advances to the next question in the study session. If the session
    is complete, clears it and redirects to the drill list.

    Args:
        request: The HTTP request containing the study session data.

    Returns:
        Redirect to the next question detail page,
            or to the drill list if the session is complete.
    """
    return HttpResponseRedirect(_get_next_question_url(request))


@login_required
def get_current_question(request: HttpRequest) -> HttpResponseRedirect:
    """Get the current question in the study session.

    Redirects to the detail page of the current question in the active
    study session.

    Args:
        request: The HTTP request containing the study session data.

        Returns:
            Redirect to the current question detail page,
                or to the drill list if no session is active.
    """
    if "drill_study_session" in request.session:
        current_question = request.session["drill_study_session"]["current"]
        return redirect("drill:detail", uuid=current_question)
    return redirect("drill:list")


@login_required
def start_study_session(request: HttpRequest) -> HttpResponseRedirect:
    """Start a new study session.

    Initializes a study session based on the study method and filters
    provided in the request GET parameters.

    Args:
        request: The HTTP request containing study session parameters:
            - study_method: The method to use for selecting questions
            - filter: Filter type (default: "review")
            - count: Number of questions to include (optional)
            - interval: Interval filter (optional)
            - keyword: Keyword filter (optional)
            - tags: Tag filter (optional)

        Returns:
            Redirect to the first question in the session,
                or to the drill list with a warning if no questions are found.
    """
    study_method = request.GET.get("study_method")
    if not study_method:
        messages.add_message(request, messages.WARNING, "Study method is required")
        return redirect("drill:list")

    study_params = {k: v for k, v in request.GET.items() if k in ["count", "interval", "keyword", "tags"]}

    # count/interval are coerced to int downstream; reject non-numeric input
    # with a warning redirect rather than letting it surface as a 500.
    for numeric_param in ("count", "interval"):
        raw_value = request.GET.get(numeric_param)
        if raw_value is not None:
            try:
                int(raw_value)
            except ValueError:
                messages.add_message(request, messages.WARNING, f"Invalid {numeric_param}: must be a number")
                return redirect("drill:list")

    user = cast(User, request.user)
    first_question = Question.start_study_session(
        user,
        request.session,
        study_method,
        request.GET.get("filter", "review"),
        study_params
    )

    if first_question:
        # An explicit tag drill includes muted tags (which are otherwise hidden
        # from general sessions); warn the user so the inclusion isn't a surprise.
        if study_method == "tag":
            selected = [t.strip() for t in str(study_params.get("tags", "")).split(",") if t.strip()]
            muted = set(user.userprofile.drill_tags_muted.values_list("name", flat=True))
            muted_selected = [t for t in selected if t in muted]
            if muted_selected:
                messages.add_message(
                    request,
                    messages.WARNING,
                    f"Heads up: {', '.join(muted_selected)} "
                    f"{'is' if len(muted_selected) == 1 else 'are'} muted "
                    "(hidden from general sessions) — drilling explicitly.",
                    extra_tags="noAutoHide",
                )
        return redirect("drill:detail", uuid=first_question)

    messages.add_message(
        request,
        messages.WARNING, "No questions found to study"
    )
    return redirect("drill:list")


@api_view(["POST"])
def record_response(request: HttpRequest, uuid: str, response_type: str) -> Response:
    """Record a user's response to a question.

    Records the user's response (e.g., correct/incorrect) and returns
    the URL for the next question in the study session.

    Args:
        request: The HTTP request.
        uuid: The UUID of the question being answered.
        response_type: The response value to record.

    Returns:
        JSON response with the redirect URL for the next question.
    """
    if response_type not in VALID_RESPONSES:
        return Response(
            {"detail": f"Invalid response: {response_type}"},
            status=400,
        )

    user = cast(User, request.user)
    question = get_user_object_or_404(user, Question, uuid=uuid)
    question.record_response(response_type)

    redirect_url = _get_next_question_url(request)
    return Response({"redirect_url": redirect_url})


@api_view(["POST"])
def rephrase(request: HttpRequest, uuid: str) -> Response:
    """Return an AI-rephrased variant of a question.

    For questions with ``allow_data_variation=False`` the response only
    contains a reworded question. For data-variable questions the response
    also contains a newly generated matching answer. The result is
    ephemeral; nothing is persisted.

    Args:
        request: The HTTP request.
        uuid: The UUID of the question to rephrase.

    Returns:
        JSON ``{"question": str, "answer": str | null}``. ``answer`` is
        null when only phrasing was changed and the stored answer is still
        valid. Returns 502 if the LLM call or parse fails.
    """
    user = cast(User, request.user)
    question = get_user_object_or_404(user, Question, uuid=uuid)

    try:
        result = rephrase_question(question)
    except Exception as exc:  # noqa: BLE001 — surface any LLM failure as 502
        log.warning("Rephrase failed for question %s: %s", uuid, exc)
        return Response(
            {"detail": "Rephrase service unavailable. Try again."},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    return Response(result)


@api_view(["GET"])
def get_pinned_tags(request: HttpRequest) -> Response:
    """Get a list of pinned tags for the current user.

    Args:
        request: The HTTP request.

    Returns:
        JSON response containing:
            - status: "OK"
            - tag_list: List of pinned tags
    """
    user = cast(User, request.user)
    tags = Question.objects.get_pinned_tags(user)

    response = {
        "tag_list": tags
    }

    return Response(response)


@api_view(["GET"])
def get_muted_tags(request: HttpRequest) -> Response:
    """Get a list of muted tags for the current user.

    Args:
        request: The HTTP request.

    Returns:
        JSON response containing:
            - tag_list: List of muted tags (hidden from general sessions,
              drillable when explicitly chosen)
    """
    user = cast(User, request.user)
    tags = Question.objects.get_muted_tags(user)

    response = {
        "tag_list": tags
    }

    return Response(response)


@api_view(["POST"])
@validate_post_data("tag")
def pin_tag(request: HttpRequest) -> Response:
    """Pin a tag for the current user.

    Creates a DrillTag association to pin a tag. Returns an error if
    the tag is already pinned.

    Args:
        request: The HTTP request containing:
            - tag: The name of the tag to pin

    Returns:
        JSON response containing:
            - status: "OK" on success, "ERROR" on failure
            - message: Error message if status is "ERROR"
    """
    tag_name = request.POST["tag"]

    user = cast(User, request.user)
    if DrillTag.objects.filter(userprofile=user.userprofile, tag__name=tag_name).exists():

        return Response(
            {
                "detail": "Duplicate: that tag is already pinned."
            },
            status=400
        )

    else:

        tag = get_user_object_or_404(user, Tag, name=tag_name)
        so = DrillTag(userprofile=user.userprofile, tag=tag)
        so.save()

        return Response(status=status.HTTP_201_CREATED)


@api_view(["POST"])
@validate_post_data("tag")
def unpin_tag(request: HttpRequest) -> Response:
    """Unpin a tag for the current user.

    Removes the DrillTag association to unpin a tag. Returns an error
    if the tag is not currently pinned.

    Args:
        request: The HTTP request containing:
            - tag: The name of the tag to unpin

    Returns:
        JSON response containing:
            - status: "OK" on success, "ERROR" on failure
            - message: Error message if status is "ERROR"
    """
    tag_name = request.POST["tag"]

    user = cast(User, request.user)
    if not DrillTag.objects.filter(userprofile=user.userprofile, tag__name=tag_name).exists():

        return Response(
            {
                "detail": "That tag is not pinned."
            },
            status=400
        )

    else:

        so = get_object_or_404(DrillTag, userprofile=user.userprofile, tag__name=tag_name)
        so.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@validate_post_data("tag_name", "new_position")
def sort_pinned_tags(request: HttpRequest) -> Response:
    """Reorder a pinned tag to a new position.

    Moves a pinned tag to a new position in the sorted list of pinned tags.

    Args:
        request: The HTTP request containing:
            - tag_name: The name of the tag to reorder
            - new_position: The new position index for the tag

    Returns:
        JSON response with operation status.
    """

    tag_name = request.POST["tag_name"]
    try:
        new_position = int(request.POST["new_position"])
    except ValueError:
        return Response({"detail": "new_position must be an integer"}, status=400)

    user = cast(User, request.user)
    so = get_object_or_404(DrillTag, tag__name=tag_name, userprofile=user.userprofile)
    try:
        DrillTag.reorder(so, new_position)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)

    return Response()


@api_view(["POST"])
@validate_post_data("tag")
def mute_tag(request: HttpRequest) -> Response:
    """Mute a tag for the current user.

    Adds the tag to the user's muted set, hiding its questions from general
    study sessions while leaving them drillable when the tag is chosen
    explicitly. Returns an error if the tag is already muted.

    Args:
        request: The HTTP request containing:
            - tag: The name of the tag to mute

    Returns:
        JSON response with operation status.
    """
    tag_name = request.POST["tag"]

    user = cast(User, request.user)
    if user.userprofile.drill_tags_muted.filter(name=tag_name).exists():
        return Response(
            {
                "detail": "That tag is already muted."
            },
            status=400
        )
    else:
        tag = get_user_object_or_404(user, Tag, name=tag_name)
        user.userprofile.drill_tags_muted.add(tag)
        return Response(status=status.HTTP_201_CREATED)


@api_view(["POST"])
@validate_post_data("tag")
def unmute_tag(request: HttpRequest) -> Response:
    """Unmute a tag for the current user.

    Removes the tag from the user's muted set so its questions reappear in
    general study sessions. Returns an error if the tag is not muted.

    Args:
        request: The HTTP request containing:
            - tag: The name of the tag to unmute

    Returns:
        JSON response with operation status.
    """
    tag_name = request.POST["tag"]

    user = cast(User, request.user)
    if not user.userprofile.drill_tags_muted.filter(name=tag_name).exists():
        return Response(
            {
                "detail": "That tag is not muted."
            },
            status=400
        )
    else:
        tag = get_user_object_or_404(user, Tag, name=tag_name)
        user.userprofile.drill_tags_muted.remove(tag)
        return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@validate_post_data("question_uuid", "mutation")
def is_favorite_mutate(request: HttpRequest) -> Response:
    """Add or remove a question from favorites.

    Updates the favorite status of a question based on the mutation type.

    Args:
        request: The HTTP request containing:
            - question_uuid: The UUID of the question to modify
            - mutation: Either "add" to favorite or "delete" to unfavorite

    Returns:
        JSON response containing:
            - status: "OK"
    """
    question_uuid = request.POST["question_uuid"]
    mutation = request.POST["mutation"]

    if mutation not in ("add", "delete"):
        return Response(
            {"detail": f"Invalid mutation: {mutation}"},
            status=400,
        )

    user = cast(User, request.user)
    question = get_user_object_or_404(user, Question, uuid=question_uuid)

    question.is_favorite = mutation == "add"
    question.save()

    # The Elasticsearch 'importance' field derives from is_favorite, so re-index
    # to keep search ranking in sync (matching the create/update views).
    question.index_question()

    return Response()


@api_view(["GET"])
def get_title_from_url(request: HttpRequest) -> Response:
    """Extract the title from a URL.

    Attempts to get the title from a URL by first checking if it exists
    as a bookmark in the system, and if not, parsing the title from
    the URL directly.

    Args:
        request: The HTTP request containing:
            - url: The URL to extract the title from (URL-encoded)

        Returns:
            JSON response containing:
                - status: "OK"
                - title: The extracted title, or None if extraction failed
                - bookmarkUuid: UUID of existing bookmark if found, None otherwise
                - message: Status message or error message
    """
    url = unquote(request.GET.get("url", ""))
    if not url:
        return Response({"detail": "URL is required"}, status=400)

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return Response(
            {"detail": "Only http and https URLs are allowed"},
            status=400,
        )

    message = ""
    title = None
    bookmark_uuid = None

    user = cast(User, request.user)
    url_info = Bookmark.objects.filter(url=url, user=user)
    if url_info:
        title = url_info[0].name
        message = "Existing bookmark found in Bordercore."
        bookmark_uuid = url_info[0].uuid
    else:
        try:
            title = parse_title_from_url(url)[1]
        except Exception as e:
            log.exception("Failed to parse title from URL: %s", url)
            return Response({"detail": str(e)}, status=400)

    response = {
        "title": title,
        "bookmarkUuid": bookmark_uuid,
        "message": message
    }

    return Response(response)


@api_view(["GET"])
def get_related_objects(request: HttpRequest, uuid: str) -> Response:
    """Get all related objects for a given question.

    Retrieves all objects (blobs, bookmarks, etc.) that are related
    to the specified question.

    Args:
        request: The HTTP request.
        uuid: The UUID of the question to get related objects for.

    Returns:
        JSON response containing:
            - status: "OK"
            - related_objects: List of related objects
    """

    user = cast(User, request.user)
    question = get_user_object_or_404(user, Question, uuid=uuid)

    response = {
        "related_objects": Blob.related_objects("drill", "QuestionToObject", question)
    }

    return Response(response)


@api_view(["GET"])
def featured_tag_info(request: HttpRequest) -> Response:
    """Return featured-tag info dict for a single tag.

    Used by the drill overview's Featured Tag card to swap the displayed
    tag in place when the user picks a different one. Returns the same
    shape the initial page payload uses for ``featured``.

    Args:
        request: HTTP request with query param ``tag`` (the tag name).

    Returns:
        JSON response shaped:
            ``{"name", "progress", "count", "last_reviewed", "url", "histo"}``
    """
    tag_name = request.GET.get("tag", "").strip()
    if not tag_name:
        return Response({"detail": "tag query parameter is required"}, status=400)

    user = cast(User, request.user)
    rows = Question.objects._batch_tag_progress(user, [tag_name])
    if not rows:
        return Response({"detail": "tag not found"}, status=404)

    row = {**rows[0]}
    row.pop("last_reviewed_dt", None)
    row["histo"] = Question.objects.featured_tag_histogram(tag_name, user, weeks=12)
    return Response(row)
