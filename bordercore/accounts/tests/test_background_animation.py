"""Preference validation without database access or uploads."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from django.core.exceptions import ValidationError
from django.http import QueryDict

from accounts.forms import UserProfileForm
from accounts.models import UserProfile


def make_form(data, saved="aurora-stars"):
    profile = UserProfile(background_animation=saved)
    collections = MagicMock()
    collections.exclude.return_value.exists.return_value = False
    with patch("accounts.forms.Collection.objects.filter", return_value=collections):
        return UserProfileForm(
            data=data, instance=profile, request=SimpleNamespace(user=SimpleNamespace()),
        )


def test_missing_background_preference_preserves_saved_choice():
    for data in ({}, QueryDict("")):
        form = make_form(data)
        assert form.data["background_animation"] == "aurora-stars"
        assert form.fields["background_animation"].clean(form.data["background_animation"]) == "aurora-stars"


def test_explicit_none_is_not_replaced_by_saved_choice():
    form = make_form({"background_animation": "none"})
    assert form.fields["background_animation"].clean(form.data["background_animation"]) == "none"


def test_background_choice_defaults_and_validation():
    assert UserProfile().background_animation == "none"
    field = make_form({}).fields["background_animation"]
    for choice in ("none", "aurora", "aurora-stars"):
        assert field.clean(choice) == choice
    for choice in ("", "interactive", "invalid"):
        with pytest.raises(ValidationError):
            field.clean(choice)
