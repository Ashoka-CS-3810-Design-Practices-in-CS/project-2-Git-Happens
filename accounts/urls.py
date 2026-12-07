from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views
from .forms import ForgotPasswordForm

app_name = "accounts"

urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("check-email/", views.check_email, name="check_email"),
    path("verify/<uidb64>/<token>/", views.verify, name="verify"),
    path("resend/", views.resend, name="resend"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Forgot password: Django's own reset views, with our pages and email
    path("password/forgot/", auth_views.PasswordResetView.as_view(
        form_class=ForgotPasswordForm,
        template_name="accounts/password_forgot.html",
        email_template_name="accounts/password_reset_email.txt",
        subject_template_name="accounts/password_reset_subject.txt",
        success_url=reverse_lazy("accounts:password_reset_sent")), name="password_forgot"),
    path("password/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/password_reset_sent.html"), name="password_reset_sent"),
    path("password/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="accounts/password_reset_new.html",
        success_url=reverse_lazy("accounts:password_reset_done")), name="password_reset_confirm"),
    path("password/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/password_reset_done.html"), name="password_reset_done"),
]
