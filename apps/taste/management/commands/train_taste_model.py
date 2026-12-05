"""Train the "Can't decide?" taste model, following the W8-10 lesson's train.py.

1. Load the dataset: books, their tags, and readers' 1-5 star ratings.
2. Build the features. Each reader's ratings are split in two halves:
   - the first half shows their taste (the genres of the books they rated
     4-5, whether those were series, classics, bestsellers...), the same
     things the quiz asks;
   - the second half are the books to predict: did they rate it 4-5?
   Using separate halves means the model can't peek at the answer.
3. Split into training and test data, train a RandomForestClassifier,
   and print its accuracy on the test data.
4. Save the model, with the feature list and the book table, using joblib.
"""

import sys

import joblib
import numpy as np
import pandas as pd
from django.core.management.base import BaseCommand
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split

from apps.books.dataset import data_path, top_tags
from apps.taste.features import (
    ANY_ERA,
    BESTSELLER,
    EITHER_POPULARITY,
    EITHER_SERIES,
    FEATURES,
    GENRES,
    HIDDEN_GEM,
    MAX_GENRES,
    SERIES,
    STANDALONE,
    add_matches,
    book_table,
)
from apps.taste.predictor import model_path, rank_books

LIKED = 4  # a rating of 4 or 5 means the reader liked the book
MIN_RATINGS = 6  # readers with fewer ratings can't fill both halves
TRAINING_ROWS = 250_000  # enough to learn from; keeps training under a minute

# How a reader's favourite books become quiz-style answers.
GENRE_SHARE = 0.3  # a genre they enjoy: at least 30% of their favourites
MOSTLY = 0.6  # "mostly series", "mostly classics"...
RARELY = 0.2  # "rarely series"

# Example quizzes, printed after training as a sanity check.
EXAMPLES = [
    (
        "Fantasy, series, recent, bestsellers",
        {
            "genres": ["fantasy"],
            "wants_series": 2,
            "wants_era": 2,
            "wants_popularity": 2,
        },
    ),
    (
        "Classics, standalone, before 1950, either",
        {
            "genres": ["classics"],
            "wants_series": 0,
            "wants_era": 0,
            "wants_popularity": 1,
        },
    ),
    (
        "Mystery + horror, standalone, any time, hidden gems",
        {
            "genres": ["mystery", "horror"],
            "wants_series": 0,
            "wants_era": 3,
            "wants_popularity": 0,
        },
    ),
    (
        "Romance, either, any time, either",
        {
            "genres": ["romance"],
            "wants_series": 1,
            "wants_era": 3,
            "wants_popularity": 1,
        },
    ),
    (
        "Science fiction + non-fiction, standalone, recent, bestsellers",
        {
            "genres": ["scifi", "nonfiction"],
            "wants_series": 0,
            "wants_era": 2,
            "wants_popularity": 2,
        },
    ),
]


def read_books() -> pd.DataFrame:
    books = pd.read_csv(
        data_path("books.csv"),
        usecols=[
            "id",
            "book_id",
            "title",
            "original_publication_year",
            "ratings_count",
            "average_rating",
            "language_code",
        ],
    )
    return books.rename(
        columns={
            "book_id": "goodreads_book_id",
            "original_publication_year": "publication_year",
        }
    )


def reader_profiles(favourites: pd.DataFrame) -> pd.DataFrame:
    """Turn each reader's favourite books into the answers they'd give the quiz.

    `favourites` has one row per (user_id, book) the reader rated 4-5, with
    the book's columns. Returns one row per user_id with READER_FEATURES.
    """
    by_user = favourites.groupby("user_id")
    profiles = pd.DataFrame(index=by_user.size().index)

    shares = by_user[[f"book_{g}" for g in GENRES]].mean()
    top = shares.rank(axis=1, ascending=False, method="first") <= MAX_GENRES
    for genre in GENRES:
        column = f"book_{genre}"
        profiles[f"likes_{genre}"] = (
            (shares[column] >= GENRE_SHARE) & top[column]
        ).astype(int)

    series = by_user["book_series"].mean()
    profiles["wants_series"] = np.select(
        [series >= MOSTLY, series <= RARELY], [SERIES, STANDALONE], EITHER_SERIES
    )

    eras = pd.crosstab(favourites["user_id"], favourites["book_era"], normalize="index")
    profiles["wants_era"] = np.where(
        eras.max(axis=1) >= MOSTLY, eras.idxmax(axis=1), ANY_ERA
    )

    popularity = pd.crosstab(
        favourites["user_id"], favourites["book_popularity"], normalize="index"
    ).reindex(columns=[HIDDEN_GEM, BESTSELLER], fill_value=0)
    profiles["wants_popularity"] = np.select(
        [popularity[BESTSELLER] >= MOSTLY - 0.1, popularity[HIDDEN_GEM] >= MOSTLY],
        [BESTSELLER, HIDDEN_GEM],
        EITHER_POPULARITY,
    )
    return profiles


class Command(BaseCommand):
    help = (
        'Train the "Can\'t decide?" taste model (a RandomForestClassifier '
        "on goodbooks-10k ratings) and save it to ml_models/taste_model.pkl."
    )

    def handle(self, *args, **options):
        # Step 1: load the dataset.
        self.stdout.write("Reading CSVs...")
        books = read_books()
        table = book_table(books, top_tags())
        ratings = pd.read_csv(data_path("ratings.csv"))
        # ratings.csv's book_id is books.csv's 1-10000 `id` column.
        ratings["goodreads_book_id"] = ratings["book_id"].map(
            dict(zip(books["id"], books["goodreads_book_id"]))
        )
        counts = ratings.groupby("user_id")["rating"].transform("size")
        ratings = ratings[counts >= MIN_RATINGS]
        ratings = ratings.join(table, on="goodreads_book_id")

        # Step 2: each reader's taste from one half, the targets from the other.
        rng = np.random.default_rng(42)
        taste_half = rng.random(len(ratings)) < 0.5
        favourites = ratings[taste_half & (ratings["rating"] >= LIKED)]
        profiles = reader_profiles(favourites)

        rows = ratings[~taste_half]
        rows = rows[rows["user_id"].isin(profiles.index)]
        rows = rows.join(profiles, on="user_id")
        if len(rows) > TRAINING_ROWS:
            rows = rows.sample(TRAINING_ROWS, random_state=42)
        X = add_matches(rows)
        y = (rows["rating"] >= LIKED).astype(int)
        self.stdout.write(
            f"{len(X):,} examples from {rows['user_id'].nunique():,} readers, "
            f"{len(FEATURES)} features each."
        )

        # Step 3: split, train and test, as in the lesson.
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42
        )
        model = RandomForestClassifier(
            n_estimators=100,
            max_depth=12,
            min_samples_leaf=50,
            n_jobs=-1,
            random_state=42,
        )
        self.stdout.write("Training the RandomForestClassifier...")
        model.fit(X_train, y_train)
        predictions = model.predict(X_test)
        accuracy = accuracy_score(y_test, predictions)
        # Guessing "liked" every time is right this often; the model must beat it.
        baseline = max(y_test.mean(), 1 - y_test.mean())
        self.stdout.write(f"Accuracy: {accuracy:.2f}")
        self.stdout.write(f"Always guessing the most common answer: {baseline:.2f}")

        # Step 4: save the model with joblib.
        path = model_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model": model,
                "features": FEATURES,
                "books": table,
                "accuracy": accuracy,
                "baseline": baseline,
            },
            path,
            compress=3,
        )
        self.stdout.write(self.style.SUCCESS(f"Saved the taste model to {path}"))
        self.sanity_check(books)

    def sanity_check(self, books):
        # Some titles use characters the Windows console can't show.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        titles = dict(zip(books["goodreads_book_id"], books["title"]))
        for label, answers in EXAMPLES:
            picks, relaxed = rank_books(answers, n=5)
            self.stdout.write(f"\nQuiz: {label}")
            if relaxed:
                self.stdout.write(f"  (relaxed: {', '.join(relaxed)})")
            for rank, (book_id, p) in enumerate(picks, start=1):
                self.stdout.write(f"  {rank}. {titles[book_id]}  ({p:.0%})")
