from apps.loans.models import Loan


def libra(request):
    """The sidebar's active section and its overdue badge."""
    if not request.user.is_authenticated:
        return {}
    match = request.resolver_match
    url_name = (match.url_name if match else "") or ""
    # Member pages are named my_<page>, e.g. my_book_list -> "book".
    name = url_name.removeprefix("my_")
    section = "overdue" if name == "loan_overdue" else name.split("_")[0]
    context = {"nav_section": section}
    if request.user.is_staff:
        context["overdue_count"] = Loan.objects.overdue().count()
    elif member := getattr(request.user, "member", None):
        # A member's badge counts only their own overdue books.
        context["my_overdue_count"] = member.loans.overdue().count()
    return context
