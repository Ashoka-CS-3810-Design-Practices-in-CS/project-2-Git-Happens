"""Sign-up and email verification rules (A1, FR1).

The pages (views.py) only collect input and show results. The rules live
here so they can be tested without a browser:

- only @ashoka.edu.in addresses can sign up
- a new account stays switched off (is_active=False) until the person
  clicks the link in their email
- the link is signed and stops working after PASSWORD_RESET_TIMEOUT
  (3 days), or once the account is verified
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode


def is_moderator(user):
    """Moderators and admins can review flags (FR12). Roles are set by the admin."""
    return user.is_authenticated and (
        user.is_superuser or user.role in (user.Role.MODERATOR, user.Role.ADMIN))


def is_ashoka_email(email):
    domain = settings.ALLOWED_EMAIL_DOMAIN
    return email.strip().lower().endswith("@" + domain)


def create_unverified_user(email, password, display_name=""):
    """Make a new account that cannot log in until the email is verified."""
    User = get_user_model()
    email = email.strip().lower()
    user = User(username=email, email=email, first_name=display_name.strip(),
                role=User.Role.MEMBER, is_active=False)
    user.set_password(password)
    user.save()
    return user


def verification_link(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse("accounts:verify", args=[uid, token])
    return request.build_absolute_uri(path)


def send_verification_email(request, user):
    link = verification_link(request, user)
    body = render_to_string("accounts/email_verify.txt", {"user": user, "link": link})
    send_mail("Confirm your Ashoka Lost and Found account", body,
              settings.DEFAULT_FROM_EMAIL, [user.email])
    if settings.DEBUG or "console" in settings.EMAIL_BACKEND:
        # When emails are only printed (laptops, or the live site before real
        # email is set up), the printed email wraps long lines with "=", which
        # breaks the link when you copy it. This line gives a clean copy.
        print(f"\n>>> Verification link for {user.email}:\n{link}\n", flush=True)


def verify(uidb64, token):
    """Switch the account on if the link is real. Returns the user, or None."""
    User = get_user_model()
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        return None
    if user.is_active:
        return user  # already verified; clicking twice is fine
    if not default_token_generator.check_token(user, token):
        return None
    user.is_active = True
    user.save(update_fields=["is_active"])
    return user


def unverified_user_for(email):
    """The waiting (not yet verified) account for this email, if there is one."""
    User = get_user_model()
    return User.objects.filter(email__iexact=email.strip(), is_active=False).first()
