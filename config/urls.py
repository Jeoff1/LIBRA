from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.core.views import LoginView, PasswordChangeView
from apps.members.views import account_setup, account_setup_password

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/password/", PasswordChangeView.as_view(), name="password_change"),
    # A new member's first login: the emailed code, then their password.
    path("accounts/setup/", account_setup, name="account_setup"),
    path(
        "accounts/setup/password/",
        account_setup_password,
        name="account_setup_password",
    ),
    path("", include("apps.core.urls")),
    path("books/", include("apps.books.urls")),
    path("members/", include("apps.members.urls")),
    path("", include("apps.loans.urls")),
    path("my/", include("apps.portal.urls")),
    path("", include("apps.taste.urls")),
]
