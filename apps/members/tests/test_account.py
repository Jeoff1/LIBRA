from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.members.models import Member

PASSWORD = "shelf-reader-2026"


class MemberAccountTests(TestCase):
    """Librarians create, reset and remove members' logins."""

    def setUp(self):
        librarian = get_user_model().objects.create_user(
            "lib", password="pw", is_staff=True
        )
        self.client.force_login(librarian)
        self.member = Member.objects.create(name="Ann Lee", email="ann@example.com")
        self.url = reverse("member_account", args=[self.member.pk])

    def create_login(self):
        return self.client.post(
            self.url,
            {"username": "ann", "password1": PASSWORD, "password2": PASSWORD},
        )

    def test_librarian_gives_member_a_login(self):
        self.assertContains(self.client.get(self.url), 'value="ann@example.com"')
        response = self.create_login()
        self.assertRedirects(response, self.member.get_absolute_url())

        self.member.refresh_from_db()
        self.assertEqual(self.member.user.username, "ann")
        self.assertFalse(self.member.user.is_staff)
        self.client.logout()
        self.assertTrue(self.client.login(username="ann", password=PASSWORD))

    def test_weak_password_is_rejected(self):
        response = self.client.post(
            self.url, {"username": "ann", "password1": "123", "password2": "123"}
        )
        self.assertEqual(response.status_code, 200)
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)

    def test_librarian_sets_a_new_password(self):
        self.create_login()
        self.client.post(
            self.url,
            {"new_password1": "fresh-start-2027", "new_password2": "fresh-start-2027"},
        )
        self.client.logout()
        self.assertTrue(self.client.login(username="ann", password="fresh-start-2027"))

    def test_remove_login_keeps_the_member(self):
        self.create_login()
        self.client.post(reverse("member_account_remove", args=[self.member.pk]))
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)
        self.assertFalse(get_user_model().objects.filter(username="ann").exists())

    def test_deleting_a_member_deletes_their_login(self):
        self.create_login()
        self.client.post(reverse("member_delete", args=[self.member.pk]))
        self.assertFalse(get_user_model().objects.filter(username="ann").exists())

    def test_librarian_logins_cannot_be_changed_here(self):
        boss = get_user_model().objects.create_user(
            "boss", password=PASSWORD, is_staff=True
        )
        self.member.user = boss
        self.member.save()
        self.client.post(
            self.url,
            {"new_password1": "fresh-start-2027", "new_password2": "fresh-start-2027"},
        )
        self.client.post(reverse("member_account_remove", args=[self.member.pk]))
        boss.refresh_from_db()
        self.assertTrue(boss.check_password(PASSWORD))
