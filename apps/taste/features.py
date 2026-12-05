"""The taste model's features: one list, used by both training and the quiz.

Each row the model sees is one reader and one book:

- reader columns: the genres the reader enjoys, and whether they want
  standalone books or series, classics or recent books, bestsellers or
  hidden gems. In training these come from the reader's past ratings;
  in the "Can't decide?" quiz they come from the reader's answers.
- book columns: the book's genres, whether it's part of a series, when it
  was written, how popular it is and its average rating.
- match columns: how many of the reader's wishes the book meets.

The model then predicts: will this reader rate this book 4 or 5 stars?

As the lesson says, the feature order used for prediction must exactly
match the order used in training, so both use FEATURES below.
"""

import re

import numpy as np
import pandas as pd

# Each genre is a group of Goodreads tags (see Book.tags).
GENRES = {
    "fantasy": (
        "Fantasy",
        {
            "fantasy",
            "magic",
            "urban-fantasy",
            "high-fantasy",
            "epic-fantasy",
            "mythology",
            "paranormal",
            "supernatural",
            "vampires",
            "vampire",
        },
    ),
    "scifi": (
        "Science fiction",
        {
            "science-fiction",
            "sci-fi",
            "scifi",
            "sf",
            "dystopia",
            "dystopian",
            "post-apocalyptic",
        },
    ),
    "romance": (
        "Romance",
        {
            "romance",
            "contemporary-romance",
            "paranormal-romance",
            "historical-romance",
            "chick-lit",
            "chicklit",
            "new-adult",
        },
    ),
    "mystery": (
        "Mystery & thriller",
        {
            "mystery",
            "mysteries",
            "thriller",
            "thrillers",
            "crime",
            "suspense",
            "mystery-thriller",
            "mystery-suspense",
            "detective",
        },
    ),
    "horror": ("Horror", {"horror"}),
    "historical": (
        "Historical fiction",
        {"historical-fiction", "historical", "war", "wwii"},
    ),
    "classics": (
        "Classics & literary",
        {
            "classics",
            "classic",
            "literature",
            "literary-fiction",
            "american-literature",
        },
    ),
    "young_adult": (
        "Young adult",
        {"young-adult", "ya", "teen", "coming-of-age"},
    ),
    "children": (
        "Children's",
        {
            "childrens",
            "children",
            "children-s",
            "children-s-books",
            "childrens-books",
            "kids",
            "kids-books",
            "middle-grade",
            "picture-books",
            "picture-book",
        },
    ),
    "biography": (
        "Biography & memoir",
        {
            "biography",
            "biographies",
            "memoir",
            "memoirs",
            "autobiography",
            "biography-memoir",
        },
    ),
    "nonfiction": (
        "Non-fiction",
        {
            # Not "history" or "philosophy": many novels carry those tags too.
            "non-fiction",
            "nonfiction",
            "self-help",
            "self-improvement",
            "personal-development",
            "business",
        },
    ),
    "humor": ("Humour", {"humor", "humour", "funny", "comedy"}),
    "comics": (
        "Comics & graphic novels",
        {
            "graphic-novels",
            "graphic-novel",
            "graphic-novels-comics",
            "comics",
            "comic",
            "comics-graphic-novels",
            "comics-and-graphic-novels",
            "comic-books",
            "dc-comics",
            "marvel-comics",
            "manga",
            "mangas",
            "manga-comics",
            "manga-manhwa",
            "anime",
        },
    ),
}
GENRE_CHOICES = [(key, label) for key, (label, _tags) in GENRES.items()]
MAX_GENRES = 3

# The stand-ins for "length": the dataset has no page counts.
STANDALONE, EITHER_SERIES, SERIES = 0, 1, 2
SERIES_CHOICES = [
    (STANDALONE, "Standalone books"),
    (SERIES, "A series I can get into"),
    (EITHER_SERIES, "Either is fine"),
]

CLASSIC, MODERN, RECENT, ANY_ERA = 0, 1, 2, 3
CLASSIC_BEFORE, RECENT_FROM = 1950, 2000
ERA_CHOICES = [
    (CLASSIC, "Classics (before 1950)"),
    (MODERN, "Modern (1950–1999)"),
    (RECENT, "Recent (2000 onwards)"),
    (ANY_ERA, "Any time"),
]

HIDDEN_GEM, MIDDLE, BESTSELLER = 0, 1, 2
EITHER_POPULARITY = 1
BESTSELLER_TOP, HIDDEN_GEM_FROM = 1000, 5000  # rank by number of Goodreads ratings
POPULARITY_CHOICES = [
    (BESTSELLER, "Bestsellers everyone's reading"),
    (HIDDEN_GEM, "Hidden gems"),
    (EITHER_POPULARITY, "Either is fine"),
]

READER_FEATURES = [f"likes_{g}" for g in GENRES] + [
    "wants_series",
    "wants_era",
    "wants_popularity",
]
BOOK_FEATURES = [f"book_{g}" for g in GENRES] + [
    "book_series",
    "book_era",
    "book_popularity",
    "book_rating",
]
MATCH_FEATURES = ["genre_matches", "series_match", "era_match", "popularity_match"]
FEATURES = READER_FEATURES + BOOK_FEATURES + MATCH_FEATURES

# Series titles: "The Hunger Games (The Hunger Games, #1)", "Fables, Vol. 1",
# "The Green Mile, Part 2".
_SERIES_NUMBER = re.compile(
    r"#\s*(\d+(?:\.\d+)?)|\b(?:Part|Vol\.?|Volume|Book)\s+(\d+)\b"
)


# Omnibus editions: "The Complete Novels", "Mark of the Lion Trilogy",
# "Carrie / 'Salem's Lot / The Shining", "(2 Volume Set)", "(Series, #1-5)".
_COLLECTION = re.compile(
    r"\b(Complete|Collected|Collection|Box(ed)? Set|Volume Set|Omnibus|Trilogy|"
    r"Anthology|Works)\b| / |#\d+\s*-\s*\d+",
    re.IGNORECASE,
)


def is_collection(title: str) -> bool:
    return bool(_COLLECTION.search(title))


def is_english(language_code) -> bool:
    """Books with no language code are mostly English, so they count."""
    return pd.isna(language_code) or str(language_code).startswith("en")


def series_number(title: str):
    """The book's number in its series, or None for a standalone book.

    With several numbers, the highest counts: "The Way of Kings, Part 1
    (The Stormlight Archive #1.1)" is 1.1, a later part of book 1.
    """
    numbers = [float(a or b) for a, b in _SERIES_NUMBER.findall(title)]
    return max(numbers) if numbers else None


def era_of(year) -> int:
    if pd.isna(year) or CLASSIC_BEFORE <= year < RECENT_FROM:
        return MODERN
    return CLASSIC if year < CLASSIC_BEFORE else RECENT


def book_table(books: pd.DataFrame, tags: pd.Series) -> pd.DataFrame:
    """Every book's BOOK_FEATURES, indexed by goodreads_book_id.

    `books` needs goodreads_book_id, title, publication_year, ratings_count,
    average_rating and language_code; `tags` is dataset.top_tags().
    """
    table = pd.DataFrame(index=books["goodreads_book_id"].astype(int).to_numpy())
    book_tags = [set(tags.get(book_id, [])) for book_id in table.index]
    for genre, (_label, genre_tags) in GENRES.items():
        table[f"book_{genre}"] = [int(bool(t & genre_tags)) for t in book_tags]
    numbers = [series_number(title) for title in books["title"]]
    table["book_series"] = [int(number is not None) for number in numbers]
    table["book_era"] = [era_of(year) for year in books["publication_year"]]
    rank = books["ratings_count"].rank(ascending=False, method="first").to_numpy()
    table["book_popularity"] = np.select(
        [rank <= BESTSELLER_TOP, rank > HIDDEN_GEM_FROM],
        [BESTSELLER, HIDDEN_GEM],
        MIDDLE,
    )
    table["book_rating"] = books["average_rating"].fillna(0).round(2).to_numpy()
    # Not model features: rules for which books may be suggested at all
    # (see predictor.rank_books).
    table["later_volume"] = [int(bool(number and number > 1)) for number in numbers]
    table["collection"] = [int(is_collection(title)) for title in books["title"]]
    table["english"] = [int(is_english(code)) for code in books["language_code"]]
    return table


def reader_row(genres, wants_series, wants_era, wants_popularity) -> dict:
    """One reader's READER_FEATURES, from quiz answers or past ratings."""
    row = {f"likes_{g}": int(g in genres) for g in GENRES}
    row["wants_series"] = int(wants_series)
    row["wants_era"] = int(wants_era)
    row["wants_popularity"] = int(wants_popularity)
    return row


def add_matches(rows: pd.DataFrame) -> pd.DataFrame:
    """Add MATCH_FEATURES to rows that have the reader and book columns,
    and return the columns in FEATURES order."""
    rows = rows.copy()
    rows["genre_matches"] = sum(rows[f"likes_{g}"] * rows[f"book_{g}"] for g in GENRES)
    series = rows["wants_series"]
    rows["series_match"] = (
        (series == EITHER_SERIES)
        | ((series == SERIES) & (rows["book_series"] == 1))
        | ((series == STANDALONE) & (rows["book_series"] == 0))
    ).astype(int)
    rows["era_match"] = (
        (rows["wants_era"] == ANY_ERA) | (rows["wants_era"] == rows["book_era"])
    ).astype(int)
    rows["popularity_match"] = (
        (rows["wants_popularity"] == EITHER_POPULARITY)
        | (rows["wants_popularity"] == rows["book_popularity"])
    ).astype(int)
    return rows[FEATURES]
