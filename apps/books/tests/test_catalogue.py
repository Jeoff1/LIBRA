from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.books import catalogue
from apps.books.models import Book
from apps.members.models import Member

PASSWORD = "shelf-reader-2026"


def make_books():
    """Created in popularity order, like import_books."""
    return [
        Book.objects.create(
            title="Zebra Days",
            authors="A",
            tags="fantasy, magic",
            average_rating=Decimal("3.90"),
            publication_year=1990,
        ),
        Book.objects.create(
            title="Apple Tales",
            authors="B",
            tags="romance, ya",
            average_rating=Decimal("4.50"),
            publication_year=2010,
        ),
        Book.objects.create(
            title="Mango Mystery",
            authors="C",
            tags="mystery, crime",
            average_rating=Decimal("4.10"),
            publication_year=None,
            available_copies=0,
        ),
    ]


def titles(response):
    return [book.title for book in response.context["page_obj"].object_list]


class CatalogueTests(TestCase):
    def setUp(self):
        self.zebra, self.apple, self.mango = make_books()

    def test_sorts(self):
        books = Book.objects.all()
        cases = {
            "popular": [self.zebra, self.apple, self.mango],
            "rating": [self.apple, self.mango, self.zebra],
            "newest": [self.apple, self.zebra, self.mango],  # no year goes last
            "title": [self.apple, self.mango, self.zebra],
            "nonsense": [self.zebra, self.apple, self.mango],
        }
        for key, expected in cases.items():
            with self.subTest(sort=key):
                self.assertEqual(list(catalogue.sort_books(books, key)), expected)

    def test_genre_filter_matches_whole_tags(self):
        books = Book.objects.all()
        self.assertEqual(list(catalogue.filter_genre(books, "fantasy")), [self.zebra])
        # "ya" is a young-adult tag, but must not match inside "fantasy".
        self.assertEqual(
            list(catalogue.filter_genre(books, "young_adult")), [self.apple]
        )
        self.assertEqual(catalogue.filter_genre(books, "nope").count(), 3)

    def test_book_genres(self):
        self.assertEqual(
            catalogue.book_genres(self.apple),
            [("romance", "Romance"), ("young_adult", "Young adult")],
        )


class MemberBrowseTests(TestCase):
    def setUp(self):
        self.zebra, self.apple, self.mango = make_books()
        user = get_user_model().objects.create_user("ann", password=PASSWORD)
        Member.objects.create(name="Ann Lee", email="ann@example.com", user=user)
        self.client.force_login(user)
        self.url = reverse("my_book_list")

    def test_most_popular_first_by_default(self):
        response = self.client.get(self.url)
        self.assertEqual(
            titles(response), ["Zebra Days", "Apple Tales", "Mango Mystery"]
        )
        self.assertContains(response, '<option value="popular" selected>')

    def test_sort_genre_and_available_together(self):
        response = self.client.get(self.url, {"sort": "title"})
        self.assertEqual(
            titles(response), ["Apple Tales", "Mango Mystery", "Zebra Days"]
        )
        response = self.client.get(self.url, {"genre": "mystery"})
        self.assertEqual(titles(response), ["Mango Mystery"])
        self.assertContains(response, "1 Mystery &amp; thriller book")
        response = self.client.get(self.url, {"genre": "mystery", "available": "1"})
        self.assertEqual(titles(response), [])
        self.assertContains(response, "Clear filters")

    def test_genre_chips_keep_the_other_filters(self):
        response = self.client.get(self.url, {"q": "a", "sort": "rating"})
        self.assertContains(response, 'href="?q=a&amp;sort=rating&amp;genre=fantasy"')

    def test_book_page_links_its_genres(self):
        response = self.client.get(reverse("my_book_detail", args=[self.apple.pk]))
        self.assertContains(response, f'href="{self.url}?genre=romance"')
        self.assertContains(response, "Young adult")
        self.assertNotContains(response, ">ya<")  # raw tags aren't shown

    def test_mobile_tab_bar_and_skip_link(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'class="skip-link" href="#main"')
        self.assertContains(response, 'aria-label="Quick menu"')
        self.assertContains(
            response,
            f'class="active" aria-current="page" href="{self.url}"',
        )


class LibrarianBooksTests(TestCase):
    def setUp(self):
        make_books()
        librarian = get_user_model().objects.create_user(
            "lib", password=PASSWORD, is_staff=True
        )
        self.client.force_login(librarian)

    def test_genre_and_sort(self):
        url = reverse("book_list")
        self.assertEqual(
            titles(self.client.get(url)), ["Zebra Days", "Apple Tales", "Mango Mystery"]
        )
        response = self.client.get(url, {"genre": "romance", "sort": "rating"})
        self.assertEqual(titles(response), ["Apple Tales"])
        self.assertContains(response, '<option value="romance" selected>')
