"""The "Can't decide?" pages, for members (/my/cant-decide/) and librarians
(/cant-decide/).

They follow the lesson's steps: receive the quiz answers (step 7), build the
feature vector and predict (steps 8-10, in predictor.py), save the
prediction (step 11) and display the result (step 12). After saving, the
page redirects to the result, so refreshing it doesn't take the quiz again.
"""

from math import ceil

from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from apps.core.decorators import librarian_required, member_required
from apps.members.models import Member

from . import predictor
from .forms import QUIZ_FIELDS, LibrarianTasteForm, TasteForm
from .models import PICKS_PER_ROUND, TastePick, TastePrediction

RECENT_ON_QUIZ_PAGE = 5

# Each page's links point to the member's or the librarian's version.
MEMBER_URLS = {
    "quiz_url": "my_taste_quiz",
    "result_url": "my_taste_result",
    "history_url": "my_taste_history",
}
LIBRARIAN_URLS = {
    "quiz_url": "taste_quiz",
    "result_url": "taste_result",
    "history_url": "taste_history",
}


def save_prediction(answers, member, user):
    """Ask the model for picks and save them with the answers."""
    picks, relaxed = predictor.suggest(answers, member=member)
    prediction = TastePrediction.objects.create(
        member=member,
        asked_by=user,
        genres=",".join(answers["genres"]),
        wants_series=answers["wants_series"],
        wants_era=answers["wants_era"],
        wants_popularity=answers["wants_popularity"],
        relaxed=", ".join(relaxed),
    )
    TastePick.objects.bulk_create(
        TastePick(prediction=prediction, book=book, rank=rank, probability=p)
        for rank, (book, p) in enumerate(picks, start=1)
    )
    return prediction


def _earlier_answers(request, predictions):
    """Answers from an earlier quiz (?again=<pk>), to start from when changing them."""
    pk = request.GET.get("again", "")
    earlier = predictions.filter(pk=pk).first() if pk.isdigit() else None
    if earlier is None:
        return None
    return {**earlier.answers, "member": earlier.member_id}


def _quiz_page(request, form, recent, urls):
    return render(
        request,
        "taste/quiz.html",
        {
            "form": form,
            "member_field": form["member"] if "member" in form.fields else None,
            "quiz_fields": [form[name] for name in QUIZ_FIELDS],
            "ready": predictor.is_trained(),
            "recent": recent,
            **urls,
        },
    )


def _result_page(request, prediction, urls):
    """One round of picks: the top pick of the round and the next four."""
    picks = list(prediction.picks.select_related("book"))
    rounds = max(1, ceil(len(picks) / PICKS_PER_ROUND))
    try:
        round_number = min(max(int(request.GET.get("round", 1)), 1), rounds)
    except ValueError:
        round_number = 1
    start = (round_number - 1) * PICKS_PER_ROUND
    shown = picks[start : start + PICKS_PER_ROUND]
    return render(
        request,
        "taste/result.html",
        {
            "prediction": prediction,
            "top": shown[0] if shown else None,
            "more": shown[1:],
            "round": round_number,
            "next_round": round_number + 1 if round_number < rounds else None,
            **urls,
        },
    )


def _history_page(request, predictions, urls, member=None):
    page_obj = Paginator(predictions, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "taste/history.html",
        {"page_obj": page_obj, "for_member": member, **urls},
    )


# Members --------------------------------------------------------------------


@member_required
def my_taste_quiz(request):
    mine = request.member.taste_predictions.all()
    if request.method == "POST":
        form = TasteForm(request.POST)
        if predictor.is_trained() and form.is_valid():
            prediction = save_prediction(
                form.cleaned_data, request.member, request.user
            )
            return redirect("my_taste_result", prediction.pk)
    else:
        form = TasteForm(initial=_earlier_answers(request, mine))
    return _quiz_page(request, form, mine[:RECENT_ON_QUIZ_PAGE], MEMBER_URLS)


@member_required
def my_taste_result(request, pk):
    # A member can only open their own picks.
    prediction = get_object_or_404(request.member.taste_predictions, pk=pk)
    return _result_page(request, prediction, MEMBER_URLS)


@member_required
def my_taste_history(request):
    return _history_page(request, request.member.taste_predictions.all(), MEMBER_URLS)


# Librarians -----------------------------------------------------------------


@librarian_required
def taste_quiz(request):
    everyone = TastePrediction.objects.select_related("member")
    if request.method == "POST":
        form = LibrarianTasteForm(request.POST)
        if predictor.is_trained() and form.is_valid():
            prediction = save_prediction(
                form.cleaned_data, form.cleaned_data["member"], request.user
            )
            return redirect("taste_result", prediction.pk)
    else:
        initial = _earlier_answers(request, everyone) or {}
        member_pk = request.GET.get("member", "")
        if member_pk.isdigit():
            initial["member"] = int(member_pk)
        form = LibrarianTasteForm(initial=initial)
    return _quiz_page(request, form, everyone[:RECENT_ON_QUIZ_PAGE], LIBRARIAN_URLS)


@librarian_required
def taste_result(request, pk):
    prediction = get_object_or_404(
        TastePrediction.objects.select_related("member"), pk=pk
    )
    return _result_page(request, prediction, LIBRARIAN_URLS)


@librarian_required
def taste_history(request):
    predictions = TastePrediction.objects.select_related("member")
    member = None
    member_pk = request.GET.get("member", "")
    if member_pk.isdigit():
        member = get_object_or_404(Member, pk=member_pk)
        predictions = predictions.filter(member=member)
    return _history_page(request, predictions, LIBRARIAN_URLS, member=member)
