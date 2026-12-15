import re
import smtplib
import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.members import login_codes
from apps.members.models import Member

PASSWORD = "shelf-reader-2026"


class LoginTestCase(TestCase):
    def setUp(self):
        librarian = get_user_model().objects.create_user(
            "lib", password="pw", is_staff=True
        )
        self.client.force_login(librarian)
        self.member = Member.objects.create(name="Ann Lee", email="ann@example.com")
        self.url = reverse("member_account", args=[self.member.pk])

    def send_code(self, email="ann@example.com"):
        mail.outbox.clear()
        response = self.client.post(self.url, {"action": "send", "email": email})
        return response

    def last_code(self):
        return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)

    def post_code(self, code, username="ann", password=PASSWORD):
        return self.client.post(
            self.url,
            {
                "action": "create",
                "code": code,
                "username": username,
                "password1": password,
                "password2": password,
            },
        )

    def create_login(self, email="ann@example.com"):
        self.send_code(email)
        return self.post_code(self.last_code())


class MemberAccountTests(LoginTestCase):
    """Librarians create, reset and remove members' logins."""

    def test_librarian_gives_member_a_login(self):
        self.assertContains(self.client.get(self.url), 'value="ann@example.com"')
        response = self.create_login()
        self.assertRedirects(response, self.member.get_absolute_url())

        self.member.refresh_from_db()
        self.assertEqual(self.member.user.username, "ann")
        self.assertEqual(self.member.user.email, "ann@example.com")
        self.assertFalse(self.member.user.is_staff)
        self.client.logout()
        self.assertTrue(self.client.login(username="ann", password=PASSWORD))

    def test_weak_password_is_rejected(self):
        self.send_code()
        response = self.post_code(self.last_code(), password="123")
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


class LoginCodeTests(LoginTestCase):
    """A member's login is only made with the code emailed to them."""

    def test_code_is_emailed_to_the_member(self):
        response = self.send_code()
        self.assertRedirects(response, self.url)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["ann@example.com"])
        code = self.last_code()
        self.assertIn(code, email.subject)
        html, mimetype = email.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn(code, html)
        self.assertIn("Hello Ann Lee", html)
        # The page now asks for the code, and says where it went.
        page = self.client.get(self.url)
        self.assertContains(
            page, "We emailed a 6-digit code to <strong>ann@example.com"
        )
        self.assertContains(page, 'name="code"')

    def test_code_is_not_kept_in_the_session(self):
        self.send_code()
        self.assertNotIn(self.last_code(), str(dict(self.client.session)))

    def test_no_login_without_a_code(self):
        response = self.post_code("")
        self.assertRedirects(response, self.url)  # back to step 1
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)

    def test_wrong_code_is_rejected(self):
        self.send_code()
        wrong = "000000" if self.last_code() != "000000" else "111111"
        response = self.post_code(wrong)
        self.assertContains(response, "That code isn&#x27;t right. 4 tries left.")
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)

    def test_too_many_wrong_codes_need_a_new_code(self):
        self.send_code()
        code = self.last_code()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(login_codes.MAX_ATTEMPTS):
            response = self.post_code(wrong)
        self.assertRedirects(response, self.url)
        # Even the right code no longer works.
        self.post_code(code)
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)

    def test_expired_code_is_rejected(self):
        self.send_code()
        code = self.last_code()
        later = time.time() + login_codes.CODE_MINUTES * 60 + 1
        with mock.patch("apps.members.login_codes.time.time", return_value=later):
            response = self.post_code(code)
        self.assertRedirects(response, self.url)
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)

    def test_code_accepts_spaces(self):
        self.send_code()
        code = self.last_code()
        self.post_code(f"{code[:3]} {code[3:]}")
        self.member.refresh_from_db()
        self.assertIsNotNone(self.member.user)

    def test_new_email_is_saved_on_the_member(self):
        self.create_login("Ann.Lee@Example.com")
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, "ann.lee@example.com")
        self.assertEqual(self.member.user.email, "ann.lee@example.com")

    def test_email_of_another_member_is_refused(self):
        Member.objects.create(name="Bo", email="bo@example.com")
        response = self.send_code("bo@example.com")
        self.assertContains(response, "Another member already uses this email.")
        self.assertEqual(mail.outbox, [])

    def test_email_of_another_login_is_refused(self):
        get_user_model().objects.create_user("x", email="taken@example.com")
        response = self.send_code("taken@example.com")
        self.assertContains(response, "Another login already uses this email.")
        self.assertEqual(mail.outbox, [])

    def test_resend_waits_a_minute_then_sends_a_new_code(self):
        self.send_code()
        first = self.last_code()
        self.client.post(self.url, {"action": "resend"})
        self.assertEqual(len(mail.outbox), 1)  # too soon

        later = time.time() + login_codes.RESEND_SECONDS + 1
        with mock.patch("apps.members.login_codes.time.time", return_value=later):
            self.client.post(self.url, {"action": "resend"})
            self.assertEqual(len(mail.outbox), 2)
            second = self.last_code()
            if first != second:  # a 1-in-a-million chance they match
                self.post_code(first)
                self.member.refresh_from_db()
                self.assertIsNone(self.member.user)
            self.post_code(second)
        self.member.refresh_from_db()
        self.assertIsNotNone(self.member.user)

    def test_use_a_different_email_starts_again(self):
        self.send_code()
        self.client.post(self.url, {"action": "restart"})
        self.assertContains(self.client.get(self.url), 'name="email"')

    def test_email_failure_is_shown_and_nothing_is_saved(self):
        with mock.patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=smtplib.SMTPAuthenticationError(535, b"bad login"),
        ):
            with self.assertLogs("apps.members.views", "ERROR"):
                response = self.send_code()
        self.assertContains(response, "LIBRA couldn&#x27;t send the email.")
        self.assertIsNone(login_codes.pending(response.wsgi_request, self.member))
