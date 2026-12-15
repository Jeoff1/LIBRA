import logging
from functools import partial

from django.contrib import messages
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
    MemberLoginForm,
    MemberPasswordForm,
    email_in_use,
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
    """Give a member a login, or set a new password for the login they have.

    Members can't sign themselves up: only a librarian creates their login,
    after the member proves their email with a code (see _new_login).
    """
    member = get_object_or_404(Member.objects.select_related("user"), pk=pk)
    user = member.user
    if user is None:
        return _new_login(request, member)
    if user.is_staff:
        return _librarian_login_message(request, member)

    form = MemberPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Set a new password for {member}.")
        return redirect(member)
    return render(
        request, "members/member_account.html", {"form": form, "member": member}
    )


def _send_code(request, member, email):
    """Email a login code; on failure, say so on the page. True if it was sent."""
    try:
        login_codes.send_code(request, member, email)
    except OSError:  # includes every smtplib error
        logger.exception("Couldn't email a login code for member %s", member.pk)
        messages.error(
            request,
            "LIBRA couldn't send the email. Check the email settings in .env "
            "(see “Sending email” in the README), then try again.",
        )
        return False
    return True


def _new_login(request, member):
    """Two steps: email the member a code, then create the login with it.

    The buttons post an `action`: send (step 1), create (step 2), resend, or
    restart (go back to step 1 to use a different email).
    """
    action = request.POST.get("action", "") if request.method == "POST" else ""
    here = redirect("member_account", member.pk)
    entry = login_codes.pending(request, member)

    if action == "restart":
        login_codes.clear(request, member)
        return here
    if action == "resend":
        if entry is None:
            messages.error(request, "The code has expired. Send a new one.")
        elif wait := login_codes.resend_wait(entry):
            messages.error(request, f"Wait {wait} seconds before sending another code.")
        elif _send_code(request, member, entry["email"]):
            messages.success(request, f"Sent a new code to {entry['email']}.")
        return here

    # Step 1: the email.
    if entry is None:
        if action == "create":
            messages.error(
                request,
                f"The code has expired (codes work for {login_codes.CODE_MINUTES} "
                "minutes). Send a new one.",
            )
            return here
        form = LoginEmailForm(
            request.POST if action == "send" else None,
            member=member,
            initial={"email": member.email},
        )
        if form.is_valid() and _send_code(request, member, form.cleaned_data["email"]):
            return here
        return render(
            request,
            "members/member_account.html",
            {"form": form, "member": member, "step": "email"},
        )

    # Step 2: the code, a username and a first password.
    email = entry["email"]
    form = MemberLoginForm(
        request.POST if action == "create" else None,
        check_code=partial(login_codes.check, request, member),
        initial={"username": email},
    )
    if action == "create":
        if form.is_valid():
            if problem := email_in_use(email, member):
                # Someone else took the email since the code was sent.
                login_codes.clear(request, member)
                messages.error(request, problem)
                return here
            with transaction.atomic():
                user = form.save(commit=False)
                user.email = email
                user.save()
                member.user = user
                member.email = email
                member.save(update_fields=["user", "email"])
            login_codes.clear(request, member)
            messages.success(request, f"{member} can now log in as “{user.username}”.")
            return redirect(member)
        if login_codes.pending(request, member) is None:
            # Too many wrong codes: that code is gone, so start again.
            messages.error(request, form.errors["code"][0])
            return here
    return render(
        request,
        "members/member_account.html",
        {
            "form": form,
            "member": member,
            "step": "code",
            "code_email": email,
            "code_minutes": login_codes.CODE_MINUTES,
            "resend_wait": login_codes.resend_wait(entry),
        },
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
