"""{% taste_quiz_modal %}: the "Can't decide?" quiz as a pop-up window.

Put it once on a page, then open it with any button that has
data-bs-toggle="modal" data-bs-target="#tasteQuizModal".
"""

from django import template
from django.urls import reverse

from apps.taste import predictor
from apps.taste.features import MAX_GENRES
from apps.taste.forms import QUIZ_FIELDS, LibrarianTasteForm, TasteForm

register = template.Library()


@register.inclusion_tag("taste/_quiz_modal.html", takes_context=True)
def taste_quiz_modal(context, member=None, again=None):
    """The quiz for whoever is logged in.

    member: (librarians) the member to choose in the form.
    again: an earlier TastePrediction whose answers fill the form in.
    """
    user = context["request"].user
    initial = dict(again.answers) if again else {}
    if user.is_staff:
        if again:
            initial["member"] = again.member_id
        if member:
            initial["member"] = member.pk
        form = LibrarianTasteForm(initial=initial)
        action, history_url = reverse("taste_quiz"), reverse("taste_history")
    else:
        form = TasteForm(initial=initial)
        action, history_url = reverse("my_taste_quiz"), reverse("my_taste_history")
    return {
        "user": user,
        "csrf_token": context.get("csrf_token"),
        "member_field": form["member"] if "member" in form.fields else None,
        "quiz_fields": [form[name] for name in QUIZ_FIELDS],
        "ready": predictor.is_trained(),
        "action": action,
        "history_url": history_url,
        "max_genres": MAX_GENRES,
    }
