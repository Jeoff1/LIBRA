"""Template tags for LIBRA pages."""

import os

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def versioned_static(path):
    """A static file's URL with ?v=<last changed time>.

    Browsers cache CSS; the version changes whenever the file does, so they
    fetch the new copy instead of showing a page with old styles.
    """
    url = static(path)
    found = finders.find(path)
    if not found:
        return url
    return f"{url}?v={int(os.path.getmtime(found))}"
