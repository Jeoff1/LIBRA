import joblib
from django.test import TestCase, override_settings

from apps.loans.models import Loan, Rating
from apps.members.models import Member
from apps.taste import predictor
from apps.taste.features import (
    ANY_ERA,
    CLASSIC,
    EITHER_POPULARITY,
    EITHER_SERIES,
    SERIES,
)

from .helpers import BOOKS, TasteModelMixin


def answers(genres, series=EITHER_SERIES, era=ANY_ERA, popularity=EITHER_POPULARITY):
    return {
        "genres": genres,
        "wants_series": series,
        "wants_era": era,
        "wants_popularity": popularity,
    }


def genre_of(book_id):
    return BOOKS[book_id][1][0]


class RankBooksTests(TasteModelMixin, TestCase):
    def test_picks_come_from_the_chosen_genre(self):
        picks, relaxed = predictor.rank_books(answers(["romance"]), n=5)
        self.assertEqual(len(picks), 5)
        self.assertEqual(relaxed, [])
        self.assertTrue(all(genre_of(book_id) == "romance" for book_id, _ in picks))
        self.assertTrue(all(0 <= p <= 1 for _, p in picks))

    def test_later_volumes_collections_foreign_and_comics_are_left_out(self):
        picks, _ = predictor.rank_books(answers(["fantasy"]), n=30)
        ids = {book_id for book_id, _ in picks}
        self.assertIn(401, ids)  # Wizards #1
        self.assertNotIn(402, ids)  # Wizards #2
        self.assertNotIn(403, ids)  # The Complete Dragon Tales
        self.assertNotIn(404, ids)  # in German
        self.assertNotIn(405, ids)  # a comic

    def test_comics_are_suggested_when_chosen(self):
        picks, _ = predictor.rank_books(answers(["comics"]), n=1)
        self.assertEqual(picks[0][0], 405)

    def test_answers_are_relaxed_when_too_few_books_match(self):
        # Only one fantasy book is from before 1950, and only one is a series.
        picks, relaxed = predictor.rank_books(
            answers(["fantasy"], series=SERIES, era=CLASSIC), n=3
        )
        self.assertEqual(len(picks), 3)
        self.assertIn("when it was written", relaxed)
        self.assertNotIn("genre", relaxed)

    def test_two_genres_take_turns(self):
        picks, _ = predictor.rank_books(answers(["fantasy", "mystery"]), n=6)
        genres = [genre_of(book_id) for book_id, _ in picks]
        self.assertEqual(genres.count("fantasy"), 3)
        self.assertEqual(genres.count("mystery"), 3)
        self.assertNotEqual(genres[0], genres[1])

    def test_suggest_leaves_out_books_the_member_has_read(self):
        member = Member.objects.create(name="Ann Lee", email="ann@example.com")
        Loan.objects.create(member=member, book=self.books[201])
        Rating.objects.create(member=member, book=self.books[202], score=5)
        # 12 romance books, 2 already read: the other 10 are suggested.
        picks, _ = predictor.suggest(answers(["romance"]), member=member, n=10)
        suggested = {book.goodreads_book_id for book, _ in picks}
        self.assertEqual(suggested, set(range(203, 213)))
        self.assertNotIn(201, suggested)
        self.assertNotIn(202, suggested)


class NotTrainedTests(TestCase):
    def test_no_model_file_means_no_picks(self):
        with override_settings(ML_MODELS_DIR="no-such-folder"):
            self.assertFalse(predictor.is_trained())
            self.assertEqual(predictor.rank_books(answers(["fantasy"])), ([], []))


class OldModelTests(TasteModelMixin, TestCase):
    def test_a_model_trained_on_other_features_is_ignored(self):
        path = predictor.model_path()
        bundle = joblib.load(path)
        bundle["features"] = bundle["features"][:-1]
        joblib.dump(bundle, path)
        self.assertFalse(predictor.is_trained())
