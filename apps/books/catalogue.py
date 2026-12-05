"""Browsing the catalogue: sort orders and genre filters.

Genres are the same groups of Goodreads tags the "Can't decide?" quiz uses
(apps/taste/features.py), so a reader sees one set of genres everywhere.
"""

import re

from django.db.models import F

from apps.taste.features import GENRE_CHOICES, GENRES

# goodbooks-10k lists its books most popular first, and import_books keeps
# that order, so the primary key is the popularity rank. Books a librarian
# adds by hand come after them.
SORTS = {
    "popular": ("Most popular", ["pk"]),
    "rating": ("Highest rated", [F("average_rating").desc(nulls_last=True), "pk"]),
    "newest": ("Newest", [F("publication_year").desc(nulls_last=True), "pk"]),
    "title": ("Title A–Z", ["title", "pk"]),
}
SORT_CHOICES = [(key, label) for key, (label, _order) in SORTS.items()]
DEFAULT_SORT = "popular"


def sort_key(value):
    return value if value in SORTS else DEFAULT_SORT


def sort_books(books, key):
    return books.order_by(*SORTS[sort_key(key)][1])


def genre_key(value):
    return value if value in GENRES else ""


def filter_genre(books, key):
    """Books with at least one of the genre's tags.

    Book.tags is "fantasy, magic, young-adult"; the regex matches whole tags,
    so "ya" doesn't match "fantasy".
    """
    if not genre_key(key):
        return books
    tags = "|".join(re.escape(tag) for tag in sorted(GENRES[key][1]))
    return books.filter(tags__iregex=rf"(^|, )({tags})(,|$)")


def book_genres(book):
    """The book's genres as (key, label) pairs, in the quiz's order."""
    tags = set(book.tag_list)
    return [(key, label) for key, label in GENRE_CHOICES if tags & GENRES[key][1]]
