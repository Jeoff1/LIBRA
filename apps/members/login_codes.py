"""Email codes that prove a member owns the email on their new login.

When a librarian gives a member a login, LIBRA emails a 6-digit code to the
member's address. The member reads it out at the desk, and only then can the
librarian create the login. The code waits in the librarian's session, hashed:
it works for CODE_MINUTES, for MAX_ATTEMPTS wrong tries, and a new one can be
sent every RESEND_SECONDS.
"""

import secrets
import time

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare, salted_hmac

CODE_LENGTH = 6
CODE_MINUTES = 10
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60


class CodeError(Exception):
    """The code is wrong, expired or used up. The message says which."""


def _session_key(member):
    return f"member_login_code:{member.pk}"


def _digest(member, email, code):
    return salted_hmac(
        "libra.members.login_code", f"{member.pk}:{email}:{code}"
    ).hexdigest()


def new_code():
    return f"{secrets.randbelow(10**CODE_LENGTH):0{CODE_LENGTH}d}"


def send_code(request, member, email):
    """Email a new code to `email` and remember it for this member.

    Raises whatever the mail backend raises (OSError, SMTPException) if the
    email can't be sent; the earlier code, if any, then still stands.
    """
    code = new_code()
    context = {
        "member": member,
        "code": code,
        "minutes": CODE_MINUTES,
    }
    message = EmailMultiAlternatives(
        subject=f"Your LIBRA code is {code}",
        body=render_to_string("members/emails/login_code.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[email],
        headers={"Auto-Submitted": "auto-generated"},
    )
    message.attach_alternative(
        render_to_string("members/emails/login_code.html", context), "text/html"
    )
    message.send()
    request.session[_session_key(member)] = {
        "email": email,
        "digest": _digest(member, email, code),
        "sent_at": time.time(),
        "attempts": 0,
    }


def pending(request, member):
    """The code waiting for this member, as a dict, or None if none or expired."""
    entry = request.session.get(_session_key(member))
    if entry is None:
        return None
    if time.time() - entry["sent_at"] > CODE_MINUTES * 60:
        clear(request, member)
        return None
    return entry


def resend_wait(entry):
    """Seconds left before another code may be sent (0 if it may now)."""
    return max(0, int(entry["sent_at"] + RESEND_SECONDS - time.time() + 0.999))


def check(request, member, code):
    """Raise CodeError unless `code` is the one emailed to this member."""
    entry = pending(request, member)
    if entry is None:
        raise CodeError(
            f"The code has expired (codes work for {CODE_MINUTES} minutes). "
            "Send a new one."
        )
    code = "".join(code.split())
    if constant_time_compare(entry["digest"], _digest(member, entry["email"], code)):
        return
    entry["attempts"] += 1
    request.session.modified = True
    left = MAX_ATTEMPTS - entry["attempts"]
    if left <= 0:
        clear(request, member)
        raise CodeError("That code was wrong too many times. Send a new one.")
    raise CodeError(
        f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left."
    )


def clear(request, member):
    request.session.pop(_session_key(member), None)
