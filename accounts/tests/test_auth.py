from django.test import TestCase, override_settings
from django.urls import reverse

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
