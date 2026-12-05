from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.core.views import PasswordChangeView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", auth_views.LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/password/", PasswordChangeView.as_view(), name="password_change"),
    path("", include("apps.core.urls")),
    path("books/", include("apps.books.urls")),
    path("members/", include("apps.members.urls")),
    path("", include("apps.loans.urls")),
    path("my/", include("apps.portal.urls")),
    path("", include("apps.taste.urls")),
]
