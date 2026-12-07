"""Sign-up and email verification rules (A1, FR1).

The pages (views.py) only collect input and show results. The rules live
here so they can be tested without a browser:

- only @ashoka.edu.in addresses can sign up
- a new account stays switched off (is_active=False) until the person
  clicks the link in their email
- the link is signed and stops working after PASSWORD_RESET_TIMEOUT
  (3 days), or once the account is verified
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

log = logging.getLogger(__name__)
MAX_VERIFY_EMAILS_PER_HOUR = 5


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
    # Signing up again before confirming (say the email never came) replaces
    # the waiting account instead of failing on "already exists".
    user = User.objects.filter(email__iexact=email, is_active=False).first()
    if user is None:
        user = User(username=email, email=email, role=User.Role.MEMBER, is_active=False)
    user.first_name = display_name.strip()
    user.set_password(password)
    user.save()
    return user


def verification_link(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse("accounts:verify", args=[uid, token])
    return request.build_absolute_uri(path)


def emails_only_go_to_the_log():
    return "console" in settings.EMAIL_BACKEND


def allow_email(key):
    """True while fewer than MAX_VERIFY_EMAILS_PER_HOUR emails went out for this key."""
    cache.add(key, 0, timeout=3600)
    return cache.incr(key) <= MAX_VERIFY_EMAILS_PER_HOUR


def send_verification_email(request, user):
    """Send the confirmation link. Returns True if the mail server accepted it.

    A failure is logged (it shows in `eb logs`) and reported to the page, so
    the person is told to try again instead of waiting for an email that
    will never come.
    """
    # At most a few emails an hour per account, so the sign-up and "send it
    # again" pages can't be used to flood someone's inbox (or get the site's
    # mail account blocked for spam).
    if not allow_email(f"verify-mails:{user.pk}"):
        log.warning("Too many confirmation emails for user %s; not sending another", user.pk)
        return False
    link = verification_link(request, user)
    body = render_to_string("accounts/email_verify.txt", {"user": user, "link": link})
    if not settings.DEBUG and emails_only_go_to_the_log():
        log.error("Email is not set up on this server (EMAIL_HOST is empty), so the "
                  "confirmation email for user %s only went to this log. "
                  "See deploy/DEPLOY.md, 'Emails'.", user.pk)
    try:
        send_mail("Confirm your Ashoka Lost and Found account", body,
                  settings.DEFAULT_FROM_EMAIL, [user.email])
    except Exception:
        log.exception("Could not send the confirmation email for user %s", user.pk)
        return False
    if settings.DEBUG or emails_only_go_to_the_log():
        # The printed email wraps long lines with "=", which breaks the link
        # when you copy it. This line gives a clean copy: in the terminal on
        # your laptop, or in the server log while the live site has no email.
        print(f"\n>>> Verification link for {user.email}:\n{link}\n", flush=True)
    return True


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
