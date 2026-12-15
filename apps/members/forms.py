import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.utils import timezone

from apps.core.forms import BootstrapFormMixin, DateInput

from .login_codes import CodeError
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
    if get_user_model().objects.filter(email__iexact=email).exists():
        return "Another login already uses this email."
    return ""


class LoginEmailForm(BootstrapFormMixin, forms.Form):
    """Step 1 of giving a member a login: the email LIBRA sends the code to."""

    email = forms.EmailField(
        label="Member's email",
        help_text=(
            "LIBRA emails a 6-digit code to this address. The member reads it "
            "out to you, which shows the address is really theirs."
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


class MemberLoginForm(BootstrapFormMixin, UserCreationForm):
    """Step 2: the code from the email, a username and a first password.

    `check_code` raises login_codes.CodeError if the code is wrong.
    """

    code = forms.CharField(
        label="Code from the email",
        max_length=20,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "placeholder": "6-digit code",
                "class": "login-code-input",
            }
        ),
    )

    field_order = ["code", "username", "password1", "password2"]

    def __init__(self, *args, check_code, **kwargs):
        self.check_code = check_code
        super().__init__(*args, **kwargs)
        username = self.fields["username"]
        username.help_text = "What the member types to log in. Their email works well."

    def clean_code(self):
        code = self.cleaned_data["code"]
        try:
            self.check_code(code)
        except CodeError as error:
            raise forms.ValidationError(str(error)) from error
        return code


class MemberPasswordForm(BootstrapFormMixin, SetPasswordForm):
    """A librarian setting a new password for a member who forgot theirs."""
