"""The member portal: what a logged-in member sees.

Every page shows only the logged-in member's own loans and ratings, never
another member's. Members can look things up here, but lending, returns and
ratings are still done by a librarian at the front desk.
"""

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone

from apps.books import catalogue, recommender
from apps.books.models import Book
from apps.core.decorators import member_required
from apps.core.views import time_greeting
from apps.loans.models import DUE_SOON_DAYS, LOAN_DAYS

RECENT_PICKS = 3  # "Can't decide?" results on the dashboard


@member_required
def my_dashboard(request):
    member = request.member
    loans = member.loans.select_related("book")
    on_loan = loans.active().order_by("due_date")
    ratings = member.ratings.select_related("book")
    overdue = on_loan.filter(due_date__lt=timezone.localdate()).count()
    loans_url, dues_url = reverse("my_loan_list"), reverse("my_due_list")
    stats = [
        ("On loan", on_loan.count(), loans_url, "bi-book", "brown"),
        ("Overdue", overdue, dues_url, "bi-alarm", "rust"),
        ("Books borrowed", loans.count(), loans_url, "bi-journal-check", "sage"),
        ("Ratings given", ratings.count(), "#ratings", "bi-star", "brown"),
    ]
    return render(
        request,
        "portal/dashboard.html",
        {
            "member": member,
            "greeting": time_greeting(),
            "today": timezone.localdate(),
            "stats": stats,
            "on_loan": on_loan,
            "overdue": overdue,
            "ratings": ratings,
            "recent_picks": member.taste_predictions.all()[:RECENT_PICKS],
            "recommender_ready": recommender.is_trained(),
            "recommendations": recommender.recommend_for_member(member),
        },
    )


@member_required
def my_loan_list(request):
    """Every book the member has borrowed: still out, then returned."""
    loans = request.member.loans.select_related("book")
    returned = loans.filter(return_date__isnull=False)
    return render(
        request,
        "portal/loan_list.html",
        {
            "on_loan": loans.active().order_by("due_date"),
            "page_obj": Paginator(returned, 20).get_page(request.GET.get("page")),
            "total": loans.count(),
        },
    )


@member_required
def my_due_list(request):
    """The member's books still out, grouped by when they're due back."""
    on_loan = list(
        request.member.loans.active().select_related("book").order_by("due_date")
    )
    overdue = [loan for loan in on_loan if loan.is_overdue]
    due_soon = [loan for loan in on_loan if loan.is_due_soon]
    later = [loan for loan in on_loan if loan not in overdue + due_soon]
    return render(
        request,
        "portal/due_list.html",
        {
            "on_loan": on_loan,
            "groups": [
                ("Overdue", "Please bring these back as soon as you can.", overdue),
                (f"Due in the next {DUE_SOON_DAYS} days", "", due_soon),
                ("Due later", "", later),
            ],
            "loan_days": LOAN_DAYS,
        },
    )


@member_required
def my_book_list(request):
    books = Book.objects.all()
    q = request.GET.get("q", "").strip()
    available = request.GET.get("available") == "1"
    genre = catalogue.genre_key(request.GET.get("genre"))
    sort = catalogue.sort_key(request.GET.get("sort"))
    if q:
        books = books.filter(Q(title__icontains=q) | Q(authors__icontains=q))
    if available:
        books = books.filter(available_copies__gt=0)
    books = catalogue.sort_books(catalogue.filter_genre(books, genre), sort)
    page_obj = Paginator(books, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "portal/book_list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "available": available,
            "genre": genre,
            "genre_label": dict(catalogue.GENRE_CHOICES).get(genre, ""),
            "genres": catalogue.GENRE_CHOICES,
            "sort": sort,
            "sorts": catalogue.SORT_CHOICES,
            "filtered": bool(q or available or genre),
        },
    )


@member_required
def my_book_detail(request, pk):
    book = get_object_or_404(Book, pk=pk)
    member = request.member
    return render(
        request,
        "portal/book_detail.html",
        {
            "book": book,
            "my_loan": member.loans.active().filter(book=book).first(),
            "my_rating": member.ratings.filter(book=book).first(),
            "genres": catalogue.book_genres(book),
            "recommender_ready": recommender.is_trained(),
            "similar": recommender.similar_books(book.goodreads_book_id),
        },
    )
