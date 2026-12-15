from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone

from apps.books import recommender
from apps.books.models import Book
from apps.loans.models import Loan
from apps.members import login_codes
from apps.members.forms import LoginForm, LoginIdentifyForm
from apps.members.models import Member
from apps.members.views import start_setup
from apps.taste.models import TastePrediction

from .forms import PasswordChangeForm

# The landing page's recommendation example: Pride and Prejudice.
DEMO_BOOK_ID = 1885


def _popular_covers(count):
    """The most popular books that have a real cover (dataset order = popularity)."""
    return list(
        Book.objects.filter(goodreads_book_id__isnull=False)
        .exclude(image_url="")
        .exclude(image_url__contains="nophoto")
        .order_by("pk")[:count]
    )


def time_greeting():
    hour = timezone.localtime().hour
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


def landing(request):
    """Public front page. Everything else needs a login."""
    covers = _popular_covers(9)
    demo_book = Book.objects.filter(goodreads_book_id=DEMO_BOOK_ID).first()
    return render(
        request,
        "core/landing.html",
        {
            "shelf": [covers[0:3], covers[3:6], covers[6:9]],
            "book_count": Book.objects.count(),
            "demo_book": demo_book,
            "demo_similar": recommender.similar_books(DEMO_BOOK_ID, n=4),
        },
    )


@login_required
def dashboard(request):
    """Where everyone lands after logging in. Members get their own dashboard."""
    if not request.user.is_staff:
        return redirect("my_dashboard")
    stats = [
        ("Books", Book.objects.count(), "book_list", "bi-book", "brown"),
        ("Members", Member.objects.count(), "member_list", "bi-people", "sage"),
        (
            "Active loans",
            Loan.objects.active().count(),
            "loan_list",
            "bi-arrow-left-right",
            "brown",
        ),
        (
            "Overdue loans",
            Loan.objects.overdue().count(),
            "loan_overdue",
            "bi-alarm",
            "rust",
        ),
    ]
    most_borrowed = (
        Book.objects.annotate(times_borrowed=Count("loans"))
        .filter(times_borrowed__gt=0)
        .order_by("-times_borrowed", "title")[:5]
    )
    overdue = (
        Loan.objects.overdue().select_related("book", "member").order_by("due_date")
    )
    return render(
        request,
        "core/dashboard.html",
        {
            "stats": stats,
            "most_borrowed": most_borrowed,
            "overdue": overdue[:5],
            "recent_picks": TastePrediction.objects.select_related("member")[:5],
            "greeting": time_greeting(),
            "today": timezone.localdate(),
        },
    )


class LoginView(auth_views.LoginView):
    """Log in in two steps: your email or username, then your password.

    A member whose login a librarian has just made has no password yet. For
    them, the first step emails a code instead, to set up the account (see
    apps/members/views.py, start_setup). Everyone else, including logins that
    don't exist, gets the password step, so this page never says who has an
    account and who hasn't.
    """

    form_class = LoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        if "password" in request.POST:
            return super().post(request, *args, **kwargs)
        identify_form = LoginIdentifyForm(request.POST)
        if identify_form.is_valid():
            login = identify_form.cleaned_data["login"]
            user = login_codes.find_user(login)
            if login_codes.is_pending(user):
                response = start_setup(request, user)
                if response is not None:
                    return response
            else:
                form = self.form_class(request, initial={"username": login})
                return self.render_to_response(
                    self.get_context_data(form=form, step="password", login=login)
                )
        return self.render_to_response(
            self.get_context_data(
                form=self.form_class(request), identify_form=identify_form
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context["form"]
        if form.is_bound:  # a password that didn't match
            context.setdefault("step", "password")
            context.setdefault("login", form.data.get("username", ""))
        context.setdefault("step", "identify")
        context.setdefault("identify_form", LoginIdentifyForm())
        return context


class PasswordChangeView(SuccessMessageMixin, auth_views.PasswordChangeView):
    """Any logged-in user (librarian or member) changing their own password."""

    form_class = PasswordChangeForm
    success_url = reverse_lazy("dashboard")
    success_message = "Your password has been changed."
