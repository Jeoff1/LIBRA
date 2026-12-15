import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm
from django.db.models import Q
from django.utils import timezone

from apps.core.forms import BootstrapFormMixin, DateInput

from .login_codes import CodeError, find_user
from .models import Member


class MemberForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Member
        fields = ["name", "email", "phone", "date_joined"]
        widgets = {"date_joined": DateInput()}

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if phone and not re.fullmatch(r"\+?[\d\s\-()]{7,20}", phone):
            raise forms.ValidationError(
                "Enter a valid phone number: digits, spaces, dashes, brackets "
                "and an optional leading +."
            )
        return phone

    def clean_date_joined(self):
        date_joined = self.cleaned_data["date_joined"]
        if date_joined > timezone.localdate():
            raise forms.ValidationError("The join date cannot be in the future.")
        return date_joined


def email_in_use(email, member):
    """Why `email` can't go on `member`'s login, or "" if it can."""
    if Member.objects.exclude(pk=member.pk).filter(email__iexact=email).exists():
        return "Another member already uses this email."
    others = get_user_model().objects.exclude(pk=member.user_id)
    if others.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
        return "Another login already uses this email."
    return ""


class LoginEmailForm(BootstrapFormMixin, forms.Form):
    """A librarian giving a member a login: only the email it signs in with.

    The member chooses their own password later (see login_codes).
    """

    email = forms.EmailField(
        label="Member's email",
        help_text=(
            "The member logs in with this email. The first time, LIBRA emails "
            "it a code, and the member chooses their password."
        ),
    )

    def __init__(self, *args, member, **kwargs):
        self.member = member
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs["autocomplete"] = "off"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if problem := email_in_use(email, self.member):
            raise forms.ValidationError(problem)
        return email


class LoginIdentifyForm(forms.Form):
    """Step 1 of logging in: who you are."""

    login = forms.CharField(
        label="Email or username",
        max_length=254,
        error_messages={"required": "Enter your email or username."},
    )

    def clean_login(self):
        return self.cleaned_data["login"].strip()


class LoginForm(AuthenticationForm):
    """Step 2 of logging in: the password. Takes an email as well as a username."""

    def clean(self):
        login = self.cleaned_data.get("username")
        if login and "@" in login and (user := find_user(login)) is not None:
            self.cleaned_data["username"] = user.get_username()
        return super().clean()


class SetupCodeForm(BootstrapFormMixin, forms.Form):
    """A new member entering the code emailed to them.

    `check_code` raises login_codes.CodeError if the code is wrong.
    """

    code = forms.CharField(
        label="Code from the email",
        max_length=20,
        error_messages={"required": "Enter the 6-digit code from the email."},
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "placeholder": "6-digit code",
                "class": "login-code-input",
                "autofocus": True,
            }
        ),
    )

    def __init__(self, *args, check_code, **kwargs):
        self.check_code = check_code
        super().__init__(*args, **kwargs)

    def clean_code(self):
        code = self.cleaned_data["code"]
        try:
            self.check_code(code)
        except CodeError as error:
            raise forms.ValidationError(str(error)) from error
        return code


class MemberPasswordForm(BootstrapFormMixin, SetPasswordForm):
    """A librarian setting a new password for a member who forgot theirs."""


class SetupPasswordForm(MemberPasswordForm):
    """A new member choosing their password, once their code is right."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Password"
        self.fields["new_password2"].label = "Confirm password"
        self.fields["new_password1"].widget.attrs["autofocus"] = True
