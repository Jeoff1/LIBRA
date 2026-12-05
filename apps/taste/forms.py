"""The "Can't decide?" quiz (step 5 of the lesson).

form.is_valid() checks the answers and form.cleaned_data hands them to the
model as whole numbers, the same codes the model was trained with.
"""

from django import forms

from apps.core.forms import BootstrapFormMixin
from apps.members.models import Member

from .features import (
    ANY_ERA,
    EITHER_POPULARITY,
    EITHER_SERIES,
    ERA_CHOICES,
    GENRE_CHOICES,
    MAX_GENRES,
    POPULARITY_CHOICES,
    SERIES_CHOICES,
)

QUIZ_FIELDS = ["genres", "wants_series", "wants_era", "wants_popularity"]


class TasteForm(BootstrapFormMixin, forms.Form):
    genres = forms.MultipleChoiceField(
        label="Which genres do you enjoy?",
        choices=GENRE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        help_text=f"Pick 1 to {MAX_GENRES}.",
        error_messages={"required": "Pick at least one genre."},
    )
    wants_series = forms.TypedChoiceField(
        label="Standalone or series?",
        choices=SERIES_CHOICES,
        coerce=int,
        initial=EITHER_SERIES,
        widget=forms.RadioSelect,
    )
    wants_era = forms.TypedChoiceField(
        label="When was it written?",
        choices=ERA_CHOICES,
        coerce=int,
        initial=ANY_ERA,
        widget=forms.RadioSelect,
    )
    wants_popularity = forms.TypedChoiceField(
        label="Bestseller or hidden gem?",
        choices=POPULARITY_CHOICES,
        coerce=int,
        initial=EITHER_POPULARITY,
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The answers are drawn as toggle buttons (see taste/_quiz_fields.html).
        for name in QUIZ_FIELDS:
            self.fields[name].widget.attrs["class"] = "btn-check"

    def clean_genres(self):
        genres = self.cleaned_data["genres"]
        if len(genres) > MAX_GENRES:
            raise forms.ValidationError(f"Pick up to {MAX_GENRES} genres.")
        return genres


class LibrarianTasteForm(TasteForm):
    """A librarian takes the quiz with a member at the desk."""

    member = forms.ModelChoiceField(
        Member.objects.all(),
        required=False,
        empty_label="No member: just browsing",
        help_text=(
            "Choose the member to leave out books they've read and save the "
            "picks to their history."
        ),
    )

    field_order = ["member", *QUIZ_FIELDS]
