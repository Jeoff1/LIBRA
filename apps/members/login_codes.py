"""Setting up a member's login with a code sent to their email.

A librarian gives a member a login with only their email: the login has no
password yet (it is "pending"). When the member enters that email on the
login page, LIBRA emails them a 6-digit code. The right code lets them choose
their password, and the login is ready.

Codes are kept in the database (SetupCode), hashed, one per login. A code
works for CODE_MINUTES and MAX_ATTEMPTS wrong tries, and a new one can be sent
every RESEND_SECONDS. These limits hold across browsers, since nothing about
the code lives in the session.
"""

import math
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .models import SetupCode

CODE_LENGTH = 6
CODE_MINUTES = 10
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60


class CodeError(Exception):
    """The code is wrong, expired or used up. The message says which."""


def find_user(login):
    """The user who logs in as `login`: a username, or else an email."""
    users = get_user_model().objects
    user = users.filter(username=login).first() or (
        users.filter(username__iexact=login).first()
    )
    if user is None and "@" in login:
        matches = list(users.filter(email__iexact=login)[:2])
        if len(matches) == 1:
            user = matches[0]
    return user


def is_pending(user):
    """True for a member's login that still waits for its first password."""
    return (
        user is not None
        and user.is_active
        and not user.is_staff
        and not user.has_usable_password()
        and getattr(user, "member", None) is not None
    )


def _digest(user, code):
    return salted_hmac("libra.members.setup_code", f"{user.pk}:{code}").hexdigest()


def new_code():
    return f"{secrets.randbelow(10**CODE_LENGTH):0{CODE_LENGTH}d}"


def send_code(user):
    """Email a new code to the login's email, replacing any earlier code.

    Raises whatever the mail backend raises (OSError, SMTPException) if the
    email can't be sent; the earlier code, if any, then still stands.
    """
    code = new_code()
    context = {"name": user.member.name, "code": code, "minutes": CODE_MINUTES}
    message = EmailMultiAlternatives(
        subject=f"Your LIBRA code is {code}",
        body=render_to_string("members/emails/login_code.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
        headers={"Auto-Submitted": "auto-generated"},
    )
    message.attach_alternative(
        render_to_string("members/emails/login_code.html", context), "text/html"
    )
    message.send()
    SetupCode.objects.update_or_create(
        user=user,
        defaults={
            "digest": _digest(user, code),
            "sent_at": timezone.now(),
            "attempts": 0,
        },
    )


def _age(entry):
    return (timezone.now() - entry.sent_at).total_seconds()


def resend_wait(user):
    """Seconds left before another code may be sent (0 if it may now)."""
    entry = SetupCode.objects.filter(user=user).first()
    if entry is None:
        return 0
    return max(0, math.ceil(RESEND_SECONDS - _age(entry)))


def check(user, code):
    """Raise CodeError unless `code` is the one last emailed to this login.

    The right code is used up, so it can't be entered twice.
    """
    entry = SetupCode.objects.filter(user=user).first()
    if entry is None or _age(entry) > CODE_MINUTES * 60:
        raise CodeError(
            f"This code has expired (codes work for {CODE_MINUTES} minutes). "
            "Send a new one."
        )
    if not entry.digest:
        raise CodeError("That code was wrong too many times. Send a new one.")
    code = "".join(code.split())
    if constant_time_compare(entry.digest, _digest(user, code)):
        entry.delete()
        return
    entry.attempts += 1
    left = MAX_ATTEMPTS - entry.attempts
    if left <= 0:
        # Keep the row, so the wait before a new code still applies.
        entry.digest = ""
        entry.save(update_fields=["attempts", "digest"])
        raise CodeError("That code was wrong too many times. Send a new one.")
    entry.save(update_fields=["attempts"])
    raise CodeError(
        f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left."
    )


def clear(user):
    SetupCode.objects.filter(user=user).delete()
