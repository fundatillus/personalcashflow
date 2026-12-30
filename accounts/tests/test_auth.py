import time
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.backends import MAX_ATTEMPTS, WINDOW_SECONDS
from accounts.models import User

PASSWORD = "a-long-unusual-passphrase"
SIGNUP = {"username": "alex", "password1": PASSWORD, "password2": PASSWORD}


@override_settings(ALLOW_SIGNUP=False)
class SignUpTests(TestCase):
    def test_first_account_then_closed(self):
        response = self.client.post(reverse("signup"), SIGNUP)
        self.assertRedirects(response, reverse("plans:list"))
        user = User.objects.get()
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertRedirects(self.client.get(reverse("signup")), reverse("plans:list"))
        self.client.logout()
        self.assertEqual(self.client.get(reverse("signup")).status_code, 404)
        self.client.post(reverse("signup"), SIGNUP | {"username": "sam"})
        self.assertEqual(User.objects.count(), 1)

    @override_settings(ALLOW_SIGNUP=True)
    def test_open_when_enabled(self):
        User.objects.create_user("sam", password=PASSWORD)
        self.client.post(reverse("signup"), SIGNUP | {"is_superuser": "on"})
        self.assertFalse(User.objects.get(username="alex").is_superuser)


class SessionTests(TestCase):
    def test_login_logout_and_headers(self):
        User.objects.create_user("alex", password=PASSWORD)
        data = {"username": "alex", "password": PASSWORD}
        self.assertRedirects(self.client.post(reverse("login"), data), reverse("plans:list"))
        response = self.client.get(reverse("plans:list"))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("default-src 'self'", response["Content-Security-Policy"])
        self.assertEqual(self.client.get(reverse("password_change")).status_code, 200)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))


class LoginThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        User.objects.create_user("alex", password=PASSWORD)

    def log_in(self, password=PASSWORD, username="alex", url="login"):
        return self.client.post(reverse(url), {"username": username, "password": password})

    def guess(self, times, username="alex", url="login"):
        for _ in range(times):
            response = self.log_in("wrong", username, url)
        return response

    def test_locks_even_with_the_right_password_then_expires(self):
        self.assertNotContains(self.guess(MAX_ATTEMPTS - 1), "Too many attempts")
        self.assertContains(self.guess(1), "Too many attempts")
        self.assertContains(self.log_in(), "Too many attempts")
        self.assertContains(self.log_in(username="ALEX"), "Too many attempts")
        with mock.patch("time.time", return_value=time.time() + WINDOW_SECONDS + 1):
            self.assertEqual(self.log_in().status_code, 302)

    def test_success_resets_the_count(self):
        for _ in range(2):
            self.guess(MAX_ATTEMPTS - 1)
            self.assertEqual(self.log_in().status_code, 302)
            self.client.logout()

    def test_covers_the_admin_and_leaves_other_accounts_alone(self):
        User.objects.create_superuser("root", password=PASSWORD)
        self.guess(MAX_ATTEMPTS, "root", "admin:login")
        self.assertEqual(self.log_in(username="root", url="admin:login").status_code, 200)
        self.assertEqual(self.log_in().status_code, 302)

    def test_unknown_usernames_look_the_same(self):
        self.assertContains(self.guess(MAX_ATTEMPTS, "nobody"), "Too many attempts")

    def test_missing_credentials(self):
        self.assertFalse(self.client.login(username="alex"))
