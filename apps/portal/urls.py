from django.urls import path

from . import views

# Member pages are named my_<page>; see apps/core/context_processors.py.
urlpatterns = [
    path("", views.my_dashboard, name="my_dashboard"),
    path("loans/", views.my_loan_list, name="my_loan_list"),
    path("dues/", views.my_due_list, name="my_due_list"),
    path("books/", views.my_book_list, name="my_book_list"),
    path("books/<int:pk>/", views.my_book_detail, name="my_book_detail"),
]
