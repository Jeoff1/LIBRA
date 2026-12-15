import logging
import time
from functools import partial

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import login as auth_login
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.books import recommender
from apps.core.decorators import librarian_required

from . import login_codes
from .forms import (
    LoginEmailForm,
    MemberForm,
    MemberPasswordForm,
    SetupCodeForm,
    SetupPasswordForm,
)
from .models import Member

logger = logging.getLogger(__name__)


@librarian_required
def member_list(request):
    members = Member.objects.annotate(
        active_loans=Count("loans", filter=Q(loans__return_date__isnull=True))
    ).order_by("name")
    q = request.GET.get("q", "").strip()
    if q:
        members = members.filter(
            Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q)
        )
    page_obj = Paginator(members, 20).get_page(request.GET.get("page"))
    return render(request, "members/member_list.html", {"page_obj": page_obj, "q": q})


@librarian_required
def member_detail(request, pk):
    member = get_object_or_404(Member.objects.select_related("user"), pk=pk)
    loans = member.loans.select_related("book")
    ratings = member.ratings.select_related("book")
    return render(
        request,
        "members/member_detail.html",
        {
            "member": member,
            "active_loans": [loan for loan in loans if loan.is_active],
            "past_loans": [loan for loan in loans if not loan.is_active],
            "ratings": ratings,
            "recommender_ready": recommender.is_trained(),
            "recommendations": recommender.recommend_for_member(member),
        },
    )


@librarian_required
def member_create(request):
    form = MemberForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        member = form.save()
        messages.success(request, f"Added member {member}.")
        return redirect(member)
    return render(request, "members/member_form.html", {"form": form})


@librarian_required
def member_update(request, pk):
    member = get_object_or_404(Member, pk=pk)
    form = MemberForm(request.POST or None, instance=member)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Saved changes to {member}.")
        return redirect(member)
    return render(request, "members/member_form.html", {"form": form, "member": member})


@librarian_required
def member_delete(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        try:
            member.delete()
        except ProtectedError:
            messages.error(
                request,
                f"{member} has loan records, so they can't be deleted. "
                "Delete their loans first.",
            )
            return redirect(member)
        messages.success(request, f"Deleted member {member}.")
        return redirect("member_list")
    return render(
        request,
        "confirm_delete.html",
        {
            "object": member,
            "kind": "member",
            "cancel_url": member.get_absolute_url(),
            "warning": (
                "Their ratings will be deleted too." if member.ratings.exists() else ""
            ),
        },
    )


def _librarian_login_message(request, member):
    messages.error(
        request,
        f"{member}'s login is a librarian account. Manage it in the Django admin.",
    )
    return redirect(member)


@librarian_required
def member_account(request, pk):
    """Give a member a login, or manage the login they have.

    Members can't sign themselves up: a librarian gives them a login with
    only their email. The member then sets their own password, after proving
    the email is theirs with a code (see account_setup).
    """
    member = get_object_or_404(Member.objects.select_related("user"), pk=pk)
    user = member.user
    if user is not None and user.is_staff:
        return _librarian_login_message(request, member)

    if user is None or login_codes.is_pending(user):
        return _login_email(request, member)

    form = MemberPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Set a new password for {member}.")
        return redirect(member)
    return render(
        request,
        "members/member_account.html",
        {"form": form, "member": member, "state": "active"},
    )


def _login_email(request, member):
    """Create a login with only an email, or change it before it's set up."""
    user = member.user
    form = LoginEmailForm(
        request.POST or None,
        member=member,
        initial={"email": user.email if user else member.email},
    )
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        with transaction.atomic():
            if user is None:
                user = get_user_model()(username=email, email=email)
                user.set_unusable_password()  # the member chooses it
            else:
                user.username = user.email = email
                login_codes.clear(user)  # a code sent to the old email
            user.save()
            member.user = user
            member.email = email
            member.save(update_fields=["user", "email"])
        messages.success(
            request,
            f"{member} can now set up their account: on the Log in page they "
            f"enter {email}, and LIBRA emails them a code.",
        )
        return redirect(member)
    return render(
        request,
        "members/member_account.html",
        {"form": form, "member": member, "state": "pending" if user else "new"},
    )


@librarian_required
@require_POST
def member_account_remove(request, pk):
    """Delete a member's login. Their loans and ratings stay."""
    member = get_object_or_404(Member.objects.select_related("user"), pk=pk)
    if member.user is not None:
        if member.user.is_staff:
            return _librarian_login_message(request, member)
        member.user.delete()
        messages.success(request, f"{member} can no longer log in.")
    return redirect(member)


# A new member setting up their login ----------------------------------------
# These pages are for logged-out visitors. The login page starts them (see
# start_setup); the session remembers which login is being set up, and when
# its code was right.

SETUP_USER = "setup_user"
SETUP_VERIFIED = "setup_verified"
VERIFIED_MINUTES = 15  # time to choose a password once the code was right


def _send_setup_code(request, user):
    """Email a setup code; on failure, say so. True if it was sent."""
    try:
        login_codes.send_code(user)
    except OSError:  # includes every smtplib error
        logger.exception("Couldn't email a setup code for user %s", user.pk)
        messages.error(
            request,
            "We couldn't send the email just now. Please try again in a few "
            "minutes, or ask a librarian at the front desk.",
        )
        return False
    return True


def start_setup(request, user):
    """Called by the login page for a login with no password yet.

    Emails a code (unless one went less than a minute ago) and returns the
    redirect to the code page, or None if the email couldn't be sent.
    """
    if login_codes.resend_wait(user):
        messages.info(
            request,
            f"We sent a code to {user.email} less than a minute ago. "
            "Check your inbox, or send a new one in a moment.",
        )
    elif not _send_setup_code(request, user):
        return None
    request.session[SETUP_USER] = user.pk
    request.session.pop(SETUP_VERIFIED, None)
    return redirect("account_setup")


def _setup_user(request):
    """The login this visitor is setting up, if it still needs a password."""
    pk = request.session.get(SETUP_USER)
    user = get_user_model().objects.filter(pk=pk).first() if pk else None
    return user if login_codes.is_pending(user) else None


def _setup_done(request):
    request.session.pop(SETUP_USER, None)
    request.session.pop(SETUP_VERIFIED, None)


def account_setup(request):
    """Step 1 of setting up: the code from the email."""
    user = _setup_user(request)
    if user is None:
        _setup_done(request)
        return redirect("login")
    check_code = partial(login_codes.check, user)
    if request.method == "POST" and request.POST.get("action") == "resend":
        if wait := login_codes.resend_wait(user):
            messages.error(request, f"Wait {wait} seconds before sending another code.")
        elif _send_setup_code(request, user):
            messages.success(request, f"We sent a new code to {user.email}.")
        return redirect("account_setup")
    form = SetupCodeForm(request.POST or None, check_code=check_code)
    if request.method == "POST" and form.is_valid():
        request.session[SETUP_VERIFIED] = {"user": user.pk, "at": time.time()}
        return redirect("account_setup_password")
    return render(
        request,
        "registration/setup_code.html",
        {
            "form": form,
            "setup_user": user,
            "minutes": login_codes.CODE_MINUTES,
            "resend_wait": login_codes.resend_wait(user),
        },
    )


def account_setup_password(request):
    """Step 2 of setting up: choose a password. Then the member is logged in."""
    user = _setup_user(request)
    verified = request.session.get(SETUP_VERIFIED) or {}
    if user is None:
        _setup_done(request)
        return redirect("login")
    if (
        verified.get("user") != user.pk
        or time.time() - verified.get("at", 0) > VERIFIED_MINUTES * 60
    ):
        request.session.pop(SETUP_VERIFIED, None)
        return redirect("account_setup")
    form = SetupPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        _setup_done(request)
        auth_login(request, user)
        messages.success(
            request, f"Welcome to LIBRA, {user.member.name}! Your account is ready."
        )
        return redirect("my_dashboard")
    return render(
        request,
        "registration/setup_password.html",
        {"form": form, "setup_user": user},
    )
