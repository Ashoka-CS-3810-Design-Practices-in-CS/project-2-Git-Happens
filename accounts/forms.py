from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm

from . import services


class SignUpForm(forms.Form):
    display_name = forms.CharField(label="Your name", max_length=150,
        help_text="Shown to people you chat with. Your email and phone never are.")
    email = forms.EmailField(label="Ashoka email",
        widget=forms.EmailInput(attrs={"placeholder": "name@ashoka.edu.in",
                                       "autocomplete": "email"}))
    password1 = forms.CharField(label="Password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Type the password again", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if not services.is_ashoka_email(email):
            raise forms.ValidationError(
                "Please use your Ashoka email address (ending in @ashoka.edu.in).")
        # An account that was never confirmed doesn't block signing up again:
        # the email may never have arrived, so a new sign-up replaces it.
        if get_user_model().objects.filter(email__iexact=email, is_active=True).exists():
            raise forms.ValidationError(
                "An account with this email already exists. Try logging in.")
        return email

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords don't match.")
        if self.errors:
            # Browsers never refill password boxes, so say so instead of
            # leaving people wondering why they are empty.
            self.add_error(None, "For your safety the password boxes were cleared. "
                                 "Please type your password again.")
        elif p1:
            temp = get_user_model()(username=data.get("email", ""),
                                    email=data.get("email", ""))
            try:
                password_validation.validate_password(p1, temp)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data


class LoginForm(AuthenticationForm):
    """Log in with your Ashoka email. Tells you clearly if you still need to verify."""
    username = forms.EmailField(label="Ashoka email",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}))

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "That email and password don't match. Please try again.",
        "unverified": "Please confirm your email first. We sent you a link when you "
                      "signed up.",
    }

    def clean(self):
        email = (self.cleaned_data.get("username") or "").strip().lower()
        password = self.cleaned_data.get("password")
        self.cleaned_data["username"] = email
        waiting = services.unverified_user_for(email) if email else None
        if waiting and password and waiting.check_password(password):
            self.unverified_email = email
            raise forms.ValidationError(self.error_messages["unverified"],
                                        code="unverified")
        return super().clean()


class ResendForm(forms.Form):
    email = forms.EmailField(label="Ashoka email")


class ForgotPasswordForm(PasswordResetForm):
    """Ask for a reset link (FR1). Same answer whether or not the account
    exists, so the page can't be used to find out who is signed up."""
    email = forms.EmailField(label="Ashoka email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))

    def get_users(self, email):
        # At most a few reset emails an hour per address (as for sign-up
        # links), so nobody can flood an inbox or get the mail account blocked.
        if not services.allow_email(f"reset-mails:{email.strip().lower()}"):
            return []
        return super().get_users(email)

    def send_mail(self, *args, **kwargs):
        # A mail server problem must not crash the page; it is logged instead.
        try:
            super().send_mail(*args, **kwargs)
        except Exception:
            services.log.exception("Could not send a password reset email")
