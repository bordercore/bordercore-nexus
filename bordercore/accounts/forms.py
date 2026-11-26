"""Forms for the accounts application.

This module contains Django form classes for handling user profile-related forms,
including validation and field configuration.
"""
from typing import Any

from django.forms import (ModelChoiceField, ModelForm, Select, Textarea,
                          TextInput, TypedChoiceField)
from django.utils.datastructures import MultiValueDict

from accounts.models import UserProfile
from collection.models import Collection

BOOKMARKS_PER_PAGE_CHOICES = [
    (25, "25"),
    (50, "50"),
    (100, "100"),
    (200, "200"),
]


class UserProfileForm(ModelForm):
    """Form for creating and editing ``UserProfile`` instances.

    This form handles user profile settings including theme, background images,
    homepage collections, drill intervals, muted tags, and API credentials. It
    includes dynamic field configuration based on user's available collections.

    Attributes:
        request: The HTTP request object, used for user-specific data filtering.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize the UserProfileForm instance.

        Sets up form fields with appropriate widgets and labels. The request
        object is extracted from kwargs to enable user-specific collection and
        tag filtering. Collection fields are dynamically added or removed based
        on whether the user has any collections.

        Args:
            *args: Variable length argument list passed to parent ModelForm.
            **kwargs: Arbitrary keyword arguments. May contain 'request' key
                which is extracted and stored as self.request.
        """

        # The request object is passed in from UserProfileUpdateView.get_form_kwargs()
        self.request = kwargs.pop("request", None)

        super().__init__(*args, **kwargs)

        # Preserve new preferences when an older client omits them.
        if self.is_bound:
            data = self.data.copy() if isinstance(self.data, MultiValueDict) else dict(self.data)
            for name in ("lumen_theme", "background_animation"):
                if name not in data:
                    data[name] = getattr(self.instance, name)
            self.data = data

        self.fields["drill_intervals"].widget.attrs["class"] = "form-control"
        self.fields["nytimes_api_key"].label = "NYTimes API key"

        self.fields["bookmarks_per_page"] = TypedChoiceField(
            label="Bookmarks per page",
            choices=BOOKMARKS_PER_PAGE_CHOICES,
            coerce=int,
            required=True,
        )

        collections_list = Collection.objects.filter(user=self.request.user).exclude(name="")
        if collections_list.exists():
            self.fields["homepage_default_collection"] = ModelChoiceField(
                empty_label="Select Collection",
                label="Default collection",
                queryset=collections_list,
                required=False,
                to_field_name="id"
            )
            self.fields["homepage_image_collection"] = ModelChoiceField(
                empty_label="All Images",
                label="Image collection",
                queryset=collections_list,
                required=False,
                to_field_name="id"
            )
            self.fields["homepage_default_collection"].widget.attrs["class"] = "form-control form-select"
            self.fields["homepage_image_collection"].widget.attrs["class"] = "form-control form-select"
        else:
            # If the user doesn't have any collections, remove the fields
            self.fields.pop("homepage_default_collection")
            self.fields.pop("homepage_image_collection")

    class Meta:
        """Meta configuration for UserProfileForm.

        Defines the model, fields, and widgets used by the form.
        """

        model = UserProfile
        fields = (
            "theme",
            "lumen_theme",
            "background_image",
            "background_animation",
            "sidebar_image",
            "homepage_default_collection",
            "homepage_image_collection",
            "drill_intervals",
            "nytimes_api_key",
            "weather_location",
            "google_calendar",
            "google_calendar_email",
            "eye_candy",
            "topbar_animation",
            "visualizer",
            "bookmarks_per_page",
        )
        widgets = {
            "google_calendar": Textarea(attrs={"class": "form-control"}),
            "google_calendar_email": TextInput(attrs={"class": "form-control"}),
            "nytimes_api_key": TextInput(attrs={"class": "form-control"}),
            "weather_location": TextInput(attrs={"class": "form-control"}),
            "theme": Select(attrs={"class": "form-control form-select"})
        }
