from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.books import urls as book_urls
from apps.books.models import Book
from apps.loans import urls as loan_urls
from apps.loans.models import Loan, Rating
from apps.members import urls as member_urls
from apps.members.models import Member

PASSWORD = "shelf-reader-2026"


def make_member_with_login(name, username):
    user = get_user_model().objects.create_user(username, password=PASSWORD)
    return Member.objects.create(name=name, email=f"{username}@example.com", user=user)


def librarian_urls():
    """Every page in the books, members and loans apps."""
    for module in (book_urls, member_urls, loan_urls):
        for pattern in module.urlpatterns:
            kwargs = {"pk": 1} if "pk" in pattern.pattern.converters else {}
            yield reverse(pattern.name, kwargs=kwargs)


class MemberLoginTests(TestCase):
    def test_member_logs_in_and_lands_on_their_dashboard(self):
        make_member_with_login("Ann Lee", "ann")
        response = self.client.post(
            reverse("login"), {"username": "ann", "password": PASSWORD}, follow=True
        )
        self.assertEqual(response.redirect_chain[-1][0], reverse("my_dashboard"))
        self.assertContains(response, "Ann")
        self.assertContains(response, "Member")
        self.assertNotContains(response, "Lend a book")

    def test_member_gets_403_on_every_librarian_page(self):
        make_member_with_login("Ann Lee", "ann")
        self.client.login(username="ann", password=PASSWORD)
        for url in librarian_urls():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)

    def test_librarian_still_reaches_librarian_pages(self):
        librarian = get_user_model().objects.create_user(
            "lib", password=PASSWORD, is_staff=True
        )
        self.client.force_login(librarian)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("member_list")).status_code, 200)

    def test_member_pages_need_a_member(self):
        url = reverse("my_dashboard")
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")
        librarian = get_user_model().objects.create_user(
            "lib", password=PASSWORD, is_staff=True
        )
        self.client.force_login(librarian)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_member_can_change_their_password(self):
        make_member_with_login("Ann Lee", "ann")
        self.client.login(username="ann", password=PASSWORD)
        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": "a-brand-new-pass-77",
                "new_password2": "a-brand-new-pass-77",
            },
            follow=True,
        )
        self.assertContains(response, "Your password has been changed.")
        self.client.logout()
        self.assertTrue(
            self.client.login(username="ann", password="a-brand-new-pass-77")
        )


class MemberDashboardTests(TestCase):
    def setUp(self):
        self.ann = make_member_with_login("Ann Lee", "ann")
        self.bob = Member.objects.create(name="Bob Cruz", email="bob@example.com")
        self.dune = Book.objects.create(title="Dune", authors="Frank Herbert")
        self.emma = Book.objects.create(title="Emma", authors="Jane Austen")
        self.secret = Book.objects.create(title="Bob's book", authors="X")
        month_ago = timezone.localdate() - timedelta(days=30)
        Loan.borrow(self.ann, self.dune, borrow_date=month_ago)  # overdue
        Loan.borrow(self.ann, self.emma).mark_returned()
        Rating.objects.create(member=self.ann, book=self.emma, score=5)
        Loan.borrow(self.bob, self.secret)
        self.client.login(username="ann", password=PASSWORD)

    def test_dashboard_shows_only_my_loans_and_ratings(self):
        response = self.client.get(reverse("my_dashboard"))
        self.assertEqual(
            list(response.context["on_loan"]), [self.ann.loans.get(book=self.dune)]
        )
        self.assertEqual(response.context["overdue"], 1)
        self.assertContains(response, "Emma")
        self.assertNotContains(response, "Bob")
        # The library-wide overdue badge is for librarians only.
        self.assertNotIn("overdue_count", response.context)

    def test_no_top_search_bar_for_members(self):
        # Members search on Browse books; the top bar is only the phone menu.
        for name in ("my_dashboard", "my_loan_list", "my_due_list", "my_book_list"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertNotContains(response, "topbar-search")
                self.assertContains(response, '<header class="topbar d-lg-none">')

    def test_librarians_keep_the_top_search_bar(self):
        librarian = get_user_model().objects.create_user(
            "lib", password=PASSWORD, is_staff=True
        )
        self.client.force_login(librarian)
        response = self.client.get(reverse("loan_overdue"))
        self.assertContains(response, "topbar-search")
        self.assertContains(response, '<header class="topbar">')
        # Not on the dashboard, nor on pages with their own search box.
        for name in (
            "dashboard",
            "book_list",
            "member_list",
            "loan_list",
            "rating_list",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertNotContains(response, "topbar-search")
                self.assertContains(response, "Lend a book")

    def test_book_page_hides_other_members(self):
        response = self.client.get(reverse("my_book_detail", args=[self.secret.pk]))
        self.assertContains(response, "All copies on loan")
        self.assertNotContains(response, "Bob Cruz")
        self.assertNotContains(response, reverse("book_update", args=[self.secret.pk]))

        response = self.client.get(reverse("my_book_detail", args=[self.dune.pk]))
        self.assertContains(response, "You have this book")

    def test_catalogue_search_and_available_filter(self):
        response = self.client.get(reverse("my_book_list"), {"q": "austen"})
        self.assertEqual(list(response.context["page_obj"]), [self.emma])

        response = self.client.get(reverse("my_book_list"), {"available": "1"})
        self.assertEqual(list(response.context["page_obj"]), [self.emma])


class MemberLoanPagesTests(TestCase):
    """The My loans and Due dates pages, and the sidebar's overdue badge."""

    def setUp(self):
        self.ann = make_member_with_login("Ann Lee", "ann")
        bob = Member.objects.create(name="Bob Cruz", email="bob@example.com")
        today = timezone.localdate()
        self.late = Loan.borrow(
            self.ann, Book.objects.create(title="Late one", authors="A"),
            borrow_date=today - timedelta(days=20),
        )  # fmt: skip
        self.soon = Loan.borrow(
            self.ann, Book.objects.create(title="Soon one", authors="A"),
            borrow_date=today - timedelta(days=12),
        )  # fmt: skip
        self.fresh = Loan.borrow(
            self.ann, Book.objects.create(title="Fresh one", authors="A")
        )
        self.returned = Loan.borrow(
            self.ann, Book.objects.create(title="Read one", authors="A")
        )
        self.returned.mark_returned()
        Loan.borrow(bob, Book.objects.create(title="Bob's book", authors="B"))
        self.client.login(username="ann", password=PASSWORD)

    def test_my_loans_lists_only_my_loans(self):
        response = self.client.get(reverse("my_loan_list"))
        self.assertEqual(
            list(response.context["on_loan"]), [self.late, self.soon, self.fresh]
        )
        self.assertEqual(list(response.context["page_obj"]), [self.returned])
        self.assertEqual(response.context["total"], 4)
        self.assertNotContains(response, "Bob")

    def test_due_dates_are_grouped(self):
        response = self.client.get(reverse("my_due_list"))
        groups = {title: loans for title, _, loans in response.context["groups"]}
        self.assertEqual(
            list(groups.values()), [[self.late], [self.soon], [self.fresh]]
        )
        self.assertContains(response, "6d late")
        self.assertContains(response, "Due in 2d")
        self.assertNotContains(response, "Read one")
        self.assertNotContains(response, "Bob")

    def test_sidebar_links_and_my_overdue_badge(self):
        response = self.client.get(reverse("my_dashboard"))
        self.assertContains(response, reverse("my_loan_list"))
        self.assertContains(response, reverse("my_due_list"))
        self.assertEqual(response.context["my_overdue_count"], 1)

    def test_nothing_due(self):
        Loan.objects.filter(member=self.ann, return_date__isnull=True).delete()
        response = self.client.get(reverse("my_due_list"))
        self.assertContains(response, "nothing is due")
