import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts import services

PASSWORD = "a-long-test-passphrase-42"


class SignUpTests(TestCase):
    def signup(self, email="riya.k@ashoka.edu.in", p2=PASSWORD):
        return self.client.post(reverse("accounts:signup"), {
            "display_name": "Riya", "email": email,
            "password1": PASSWORD, "password2": p2})

    def link_from_email(self):
        return re.search(r"http://testserver(\S+)", mail.outbox[-1].body).group(1)

    def test_non_ashoka_email_is_refused(self):  # FR1
        r = self.signup(email="riya@gmail.com")
        self.assertContains(r, "Please use your Ashoka email")
        self.assertFalse(get_user_model().objects.exists())

    def test_signup_makes_a_switched_off_account_and_sends_a_link(self):
        r = self.signup()
        self.assertRedirects(r, reverse("accounts:check_email"))
        user = get_user_model().objects.get()
        self.assertFalse(user.is_active)
        self.assertEqual(user.role, "MEMBER")  # role is never chosen at sign-up
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/verify/", mail.outbox[0].body)

    def test_passwords_must_match(self):
        r = self.signup(p2="something-else-entirely")
        self.assertContains(r, "don&#x27;t match")

    def test_same_email_cannot_sign_up_twice(self):
        self.signup()
        self.client.get(self.link_from_email())          # confirmed
        r = self.signup(email="Riya.K@ashoka.edu.in")
        self.assertContains(r, "already exists")

    def test_unconfirmed_email_can_sign_up_again(self):
        # The first email never arrived: signing up again must work, keep one
        # account and send a fresh link
        self.signup()
        r = self.signup(email="Riya.K@ashoka.edu.in")
        self.assertRedirects(r, reverse("accounts:check_email"))
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(len(mail.outbox), 2)
        self.client.get(self.link_from_email())
        self.assertTrue(get_user_model().objects.get().is_active)

    def test_confirmation_emails_are_limited_per_hour(self):
        self.signup()
        for _ in range(10):
            self.client.post(reverse("accounts:resend"), {"email": "riya.k@ashoka.edu.in"})
        self.assertEqual(len(mail.outbox), 5)

    def test_personal_email_then_ashoka_email_works(self):
        r = self.signup(email="riya@gmail.com")
        self.assertContains(r, "Please use your Ashoka email")
        self.assertContains(r, "type your password again")
        r = self.signup()
        self.assertRedirects(r, reverse("accounts:check_email"))

    def test_link_switches_the_account_on(self):
        self.signup()
        r = self.client.get(self.link_from_email())
        self.assertRedirects(r, reverse("accounts:login"))
        self.assertTrue(get_user_model().objects.get().is_active)

    def test_broken_link_shows_an_error(self):
        self.signup()
        r = self.client.get(reverse("accounts:verify", args=["MQ", "not-a-token"]))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(get_user_model().objects.get().is_active)


class LoginTests(TestCase):
    def setUp(self):
        self.user = services.create_unverified_user("riya.k@ashoka.edu.in", PASSWORD, "Riya")

    def login(self, password=PASSWORD):
        return self.client.post(reverse("accounts:login"),
                                {"username": "riya.k@ashoka.edu.in", "password": password})

    def test_unverified_account_gets_a_clear_message(self):
        r = self.login()
        self.assertContains(r, "Please confirm your email first")
        self.assertContains(r, "Send the link again")

    def test_wrong_password_does_not_reveal_anything(self):
        r = self.login(password="wrong-password-here")
        self.assertContains(r, "don&#x27;t match")
        self.assertNotContains(r, "confirm your email")

    def test_verified_account_can_log_in_and_out(self):
        self.user.is_active = True
        self.user.save()
        r = self.login()
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        r = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(r, reverse("accounts:login"))

    def test_resend_sends_a_new_link_to_a_waiting_account(self):
        r = self.client.post(reverse("accounts:resend"), {"email": "riya.k@ashoka.edu.in"})
        self.assertRedirects(r, reverse("accounts:check_email"))
        self.assertEqual(len(mail.outbox), 1)

    def test_resend_for_unknown_email_sends_nothing_but_looks_the_same(self):
        r = self.client.post(reverse("accounts:resend"), {"email": "nobody@ashoka.edu.in"})
        self.assertRedirects(r, reverse("accounts:check_email"))
        self.assertEqual(len(mail.outbox), 0)


    def test_failed_email_is_reported_not_hidden(self):
        from unittest import mock
        with mock.patch("accounts.services.send_mail", side_effect=OSError("SMTP down")), \
                self.assertLogs("accounts.services", level="ERROR"):
            r = self.client.post(reverse("accounts:resend"), {"email": "riya.k@ashoka.edu.in"},
                                 follow=True)
        self.assertContains(r, "couldn&#x27;t send the confirmation email")

    def test_failed_email_at_sign_up_still_keeps_the_account(self):
        from unittest import mock
        with mock.patch("accounts.services.send_mail", side_effect=OSError("SMTP down")), \
                self.assertLogs("accounts.services", level="ERROR"):
            r = self.client.post(reverse("accounts:signup"), {
                "display_name": "Kabir", "email": "kabir.s@ashoka.edu.in",
                "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "couldn&#x27;t send the confirmation email")
        self.assertTrue(get_user_model().objects.filter(email="kabir.s@ashoka.edu.in").exists())

    def test_email_address_never_goes_in_a_web_address(self):
        r = self.client.post(reverse("accounts:login"),
                             {"username": "riya.k@ashoka.edu.in", "password": PASSWORD})
        self.assertNotContains(r, "?email=")
        r = self.client.get(reverse("accounts:check_email"))
        self.assertNotContains(r, "?email=")
        # the resend form is still filled in, from the session
        r = self.client.get(reverse("accounts:resend"))
        self.assertContains(r, 'value="riya.k@ashoka.edu.in"')

    def test_pages_say_this_is_not_the_ashoka_password(self):
        r = self.client.get(reverse("accounts:login"))
        self.assertContains(r, "never use your Ashoka email password")


class PagesLoadTests(TestCase):
    def test_every_page_opens(self):
        for name in ["home", "accounts:signup", "accounts:login",
                     "accounts:check_email", "accounts:resend"]:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class ForgotPasswordTests(TestCase):
    """Forgot password: a one-time emailed link to choose a new password."""
    NEW = "a-brand-new-pass-456"

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="riya.k@ashoka.edu.in", email="riya.k@ashoka.edu.in",
            password=PASSWORD, first_name="Riya", is_active=True)
        from django.core.cache import cache
        cache.clear()   # the hourly email limit is kept in the cache

    def ask(self, email="riya.k@ashoka.edu.in"):
        return self.client.post(reverse("accounts:password_forgot"), {"email": email})

    def link(self):
        return re.search(r"http://testserver(\S+)", mail.outbox[-1].body).group(1)

    def test_login_page_links_to_it(self):
        self.assertContains(self.client.get(reverse("accounts:login")), "Forgot your password?")

    def test_reset_link_sets_a_new_password(self):
        r = self.ask("Riya.K@ashoka.edu.in")
        self.assertRedirects(r, reverse("accounts:password_reset_sent"))
        self.assertEqual(len(mail.outbox), 1)
        r = self.client.get(self.link(), follow=True)        # Django swaps the token for a session
        self.assertContains(r, "Choose a new password")
        r = self.client.post(r.redirect_chain[-1][0], {"new_password1": self.NEW, "new_password2": self.NEW})
        self.assertRedirects(r, reverse("accounts:password_reset_done"))
        self.assertTrue(self.client.login(username="riya.k@ashoka.edu.in", password=self.NEW))

    def test_link_works_only_once(self):
        self.ask()
        link = self.link()
        r = self.client.get(link, follow=True)
        self.client.post(r.redirect_chain[-1][0], {"new_password1": self.NEW, "new_password2": self.NEW})
        r = self.client.get(link, follow=True)
        self.assertContains(r, "work any more")

    def test_unknown_email_gets_the_same_answer_and_no_mail(self):
        r = self.ask("nobody@ashoka.edu.in")
        self.assertRedirects(r, reverse("accounts:password_reset_sent"))
        self.assertEqual(len(mail.outbox), 0)

    def test_reset_emails_are_limited_per_hour(self):
        for _ in range(10):
            self.ask()
        self.assertEqual(len(mail.outbox), 5)


class DemoModeratorTests(TestCase):
    def run_command(self, *args):
        import io

        from django.core.management import call_command
        out = io.StringIO()
        call_command("make_demo_moderator", *args, stdout=out)
        return out.getvalue()

    def test_makes_a_moderator_who_can_log_in_but_not_admin(self):
        out = self.run_command()
        password = re.search(r"Password: (\S+)", out).group(1)
        user = get_user_model().objects.get(email="moderator.demo@ashoka.edu.in")
        self.assertEqual(user.role, "MODERATOR")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertTrue(self.client.login(username=user.email, password=password))
        self.assertEqual(self.client.get(reverse("moderation:queue")).status_code, 200)
        self.assertNotEqual(self.client.get("/admin/").status_code, 200)

    def test_running_again_resets_the_password(self):
        self.run_command("--password", "first-demo-pass-11")
        self.run_command("--password", "second-demo-pass-22")
        self.assertEqual(get_user_model().objects.filter(
            email="moderator.demo@ashoka.edu.in").count(), 1)
        self.assertFalse(self.client.login(username="moderator.demo@ashoka.edu.in",
                                           password="first-demo-pass-11"))
        self.assertTrue(self.client.login(username="moderator.demo@ashoka.edu.in",
                                          password="second-demo-pass-22"))

    def test_remove_turns_it_off(self):
        self.run_command("--password", "first-demo-pass-11")
        self.run_command("--remove")
        self.assertFalse(self.client.login(username="moderator.demo@ashoka.edu.in",
                                           password="first-demo-pass-11"))
