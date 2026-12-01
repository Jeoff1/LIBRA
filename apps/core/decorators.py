"""Who may open a page.

LIBRA has two kinds of login:
- librarians: Django staff users (user.is_staff). They run the whole library.
- members: ordinary users linked to a Member (user.member). A librarian
  creates the login; members see only their own loans, ratings and picks.

Logged-out visitors are sent to the login page. A logged-in user on a page
that isn't for their role gets a 403 page.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def librarian_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return login_required(wrapped)


def member_required(view):
    """Also sets request.member, the logged-in user's Member."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        member = getattr(request.user, "member", None)
        if member is None:
            raise PermissionDenied
        request.member = member
        return view(request, *args, **kwargs)

    return login_required(wrapped)
