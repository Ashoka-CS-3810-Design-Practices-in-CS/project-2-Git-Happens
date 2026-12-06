from email.utils import parseaddr

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect, render
from django.urls import reverse

from . import services
from .forms import LoginForm, ResendForm, SignUpForm

SEND_FAILED = ("We couldn't send the confirmation email just now. "
               "Please try again in a few minutes with \"Send it again\".")


def signup(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = services.create_unverified_user(
            form.cleaned_data["email"], form.cleaned_data["password1"],
            form.cleaned_data["display_name"])
        if not services.send_verification_email(request, user):
            messages.error(request, SEND_FAILED)
        request.session["check_email"] = user.email
        return redirect("accounts:check_email")
    return render(request, "accounts/signup.html", {"form": form})


def check_email(request):
    return render(request, "accounts/check_email.html",
                  {"email": request.session.get("check_email"),
                   "from_address": parseaddr(settings.DEFAULT_FROM_EMAIL)[1]})


def verify(request, uidb64, token):
    user = services.verify(uidb64, token)
    if user is None:
        return render(request, "accounts/verify_failed.html", status=400)
    messages.success(request, "Your email is confirmed. You can log in now.")
    return redirect("accounts:login")


def resend(request):
    # The email is kept in the session, never in the web address: addresses
    # with someone's email in them look like phishing to browsers' safety
    # checks, and they end up in logs and browser history.
    form = ResendForm(request.POST or None,
                      initial={"email": request.session.get("check_email", "")})
    if request.method == "POST" and form.is_valid():
        user = services.unverified_user_for(form.cleaned_data["email"])
        sent = services.send_verification_email(request, user) if user else True
        request.session["check_email"] = form.cleaned_data["email"]
        if not sent:
            messages.error(request, SEND_FAILED)
        else:
            # Same answer either way, so nobody can use this page to find
            # out who has an account.
            messages.info(request, "If that address is waiting to be confirmed, "
                                   "we've sent a new link.")
        return redirect("accounts:check_email")
    return render(request, "accounts/resend.html", {"form": form})


class LoginView(auth_views.LoginView):
    form_class = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_invalid(self, form):
        response = super().form_invalid(form)
        email = getattr(form, "unverified_email", None)
        if email:
            self.request.session["check_email"] = email
            response.context_data["resend_url"] = reverse("accounts:resend")
        return response


def home(request):
    """Logged-in people go straight to the campus map; others see the welcome page."""
    if request.user.is_authenticated:
        return redirect("maps:map")
    return render(request, "home.html")
