from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from engine.formulas import MAX_LENGTH
from engine.taxes import Attribution, Bracket, TaxSchedule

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


class Basis(models.TextChoices):
    NET = "net", "Income after taxes"
    GROSS = "gross", "Income before taxes"


class Frequency(models.IntegerChoices):
    """Values are payments per year."""

    WEEKLY = 52, "Weekly"
    BIWEEKLY = 26, "Every two weeks"
    SEMIMONTHLY = 24, "Twice a month"
    MONTHLY = 12, "Monthly"
    QUARTERLY = 4, "Quarterly"
    ANNUAL = 1, "Yearly"


class Category(models.TextChoices):
    NEEDS = "needs", "Needs"
    WANTS = "wants", "Wants"
    SAVINGS = "savings", "Savings"


class TaxMethod(models.TextChoices):
    AVERAGE = Attribution.AVERAGE, "Its share of the total tax bill"
    STANDALONE = Attribution.STANDALONE, "As if it were your only income"
    MARGINAL = Attribution.MARGINAL, "The extra tax it adds on top of other income"


class Plan(OwnedModel):
    name = models.CharField(max_length=100)
    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1900), MaxValueValidator(2200)]
    )
    needs_label = models.CharField("needs category name", max_length=40, default="Needs")
    wants_label = models.CharField("wants category name", max_length=40, default="Wants")
    savings_label = models.CharField("savings category name", max_length=40, default="Savings")
    needs_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal(50), validators=PERCENT
    )
    wants_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal(30), validators=PERCENT
    )
    savings_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal(20), validators=PERCENT
    )
    basis = models.CharField(
        "measure percentages against",
        max_length=5,
        choices=Basis,
        default=Basis.NET,
        help_text="With income before taxes, add your taxes as an expense: income.tax",
    )
    # A simulation is a full copy of a plan that has not been applied yet.
    draft_of = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        editable=False,
        on_delete=models.CASCADE,
        related_name="simulations",
    )
    # The original's updated_at when the simulation began, to detect later edits.
    base_updated_at = models.DateTimeField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-year", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "year", "name"],
                condition=Q(draft_of__isnull=True),
                name="unique_plan_per_owner",
            ),
            models.CheckConstraint(
                condition=Q(needs_percent=100 - F("wants_percent") - F("savings_percent")),
                name="plan_percentages_total_100",
                violation_error_message="The three percentages must add up to 100.",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.year})"

    def get_absolute_url(self):
        return reverse("plans:detail", args=[self.pk])

    def clean(self):
        # ModelForm skips constraints that involve excluded fields such as owner.
        if (
            self.owner_id
            and not self.draft_of_id
            and Plan.objects.filter(
                owner_id=self.owner_id, year=self.year, name=self.name, draft_of=None
            )
            .exclude(pk=self.pk)
            .exists()
        ):
            raise ValidationError("You already have a plan with this name for that year.")

    def category_choices(self):
        """Category values with this plan's own names for them."""
        return [(c.value, getattr(self, f"{c}_label")) for c in Category]

    def touch(self):
        """Record a change to this plan's contents."""
        Plan.objects.filter(pk=self.pk).update(updated_at=timezone.now())


class PlanItem(models.Model):
    """Something inside a plan. ``key`` is the name formulas use for it."""

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, editable=False)
    name = models.CharField(max_length=100)
    key = models.CharField(
        "name in formulas",
        max_length=40,
        blank=True,
        help_text="Lowercase letters, numbers and _. Leave blank to create it from the name.",
    )

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Tax(PlanItem):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="taxes", editable=False)
    standard_deduction = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Yearly amount taken off before the brackets apply. Use 0 for none.",
    )
    apply_deduction = models.BooleanField(
        "apply the standard deduction",
        default=True,
        help_text="Turn off to estimate high on purpose and set aside extra.",
    )

    class Meta:
        ordering = ["pk"]
        verbose_name_plural = "taxes"
        constraints = [models.UniqueConstraint(fields=["plan", "key"], name="unique_tax_key")]

    def schedule(self):
        brackets = sorted(self.brackets.all(), key=lambda b: b.over)
        return TaxSchedule(
            tuple(Bracket(b.over, b.rate_percent / 100) for b in brackets),
            self.standard_deduction if self.apply_deduction else Decimal(0),
        )


class TaxBracket(models.Model):
    tax = models.ForeignKey(Tax, on_delete=models.CASCADE, related_name="brackets")
    over = models.DecimalField(
        "taxable income over", max_digits=12, decimal_places=2, validators=[MinValueValidator(0)]
    )
    rate_percent = models.DecimalField(
        "rate (%)", max_digits=6, decimal_places=3, validators=PERCENT
    )

    class Meta:
        ordering = ["over"]

    def __str__(self):
        return f"{self.rate_percent}% over {self.over}"


class Income(PlanItem):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="incomes", editable=False)
    amount = models.DecimalField(
        "amount before taxes",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    frequency = models.PositiveSmallIntegerField(choices=Frequency, default=Frequency.MONTHLY)
    taxes = models.ManyToManyField(
        Tax, blank=True, help_text="Leave all unticked for income that isn't taxed."
    )
    withheld = models.DecimalField(
        "tax already withheld",
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Per payment. This lowers what you need to set aside.",
    )

    class Meta:
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(fields=["plan", "key"], name="unique_income_key")]

    @property
    def annual(self):
        return self.amount * self.frequency


class Expense(PlanItem):
    plan = models.ForeignKey(
        Plan, on_delete=models.CASCADE, related_name="expenses", editable=False
    )
    category = models.CharField(max_length=10, choices=Category)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    frequency = models.PositiveSmallIntegerField(choices=Frequency, default=Frequency.MONTHLY)
    formula = models.CharField(
        max_length=MAX_LENGTH,
        blank=True,
        help_text="Use instead of an amount. The result is a monthly amount.",
    )
    tax_method = models.CharField(
        "in the formula, tax on an income means",
        max_length=10,
        choices=TaxMethod,
        default=TaxMethod.AVERAGE,
        help_text="Only matters when a formula uses the tax or net amount of one income.",
    )

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "key"], name="unique_expense_key"),
            models.CheckConstraint(
                condition=Q(amount__isnull=False, formula="")
                | (Q(amount__isnull=True) & ~Q(formula="")),
                name="expense_amount_or_formula",
                violation_error_message="Enter either an amount or a formula, not both.",
            ),
        ]
