"""Suggest books from quiz answers, using ml_models/taste_model.pkl.

`python manage.py train_taste_model` writes that file. Like the lesson's
student_model.pkl, it is trained once, offline; Django only loads it and
asks it for predictions. The file holds:

- "model": the trained RandomForestClassifier
- "features": the FEATURES list it was trained on, to check the order
- "books": every dataset book's BOOK_FEATURES (see features.book_table)
- "accuracy" and "baseline": the scores printed when it was trained

The file is loaded the first time it's needed, and again only if it changes.
"""

from pathlib import Path

import joblib
from django.conf import settings

from apps.books.models import Book

from .features import FEATURES, READER_FEATURES, add_matches, reader_row

MODEL_FILENAME = "taste_model.pkl"

_cache = {"path": None, "mtime": None, "bundle": None}


def model_path() -> Path:
    return Path(settings.ML_MODELS_DIR) / MODEL_FILENAME


def _load():
    path = model_path()
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return None
    if _cache["path"] != path or _cache["mtime"] != mtime:
        bundle = joblib.load(path)
        if bundle["features"] != FEATURES:
            # Trained with an older feature list: its predictions would be wrong.
            return None
        _cache.update(path=path, mtime=mtime, bundle=bundle)
    return _cache["bundle"]


def is_trained() -> bool:
    return _load() is not None


# The quiz answers pick the shelf; the model picks the best books on it.
# When too few books meet every answer, the answers are relaxed in this
# order, least important first.
WISHES = [
    ("popularity_match", "bestseller or hidden gem"),
    ("era_match", "when it was written"),
    ("series_match", "standalone or series"),
    ("genre_matches", "genre"),
]


def rank_books(answers, exclude_book_ids=(), n=25):
    """The n books the model thinks this reader is most likely to rate 4-5.

    `answers` is a TasteForm's cleaned_data: genres, wants_series, wants_era
    and wants_popularity. Returns (picks, relaxed): picks are
    (goodreads_book_id, probability) pairs, best first; relaxed lists the
    answers that had to be ignored to find n books (usually none).

    Never suggested: later books in a series (start at #1), omnibus
    editions, books not in English, and comics unless the reader chose them.
    """
    bundle = _load()
    if bundle is None:
        return [], []

    books = bundle["books"].drop(index=list(exclude_book_ids), errors="ignore")
    books = books[
        (books["later_volume"] == 0)
        & (books["collection"] == 0)
        & (books["english"] == 1)
    ]
    if "comics" not in answers["genres"]:
        books = books[books["book_comics"] == 0]

    # Steps 8-9 of the lesson: the feature vector, in training order, then predict.
    reader = reader_row(
        answers["genres"],
        answers["wants_series"],
        answers["wants_era"],
        answers["wants_popularity"],
    )
    X = add_matches(books.assign(**{name: reader[name] for name in READER_FEATURES}))
    scored = X.assign(probability=bundle["model"].predict_proba(X)[:, 1])

    wishes = [column for column, _label in WISHES]
    relaxed = []
    while wishes:
        meets_all = (scored[wishes] > 0).all(axis=1)
        if meets_all.sum() >= n:
            scored = scored[meets_all]
            break
        column = wishes.pop(0)
        relaxed.append(dict(WISHES)[column])

    # Ties (same probability) go to the better-rated book.
    scored = scored.sort_values(
        ["probability", "genre_matches", "book_rating"], ascending=False
    )
    if len(answers["genres"]) > 1 and "genre" not in relaxed:
        order = _genres_take_turns(scored, answers["genres"], n)
    else:
        order = list(scored.index[:n])
    picks = [
        (int(book_id), float(scored.at[book_id, "probability"])) for book_id in order
    ]
    return picks, relaxed


def _genres_take_turns(scored, genres, n):
    """Best book of the first genre, best of the second, ... and round again,
    so one popular genre can't push the others off the list."""
    queues = [list(scored.index[scored[f"book_{g}"] == 1]) for g in genres]
    order, seen = [], set()
    while len(order) < n and any(queues):
        for queue in queues:
            while queue and queue[0] in seen:
                queue.pop(0)
            if queue and len(order) < n:
                seen.add(queue[0])
                order.append(queue.pop(0))
    return order


def suggest(answers, member=None, n=25):
    """rank_books, as Book objects, leaving out what the member has read.

    Returns (picks, relaxed), where picks are (Book, probability) pairs.
    Books the member has borrowed or rated are never suggested.
    """
    seen = set()
    if member is not None:
        seen = set(
            Book.objects.filter(loans__member=member).values_list(
                "goodreads_book_id", flat=True
            )
        ) | set(
            Book.objects.filter(ratings__member=member).values_list(
                "goodreads_book_id", flat=True
            )
        )
    ranked, relaxed = rank_books(answers, exclude_book_ids=seen - {None}, n=n)
    books = Book.objects.in_bulk(
        [book_id for book_id, _ in ranked], field_name="goodreads_book_id"
    )
    picks = [(books[book_id], p) for book_id, p in ranked if book_id in books]
    return picks, relaxed
