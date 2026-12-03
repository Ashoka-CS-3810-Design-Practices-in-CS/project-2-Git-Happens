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
        r = self.signup(email="Riya.K@ashoka.edu.in")
        self.assertContains(r, "already exists")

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


class PagesLoadTests(TestCase):
    def test_every_page_opens(self):
        for name in ["home", "accounts:signup", "accounts:login",
                     "accounts:check_email", "accounts:resend"]:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
