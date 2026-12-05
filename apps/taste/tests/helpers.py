"""A tiny taste model for tests, trained in a temporary ml_models folder."""

import shutil
import tempfile

import joblib
import numpy as np
import pandas as pd
from django.test import override_settings
from sklearn.ensemble import RandomForestClassifier

from apps.books.models import Book
from apps.taste.features import FEATURES, GENRES, add_matches, book_table, reader_row
from apps.taste.predictor import MODEL_FILENAME

# goodreads_book_id: (title, tags, year, language)
BOOKS = {}
for i in range(1, 13):
    BOOKS[100 + i] = (f"Dragon Tale {i}", ["fantasy", "magic"], 2005, "eng")
    BOOKS[200 + i] = (f"Love Story {i}", ["romance"], 1990, "eng")
    BOOKS[300 + i] = (f"Who Did It {i}", ["mystery", "crime"], 1930, "en-US")
BOOKS.update(
    {
        401: ("Wizard School (Wizards, #1)", ["fantasy"], 2001, "eng"),
        402: ("Wizard Exams (Wizards, #2)", ["fantasy"], 2002, "eng"),
        403: ("The Complete Dragon Tales", ["fantasy"], 2010, "eng"),
        404: ("Drache und Zauber", ["fantasy"], 2011, "ger"),
        405: ("Dragon Comic, Vol. 1", ["fantasy", "comics"], 2012, "eng"),
        406: ("An Old Fairy Story", ["fantasy"], 1910, "eng"),
    }
)


def make_books():
    """The BOOKS above, in the database."""
    return {
        book_id: Book.objects.create(
            goodreads_book_id=book_id,
            title=title,
            authors="A. Writer",
            publication_year=year,
            language_code=language,
            tags=", ".join(tags),
        )
        for book_id, (title, tags, year, language) in BOOKS.items()
    }


def build_table():
    books = pd.DataFrame(
        [
            {
                "goodreads_book_id": book_id,
                "title": title,
                "publication_year": year,
                "language_code": language,
                "ratings_count": 1000 - i,
                "average_rating": 4.0,
            }
            for i, (book_id, (title, _tags, year, language)) in enumerate(BOOKS.items())
        ]
    )
    tags = pd.Series({book_id: info[1] for book_id, info in BOOKS.items()})
    return book_table(books, tags)


def train_tiny_model(folder):
    """Train a small forest on random readers and save it like train_taste_model."""
    table = build_table()
    rng = np.random.default_rng(0)
    rows = []
    for _ in range(300):
        genres = list(rng.choice(list(GENRES), size=2, replace=False))
        reader = reader_row(genres, rng.integers(3), rng.integers(4), rng.integers(3))
        book = table.iloc[rng.integers(len(table))]
        rows.append({**reader, **book.to_dict()})
    X = add_matches(pd.DataFrame(rows))
    y = (X["genre_matches"] > 0).astype(int)  # readers like books in their genres
    model = RandomForestClassifier(n_estimators=5, random_state=0).fit(X, y)
    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
            "books": table,
            "accuracy": 1.0,
            "baseline": 0.5,
        },
        f"{folder}/{MODEL_FILENAME}",
    )


class TasteModelMixin:
    """Run each test with a freshly trained tiny model (and its books)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ml_folder = tempfile.mkdtemp()
        train_tiny_model(cls.ml_folder)
        cls._settings = override_settings(ML_MODELS_DIR=cls.ml_folder)
        cls._settings.enable()

    @classmethod
    def tearDownClass(cls):
        cls._settings.disable()
        shutil.rmtree(cls.ml_folder, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.books = make_books()
