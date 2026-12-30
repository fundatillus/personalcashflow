from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse

PERCENT = [MinValueValidator(0), MaxValueValidator(100)]


class OwnedQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(owner=user) if user.is_authenticated else self.none()


class OwnedModel(models.Model):
    """Base for all personal data. Views must read it through ``for_user``."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, editable=False)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        abstract = True


class Plan(OwnedModel):
    name = models.CharField(max_length=100)
    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1900), MaxValueValidator(2200)]
    )
    needs_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal(50), validators=PERCENT
    )
    wants_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal(30), validators=PERCENT
    )
    savings_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal(20), validators=PERCENT
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-year", "name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "year", "name"], name="unique_plan_per_owner"),
            models.CheckConstraint(
                condition=Q(needs_percent=100 - F("wants_percent") - F("savings_percent")),
                name="plan_percentages_total_100",
                violation_error_message="Needs, wants and savings must add up to 100.",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.year})"

    def get_absolute_url(self):
        return reverse("plans:detail", args=[self.pk])

    def clean(self):
        # ModelForm skips constraints that involve excluded fields such as owner.
        if self.owner_id and (
            Plan.objects.filter(owner_id=self.owner_id, year=self.year, name=self.name)
            .exclude(pk=self.pk)
            .exists()
        ):
            raise ValidationError("You already have a plan with this name for that year.")
