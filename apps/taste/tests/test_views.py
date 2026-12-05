from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.members.models import Member
from apps.taste.features import ANY_ERA, EITHER_POPULARITY, EITHER_SERIES, RECENT
from apps.taste.models import TastePrediction

from .helpers import TasteModelMixin

PASSWORD = "shelf-reader-2026"
MODAL = 'data-bs-target="#tasteQuizModal"'


def quiz_data(genres=("fantasy",), series=EITHER_SERIES, era=ANY_ERA, **extra):
    return {
        "genres": list(genres),
        "wants_series": series,
        "wants_era": era,
        "wants_popularity": EITHER_POPULARITY,
        **extra,
    }


def make_member(name, username):
    user = get_user_model().objects.create_user(username, password=PASSWORD)
    return Member.objects.create(name=name, email=f"{username}@example.com", user=user)


class MemberQuizTests(TasteModelMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.ann = make_member("Ann Lee", "ann")
        self.client.force_login(self.ann.user)

    def test_quiz_page(self):
        response = self.client.get(reverse("my_taste_quiz"))
        self.assertContains(response, "Can't decide?")
        self.assertContains(response, "Which genres do you enjoy?")
        self.assertContains(response, "Find my book")
        self.assertNotContains(response, "just browsing")  # no member picker

    def test_catalogue_opens_the_quiz_in_a_modal(self):
        response = self.client.get(reverse("my_book_list"))
        self.assertContains(response, MODAL)
        self.assertContains(response, 'id="tasteQuizModal"')
        self.assertContains(response, f'action="{reverse("my_taste_quiz")}"')
        self.assertContains(response, "Which genres do you enjoy?")

    def test_quiz_is_not_on_the_dashboard_or_in_the_sidebar(self):
        response = self.client.get(reverse("my_dashboard"))
        self.assertNotContains(response, MODAL)
        self.assertNotContains(response, f'href="{reverse("my_taste_quiz")}"')

    def test_dashboard_shows_my_quiz_suggestions(self):
        response = self.client.get(reverse("my_dashboard"))
        self.assertContains(response, "For You")
        self.assertContains(response, "No suggestions yet.")
        self.assertNotContains(response, reverse("my_taste_history"))

        for genre in ("fantasy", "romance", "mystery", "scifi"):
            self.client.post(reverse("my_taste_quiz"), quiz_data(genres=[genre]))
        bob = make_member("Bob Ray", "bob")
        TastePrediction.objects.create(
            member=bob,
            genres="horror",
            wants_series=EITHER_SERIES,
            wants_era=ANY_ERA,
            wants_popularity=EITHER_POPULARITY,
        )
        mine = list(self.ann.taste_predictions.all())

        response = self.client.get(reverse("my_dashboard"))
        self.assertEqual(list(response.context["recent_picks"]), mine[:3])
        self.assertContains(response, f'href="{reverse("my_taste_history")}"')
        for prediction in mine[:3]:
            url = reverse("my_taste_result", args=[prediction.pk])
            self.assertContains(response, f'href="{url}"')
            self.assertContains(response, prediction.top_pick.book.title)
        self.assertNotContains(response, "Horror")  # Bob's quiz isn't shown

    def test_taking_the_quiz_saves_the_prediction_and_shows_it(self):
        response = self.client.post(
            reverse("my_taste_quiz"), quiz_data(era=RECENT), follow=True
        )
        prediction = TastePrediction.objects.get()
        self.assertRedirects(response, reverse("my_taste_result", args=[prediction.pk]))
        self.assertEqual(prediction.member, self.ann)
        self.assertEqual(prediction.asked_by, self.ann.user)
        self.assertEqual(prediction.genre_keys, ["fantasy"])
        self.assertEqual(prediction.wants_era, RECENT)
        picks = list(prediction.picks.all())
        self.assertGreater(len(picks), 5)
        self.assertEqual([p.rank for p in picks], list(range(1, len(picks) + 1)))
        self.assertContains(response, "Top pick")
        self.assertContains(response, picks[0].book.title)
        self.assertContains(response, "Show me others")

    def test_show_me_others_shows_the_next_five(self):
        self.client.post(reverse("my_taste_quiz"), quiz_data())
        prediction = TastePrediction.objects.get()
        url = reverse("my_taste_result", args=[prediction.pk])
        sixth = prediction.picks.get(rank=6).book.title
        self.assertNotContains(self.client.get(url), sixth)
        self.assertContains(self.client.get(url, {"round": 2}), sixth)
        self.assertEqual(self.client.get(url, {"round": "x"}).status_code, 200)

    def test_genre_limits(self):
        url = reverse("my_taste_quiz")
        too_many = quiz_data(genres=["fantasy", "romance", "mystery", "horror"])
        self.assertContains(self.client.post(url, too_many), "Pick up to 3 genres.")
        self.assertContains(
            self.client.post(url, quiz_data(genres=[])), "Pick at least one genre."
        )
        self.assertFalse(TastePrediction.objects.exists())

    def test_change_answers_starts_from_the_earlier_ones(self):
        self.client.post(reverse("my_taste_quiz"), quiz_data(genres=["romance"]))
        prediction = TastePrediction.objects.get()
        url = reverse("my_taste_result", args=[prediction.pk])
        response = self.client.get(url)
        self.assertContains(response, MODAL)
        self.assertContains(
            response, 'value="romance" class="btn-check" id="id_genres_2" checked'
        )

    def test_members_only_see_their_own_picks(self):
        bob = make_member("Bob Ng", "bob")
        self.client.force_login(bob.user)
        self.client.post(reverse("my_taste_quiz"), quiz_data())
        bobs = TastePrediction.objects.get()
        self.client.force_login(self.ann.user)
        url = reverse("my_taste_result", args=[bobs.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        history = self.client.get(reverse("my_taste_history"))
        self.assertContains(history, "0 suggestions")

    def test_history(self):
        self.client.post(reverse("my_taste_quiz"), quiz_data())
        response = self.client.get(reverse("my_taste_history"))
        self.assertContains(response, ">For You</h1>")
        self.assertContains(response, "1 suggestion<")
        self.assertContains(response, "Suggest another")
        self.assertContains(response, "Fantasy")

    def test_members_cannot_open_the_librarian_pages(self):
        self.client.post(reverse("my_taste_quiz"), quiz_data())
        pk = TastePrediction.objects.get().pk
        for url in (
            reverse("taste_quiz"),
            reverse("taste_result", args=[pk]),
            reverse("taste_history"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)


class LibrarianQuizTests(TasteModelMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.librarian = get_user_model().objects.create_user(
            "lib", password=PASSWORD, is_staff=True
        )
        self.client.force_login(self.librarian)
        self.ann = make_member("Ann Lee", "ann")

    def test_quiz_for_a_member(self):
        url = reverse("taste_quiz")
        page = self.client.get(url, {"member": self.ann.pk})
        self.assertContains(page, f'<option value="{self.ann.pk}" selected>')
        response = self.client.post(url, quiz_data(member=self.ann.pk))
        prediction = TastePrediction.objects.get()
        self.assertRedirects(response, reverse("taste_result", args=[prediction.pk]))
        self.assertEqual(prediction.member, self.ann)
        self.assertEqual(prediction.asked_by, self.librarian)
        result = self.client.get(response.url)
        self.assertContains(result, "Suggestions for Ann Lee")

    def test_quiz_without_a_member(self):
        self.client.post(reverse("taste_quiz"), quiz_data(genres=["mystery"]))
        prediction = TastePrediction.objects.get()
        self.assertIsNone(prediction.member)
        self.assertTrue(prediction.picks.exists())

    def test_librarians_see_everyones_picks(self):
        self.client.force_login(self.ann.user)
        self.client.post(reverse("my_taste_quiz"), quiz_data())
        prediction = TastePrediction.objects.get()
        self.client.force_login(self.librarian)
        self.assertContains(
            self.client.get(reverse("taste_result", args=[prediction.pk])),
            "Suggestions for Ann Lee",
        )
        history = self.client.get(reverse("taste_history"))
        self.assertContains(history, "Ann Lee")
        filtered = self.client.get(reverse("taste_history"), {"member": self.ann.pk})
        self.assertContains(filtered, "Suggestions for Ann Lee")
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, 'Latest "Can\'t decide?" suggestions')
        self.assertContains(dashboard, prediction.top_pick.book.title)

    def test_member_page_opens_the_quiz_for_that_member(self):
        response = self.client.get(reverse("member_detail", args=[self.ann.pk]))
        self.assertContains(response, MODAL)
        self.assertContains(response, f'action="{reverse("taste_quiz")}"')
        self.assertContains(response, f'<option value="{self.ann.pk}" selected>')

    def test_books_page_opens_the_quiz(self):
        response = self.client.get(reverse("book_list"))
        self.assertContains(response, MODAL)
        self.assertContains(response, "No member: just browsing")

    def test_quiz_is_not_on_the_dashboard_or_in_the_sidebar(self):
        response = self.client.get(reverse("dashboard"))
        self.assertNotContains(response, MODAL)
        self.assertNotContains(response, f'href="{reverse("taste_quiz")}"')

    def test_librarians_cannot_open_the_member_pages(self):
        self.assertEqual(self.client.get(reverse("my_taste_quiz")).status_code, 403)


@override_settings(ML_MODELS_DIR="no-such-folder")
class NotTrainedTests(TestCase):
    def test_quiz_explains_and_saves_nothing(self):
        ann = make_member("Ann Lee", "ann")
        self.client.force_login(ann.user)
        url = reverse("my_taste_quiz")
        self.assertContains(self.client.get(url), "isn't ready yet")
        self.client.post(url, quiz_data())
        self.assertFalse(TastePrediction.objects.exists())
