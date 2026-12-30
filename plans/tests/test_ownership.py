from django.contrib import admin
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from plans.models import Plan

FORM = {
    "name": "Base",
    "year": 2027,
    "needs_label": "Needs",
    "wants_label": "Wants",
    "savings_label": "Savings",
    "needs_percent": 50,
    "wants_percent": 30,
    "savings_percent": 20,
    "basis": "net",
}


class OwnershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alex = User.objects.create_user("alex", password="x")
        cls.sam = User.objects.create_user("sam", password="x")
        cls.plan = Plan.objects.create(owner=cls.sam, name="Sam's secret plan", year=2027)

    def urls(self):
        return [reverse(f"plans:{n}", args=[self.plan.pk]) for n in ("detail", "update", "delete")]

    def test_anonymous_is_sent_to_login(self):
        for url in [reverse("plans:list"), reverse("plans:create"), *self.urls()]:
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_other_users_get_404_even_superusers(self):
        root = User.objects.create_superuser("root", password="x")
        for user in (self.alex, root):
            self.client.force_login(user)
            self.assertNotContains(self.client.get(reverse("plans:list")), "secret")
            for url in self.urls():
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertIn(self.client.post(url, FORM).status_code, (404, 405))
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.name, "Sam's secret plan")

    def test_plans_are_not_in_the_admin(self):
        self.assertFalse(admin.site.is_registered(Plan))

    def test_owner_has_full_access(self):
        self.client.force_login(self.sam)
        for url in [reverse("plans:list"), *self.urls()]:
            self.assertContains(self.client.get(url), "secret")
        self.client.post(reverse("plans:delete", args=[self.plan.pk]))
        self.assertFalse(Plan.objects.exists())

    def test_settings_and_delete_pages_link_back(self):
        self.client.force_login(self.sam)
        for name in ("update", "delete"):
            page = self.client.get(reverse(f"plans:{name}", args=[self.plan.pk]))
            self.assertContains(page, f'href="{self.plan.get_absolute_url()}"')
        self.assertContains(self.client.get(reverse("plans:create")), "← Your plans")

    def test_owner_cannot_be_forged(self):
        self.client.force_login(self.alex)
        self.client.post(reverse("plans:create"), FORM | {"owner": self.sam.pk})
        self.assertEqual(Plan.objects.get(name="Base").owner, self.alex)

    def test_deleting_a_user_deletes_their_plans(self):
        self.sam.delete()
        self.assertFalse(Plan.objects.exists())


class PlanFormTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alex", password="x")
        self.client.force_login(self.user)

    def test_percentages_must_total_100(self):
        response = self.client.post(reverse("plans:create"), FORM | {"needs_percent": 60})
        self.assertContains(response, "must add up to 100.")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Plan.objects.create(owner=self.user, name="Bad", year=2027, needs_percent=60)

    def test_category_names(self):
        labels = {"needs_label": "Fixed", "wants_label": "Fun", "savings_label": "Future"}
        self.client.post(reverse("plans:create"), FORM | labels)
        plan = Plan.objects.get()
        self.assertContains(self.client.get(plan.get_absolute_url()), "Fun (30%)")
        form = self.client.get(reverse("plans:expense_create", args=[plan.pk]))
        self.assertContains(form, '<option value="needs">Fixed</option>', html=True)
        response = self.client.post(
            reverse("plans:create"), FORM | {"name": "B", "needs_label": "wants"}
        )
        self.assertContains(response, "Give each category a different name")

    def test_custom_split_and_duplicate_name(self):
        split = {"needs_percent": "33.33", "wants_percent": "33.33", "savings_percent": "33.34"}
        self.assertEqual(self.client.post(reverse("plans:create"), FORM | split).status_code, 302)
        response = self.client.post(reverse("plans:create"), FORM)
        self.assertContains(response, "already have a plan")
