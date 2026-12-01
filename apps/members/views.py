from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.books import recommender
from apps.core.decorators import librarian_required

from .forms import MemberForm, MemberLoginForm, MemberPasswordForm
from .models import Member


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

    Members can't sign themselves up: only a librarian creates their login.
    """
    member = get_object_or_404(Member.objects.select_related("user"), pk=pk)
    user = member.user
    if user is not None and user.is_staff:
        return _librarian_login_message(request, member)

    if user is None:
        form = MemberLoginForm(request.POST or None, initial={"username": member.email})
    else:
        form = MemberPasswordForm(user, request.POST or None)

    if request.method == "POST" and form.is_valid():
        if user is None:
            with transaction.atomic():
                member.user = form.save()
                member.save(update_fields=["user"])
            messages.success(
                request, f"{member} can now log in as “{member.user.username}”."
            )
        else:
            form.save()
            messages.success(request, f"Set a new password for {member}.")
        return redirect(member)
    return render(
        request, "members/member_account.html", {"form": form, "member": member}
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
