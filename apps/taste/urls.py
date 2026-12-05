from django.urls import path

from . import views

# Member pages are named my_<page>; see apps/core/context_processors.py.
urlpatterns = [
    path("cant-decide/", views.taste_quiz, name="taste_quiz"),
    path("cant-decide/<int:pk>/", views.taste_result, name="taste_result"),
    path("cant-decide/history/", views.taste_history, name="taste_history"),
    path("my/cant-decide/", views.my_taste_quiz, name="my_taste_quiz"),
    path("my/cant-decide/<int:pk>/", views.my_taste_result, name="my_taste_result"),
    path("my/cant-decide/history/", views.my_taste_history, name="my_taste_history"),
]
