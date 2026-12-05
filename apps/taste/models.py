"""Prediction history for "Can't decide?" (step 4 of the lesson).

Every time someone takes the quiz, LIBRA saves their answers as a
TastePrediction and the suggested books, best first, as TastePicks.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse

from apps.books.models import Book
from apps.members.models import Member

from .features import ERA_CHOICES, GENRES, POPULARITY_CHOICES, SERIES_CHOICES

PICKS_PER_ROUND = 5


class TastePrediction(models.Model):
    # Empty when a librarian took the quiz without choosing a member.
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="taste_predictions",
    )
    asked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    # The quiz answers.
    genres = models.CharField(max_length=200, help_text="Genre keys, comma-separated.")
    wants_series = models.PositiveSmallIntegerField(choices=SERIES_CHOICES)
    wants_era = models.PositiveSmallIntegerField(choices=ERA_CHOICES)
    wants_popularity = models.PositiveSmallIntegerField(choices=POPULARITY_CHOICES)
    # Answers that had to be ignored to find enough books, comma-separated.
    relaxed = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        who = self.member or "a visitor"
        return f"Suggestions for {who}: {', '.join(self.genre_labels)}"

    @property
    def genre_keys(self):
        return [key for key in self.genres.split(",") if key in GENRES]

    @property
    def genre_labels(self):
        return [GENRES[key][0] for key in self.genre_keys]

    @property
    def relaxed_list(self):
        return [wish for wish in self.relaxed.split(", ") if wish]

    @property
    def answers(self):
        """The answers as the quiz form's cleaned_data, for the predictor."""
        return {
            "genres": self.genre_keys,
            "wants_series": self.wants_series,
            "wants_era": self.wants_era,
            "wants_popularity": self.wants_popularity,
        }

    @property
    def top_pick(self):
        return self.picks.select_related("book").first()

    def get_absolute_url(self):
        return reverse("taste_result", args=[self.pk])


class TastePick(models.Model):
    prediction = models.ForeignKey(
        TastePrediction, on_delete=models.CASCADE, related_name="picks"
    )
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="+")
    rank = models.PositiveSmallIntegerField()
    # The model's estimate that the reader will rate this book 4-5 stars.
    probability = models.FloatField()

    class Meta:
        ordering = ["rank"]
        constraints = [
            models.UniqueConstraint(
                fields=["prediction", "rank"], name="unique_pick_rank"
            )
        ]

    def __str__(self):
        return f"#{self.rank} {self.book}"

    @property
    def percent(self):
        return round(self.probability * 100)
