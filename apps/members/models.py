from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone


class Member(models.Model):
    name = models.CharField(max_length=150)
    email = models.EmailField(
        unique=True,
        error_messages={"unique": "A member with this email already exists."},
    )
    phone = models.CharField(max_length=30, blank=True)
    date_joined = models.DateField(default=timezone.localdate)
    # The member's own login. Only a librarian can create it (see
    # member_account); empty means the member can't log in.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="member",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("member_detail", args=[self.pk])

    @property
    def initials(self):
        """'Ann Lee-Park' -> 'AL'."""
        parts = self.name.split()
        return "".join(part[0] for part in parts[:1] + parts[1:][-1:]).upper()


class SetupCode(models.Model):
    """The code emailed to a member who is setting up their login.

    One per login: sending a new code replaces the old one. Only a hash of the
    code is stored; see apps/members/login_codes.py.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="setup_code"
    )
    digest = models.CharField(max_length=64, blank=True)  # "" once used up
    sent_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)

    def __str__(self):
        return f"Setup code for {self.user}"


@receiver(post_delete, sender=Member)
def delete_member_login(sender, instance, **kwargs):
    """A deleted member's login goes with them, so it can't be used again."""
    if instance.user_id:
        get_user_model().objects.filter(pk=instance.user_id, is_staff=False).delete()
