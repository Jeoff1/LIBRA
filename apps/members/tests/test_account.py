import re
import smtplib
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.members import login_codes
from apps.members.models import Member, SetupCode

PASSWORD = "shelf-reader-2026"


def make_librarian(username="lib"):
    return get_user_model().objects.create_user(username, password="pw", is_staff=True)


class MemberAccountTests(TestCase):
    """Librarians give members a login with only their email, and manage it."""

    def setUp(self):
        self.client.force_login(make_librarian())
        self.member = Member.objects.create(name="Ann Lee", email="ann@example.com")
        self.url = reverse("member_account", args=[self.member.pk])

    def give_login(self, email="ann@example.com"):
        return self.client.post(self.url, {"email": email})

    def test_librarian_gives_a_login_with_only_the_email(self):
        self.assertContains(self.client.get(self.url), 'value="ann@example.com"')
        response = self.give_login()
        self.assertRedirects(response, self.member.get_absolute_url())

        self.member.refresh_from_db()
        user = self.member.user
        self.assertEqual(user.username, "ann@example.com")
        self.assertEqual(user.email, "ann@example.com")
        self.assertFalse(user.has_usable_password())  # the member chooses it
        self.assertFalse(user.is_staff)
        self.assertEqual(mail.outbox, [])  # the code goes when they log in
        self.assertContains(
            self.client.get(self.member.get_absolute_url()), "Login not set up yet"
        )

    def test_new_email_is_saved_on_the_member(self):
        self.give_login("Ann.Lee@Example.com")
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, "ann.lee@example.com")
        self.assertEqual(self.member.user.username, "ann.lee@example.com")

    def test_email_of_another_member_is_refused(self):
        Member.objects.create(name="Bo", email="bo@example.com")
        response = self.give_login("bo@example.com")
        self.assertContains(response, "Another member already uses this email.")
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)

    def test_email_of_another_login_is_refused(self):
        get_user_model().objects.create_user("taken@example.com")
        response = self.give_login("taken@example.com")
        self.assertContains(response, "Another login already uses this email.")

    def test_email_can_be_changed_before_the_login_is_set_up(self):
        self.give_login()
        user = Member.objects.get(pk=self.member.pk).user
        SetupCode.objects.create(user=user, digest="x", sent_at=timezone.now())
        self.assertContains(self.client.get(self.url), "Waiting for Ann Lee")

        self.give_login("ann.new@example.com")
        user.refresh_from_db()
        self.assertEqual(user.email, "ann.new@example.com")
        self.assertEqual(user.username, "ann.new@example.com")
        # The code sent to the old address no longer works.
        self.assertFalse(SetupCode.objects.filter(user=user).exists())

    def test_librarian_sets_a_new_password(self):
        user = get_user_model().objects.create_user("ann", password=PASSWORD)
        self.member.user = user
        self.member.save()
        self.client.post(
            self.url,
            {"new_password1": "fresh-start-2027", "new_password2": "fresh-start-2027"},
        )
        user.refresh_from_db()
        self.assertTrue(user.check_password("fresh-start-2027"))

    def test_remove_login_keeps_the_member(self):
        self.give_login()
        self.client.post(reverse("member_account_remove", args=[self.member.pk]))
        self.member.refresh_from_db()
        self.assertIsNone(self.member.user)
        self.assertFalse(
            get_user_model().objects.filter(username="ann@example.com").exists()
        )

    def test_deleting_a_member_deletes_their_login(self):
        self.give_login()
        self.client.post(reverse("member_delete", args=[self.member.pk]))
        self.assertFalse(
            get_user_model().objects.filter(username="ann@example.com").exists()
        )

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
        self.client.post(self.url, {"email": "boss@example.com"})
        self.client.post(reverse("member_account_remove", args=[self.member.pk]))
        boss.refresh_from_db()
        self.assertTrue(boss.check_password(PASSWORD))
        self.assertEqual(boss.username, "boss")


class SetupTestCase(TestCase):
    """A member whose login a librarian made, not set up yet."""

    def setUp(self):
        self.member = Member.objects.create(name="Ann Lee", email="ann@example.com")
        self.user = get_user_model().objects.create_user(
            "ann@example.com", email="ann@example.com"
        )
        self.user.set_unusable_password()
        self.user.save()
        self.member.user = self.user
        self.member.save()

    def start(self, login="ann@example.com", client=None):
        """Enter the email on the login page."""
        return (client or self.client).post(reverse("login"), {"login": login})

    def last_code(self):
        return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)

    def enter_code(self, code):
        return self.client.post(reverse("account_setup"), {"code": code})

    def choose_password(self, password=PASSWORD, confirm=None):
        return self.client.post(
            reverse("account_setup_password"),
            {"new_password1": password, "new_password2": confirm or password},
        )

    def wrong(self, code):
        return "000000" if code != "000000" else "111111"


class AccountSetupTests(SetupTestCase):
    def test_member_sets_up_their_account(self):
        response = self.start()
        self.assertRedirects(response, reverse("account_setup"))
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["ann@example.com"])
        code = self.last_code()
        self.assertIn(code, email.subject)
        html, mimetype = email.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn(code, html)
        self.assertIn("Hello Ann Lee", html)

        page = self.client.get(reverse("account_setup"))
        self.assertContains(
            page, "We emailed a 6-digit code to <strong>ann@example.com"
        )

        self.assertRedirects(self.enter_code(code), reverse("account_setup_password"))
        self.assertContains(
            self.client.get(reverse("account_setup_password")), "Confirm password"
        )
        response = self.choose_password()
        self.assertRedirects(response, reverse("my_dashboard"))

        # Logged in, and the code is used up.
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))
        self.assertFalse(SetupCode.objects.exists())

        # Next time: email, then password.
        self.client.logout()
        response = self.start()
        self.assertContains(response, "Enter your password to log in.")
        self.assertEqual(len(mail.outbox), 1)  # no new code
        response = self.client.post(
            reverse("login"), {"username": "ann@example.com", "password": PASSWORD}
        )
        self.assertRedirects(
            response, reverse("dashboard"), fetch_redirect_response=False
        )

    def test_email_is_not_case_sensitive(self):
        self.assertRedirects(self.start("ANN@Example.com"), reverse("account_setup"))

    def test_code_is_not_stored_as_is(self):
        self.start()
        code = self.last_code()
        self.assertNotEqual(SetupCode.objects.get().digest, code)
        self.assertNotIn(code, str(dict(self.client.session)))

    def test_wrong_code_is_rejected(self):
        self.start()
        response = self.enter_code(self.wrong(self.last_code()))
        self.assertContains(response, "That code isn&#x27;t right. 4 tries left.")
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())

    def test_too_many_wrong_codes_need_a_new_code(self):
        self.start()
        code = self.last_code()
        for _ in range(login_codes.MAX_ATTEMPTS):
            self.enter_code(self.wrong(code))
        response = self.enter_code(code)
        self.assertContains(response, "wrong too many times")

    def test_expired_code_is_rejected(self):
        self.start()
        later = timezone.now() + timedelta(minutes=login_codes.CODE_MINUTES, seconds=1)
        with mock.patch("apps.members.login_codes.timezone.now", return_value=later):
            response = self.enter_code(self.last_code())
        self.assertContains(response, "This code has expired")

    def test_code_accepts_spaces(self):
        self.start()
        code = self.last_code()
        response = self.enter_code(f"{code[:3]} {code[3:]}")
        self.assertRedirects(response, reverse("account_setup_password"))

    def test_passwords_must_match_and_be_strong(self):
        self.start()
        self.enter_code(self.last_code())
        self.assertEqual(
            self.choose_password(confirm="something-else-99").status_code, 200
        )
        self.assertEqual(self.choose_password("123").status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())

    def test_password_step_needs_the_code(self):
        # No setup started: back to the login page.
        self.assertRedirects(
            self.client.get(reverse("account_setup_password")), reverse("login")
        )
        # Setup started, code not entered yet: back to the code.
        self.start()
        self.assertRedirects(
            self.client.get(reverse("account_setup_password")),
            reverse("account_setup"),
        )
        self.assertEqual(self.choose_password().status_code, 302)
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())

    def test_resend_waits_a_minute_then_replaces_the_code(self):
        self.start()
        first = self.last_code()
        self.client.post(reverse("account_setup"), {"action": "resend"})
        self.assertEqual(len(mail.outbox), 1)  # too soon

        later = timezone.now() + timedelta(seconds=login_codes.RESEND_SECONDS + 1)
        with mock.patch("apps.members.login_codes.timezone.now", return_value=later):
            self.client.post(reverse("account_setup"), {"action": "resend"})
            self.assertEqual(len(mail.outbox), 2)
            second = self.last_code()
            if first != second:  # a 1-in-a-million chance they match
                self.assertContains(self.enter_code(first), "isn&#x27;t right")
            self.assertRedirects(
                self.enter_code(second), reverse("account_setup_password")
            )

    def test_wait_holds_in_another_browser_too(self):
        self.start()
        other = self.client_class()
        self.assertRedirects(self.start(client=other), reverse("account_setup"))
        self.assertEqual(len(mail.outbox), 1)

    def test_email_failure_is_shown(self):
        with mock.patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=smtplib.SMTPAuthenticationError(535, b"bad login"),
        ):
            with self.assertLogs("apps.members.views", "ERROR"):
                response = self.start()
        self.assertContains(response, "We couldn&#x27;t send the email")
        self.assertFalse(SetupCode.objects.exists())
        self.assertNotIn("setup_user", self.client.session)


class LoginTests(SetupTestCase):
    """The login page: email or username first, then the password."""

    def test_unknown_login_gets_the_password_step(self):
        # The page doesn't tell who has an account.
        response = self.start("nobody@example.com")
        self.assertContains(response, "Enter your password to log in.")
        self.assertEqual(mail.outbox, [])
        response = self.client.post(
            reverse("login"), {"username": "nobody@example.com", "password": "x"}
        )
        self.assertContains(response, "That password didn't match.")

    def test_members_with_a_password_get_the_password_step(self):
        self.user.set_password(PASSWORD)
        self.user.save()
        self.assertContains(self.start(), "Enter your password to log in.")
        self.assertEqual(mail.outbox, [])

    def test_librarians_log_in_with_their_username(self):
        make_librarian()
        response = self.start("lib")
        self.assertContains(response, "Enter your password to log in.")
        self.assertContains(response, 'name="username" value="lib"')
        response = self.client.post(
            reverse("login"), {"username": "lib", "password": "pw"}
        )
        self.assertRedirects(response, reverse("dashboard"))

    def test_librarian_without_a_password_gets_no_code(self):
        boss = make_librarian("boss@example.com")
        boss.email = "boss@example.com"
        boss.set_unusable_password()
        boss.save()
        self.assertContains(self.start("boss@example.com"), "Enter your password")
        self.assertEqual(mail.outbox, [])

    def test_empty_login_is_refused(self):
        self.assertContains(self.start(""), "Enter your email or username.")

    def test_logged_in_users_skip_the_login_page(self):
        self.client.force_login(make_librarian())
        self.assertRedirects(self.client.get(reverse("login")), reverse("dashboard"))
