import math

import pandas as pd
from django.test import SimpleTestCase

from apps.taste.features import (
    ANY_ERA,
    CLASSIC,
    EITHER_POPULARITY,
    FEATURES,
    MODERN,
    RECENT,
    SERIES,
    STANDALONE,
    add_matches,
    era_of,
    is_collection,
    is_english,
    reader_row,
    series_number,
)

from .helpers import build_table


class TitleRuleTests(SimpleTestCase):
    def test_series_number(self):
        cases = {
            "The Hunger Games (The Hunger Games, #1)": 1,
            "Fables, Vol. 10: The Good Prince": 10,
            "The Green Mile, Part 2: The Mouse on the Mile": 2,
            "Bleach, Volume 03": 3,
            "Seven Up (Stephanie Plum, #7.5)": 7.5,
            "The Way of Kings, Part 1 (The Stormlight Archive #1.1)": 1.1,
            "The Book Thief": None,
            "Catch-22": None,
        }
        for title, number in cases.items():
            with self.subTest(title=title):
                self.assertEqual(series_number(title), number)

    def test_collections(self):
        for title in [
            "The Complete Novels",
            "Mark of the Lion Trilogy",
            "Carrie / 'Salem's Lot / The Shining",
            "The Annotated Sherlock Holmes (2 Volume Set)",
            "A Song of Ice and Fire (A Song of Ice and Fire, #1-5)",
        ]:
            with self.subTest(title=title):
                self.assertTrue(is_collection(title))
        self.assertFalse(is_collection("The Shining"))

    def test_english(self):
        self.assertTrue(is_english("eng"))
        self.assertTrue(is_english("en-GB"))
        self.assertTrue(is_english(math.nan))
        self.assertFalse(is_english("fre"))

    def test_era(self):
        self.assertEqual(era_of(1813), CLASSIC)
        self.assertEqual(era_of(-500), CLASSIC)
        self.assertEqual(era_of(1960), MODERN)
        self.assertEqual(era_of(math.nan), MODERN)
        self.assertEqual(era_of(2008), RECENT)


class BookTableTests(SimpleTestCase):
    def test_book_features(self):
        table = build_table()
        self.assertEqual(table.loc[101, "book_fantasy"], 1)
        self.assertEqual(table.loc[101, "book_romance"], 0)
        self.assertEqual(table.loc[301, "book_mystery"], 1)
        self.assertEqual(table.loc[301, "book_era"], CLASSIC)
        self.assertEqual(table.loc[401, "book_series"], 1)
        self.assertEqual(table.loc[401, "later_volume"], 0)
        self.assertEqual(table.loc[402, "later_volume"], 1)
        self.assertEqual(table.loc[403, "collection"], 1)
        self.assertEqual(table.loc[404, "english"], 0)
        self.assertEqual(table.loc[405, "book_comics"], 1)


class MatchFeatureTests(SimpleTestCase):
    def test_rows_come_out_in_training_order_with_matches(self):
        table = build_table()
        reader = reader_row(["fantasy", "mystery"], SERIES, ANY_ERA, EITHER_POPULARITY)
        rows = add_matches(table.assign(**reader))
        self.assertEqual(list(rows.columns), FEATURES)
        self.assertEqual(rows.loc[101, "genre_matches"], 1)
        self.assertEqual(rows.loc[201, "genre_matches"], 0)
        self.assertEqual(rows.loc[401, "series_match"], 1)  # wants a series, is one
        self.assertEqual(rows.loc[101, "series_match"], 0)
        self.assertTrue((rows["era_match"] == 1).all())  # any era

    def test_standalone_wish(self):
        reader = reader_row(["fantasy"], STANDALONE, ANY_ERA, EITHER_POPULARITY)
        row = pd.DataFrame([{**reader, **build_table().loc[101].to_dict()}])
        self.assertEqual(add_matches(row).loc[0, "series_match"], 1)
