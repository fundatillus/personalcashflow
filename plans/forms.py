import keyword
import re

from django import forms
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory

from engine.formulas import Formula, FormulaError
from engine.taxes import Bracket, TaxSchedule

from .models import Expense, Income, Plan, Tax, TaxBracket

RESERVED = {"income", "min", "max"}


def make_key(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:35] or "item"
    if not base[0].isalpha() or base in RESERVED or keyword.iskeyword(base):
        base = f"item_{base}"[:35]
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


class PlanForm(forms.ModelForm):
    class Meta:
        model = Plan
        fields = ["name", "year", "needs_percent", "wants_percent", "savings_percent", "basis"]


class PlanItemForm(forms.ModelForm):
    """Expects an instance whose plan is already set by the view."""

    def clean_key(self):
        key = self.cleaned_data["key"].strip().lower()
        others = type(self.instance).objects.filter(plan=self.instance.plan)
        taken = set(others.exclude(pk=self.instance.pk).values_list("key", flat=True))
        if not key:
            return make_key(self.cleaned_data.get("name", ""), taken)
        if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
            raise ValidationError("Start with a letter, then use letters, numbers and _.")
        if key in RESERVED or keyword.iskeyword(key):
            raise ValidationError("That name is reserved. Please choose another.")
        if key in taken:
            raise ValidationError("That name is already used in this plan.")
        return key


class TaxForm(PlanItemForm):
    class Meta:
        model = Tax
        fields = ["name", "standard_deduction", "key"]


class IncomeForm(PlanItemForm):
    class Meta:
        model = Income
        fields = ["name", "amount", "frequency", "taxes", "withheld", "key"]
        widgets = {"taxes": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["taxes"].queryset = self.instance.plan.taxes.all()


class ExpenseForm(PlanItemForm):
    class Meta:
        model = Expense
        fields = ["name", "category", "amount", "frequency", "formula", "tax_method", "key"]

    def clean_formula(self):
        text = self.cleaned_data["formula"]
        if text:
            try:
                Formula(text)
            except FormulaError as error:
                raise ValidationError(str(error)) from None
        return text


class BaseBracketFormSet(forms.BaseInlineFormSet):
    def clean(self):
        if any(self.errors):
            return
        rows = [
            Bracket(f.cleaned_data["over"], f.cleaned_data["rate_percent"] / 100)
            for f in self.forms
            if f.cleaned_data and not f.cleaned_data.get("DELETE")
        ]
        try:
            TaxSchedule(tuple(sorted(rows, key=lambda b: b.over)))
        except ValueError:
            raise ValidationError(
                "The first bracket must start at 0, and each must start at a different amount."
            ) from None


BracketFormSet = inlineformset_factory(
    Tax, TaxBracket, fields=["over", "rate_percent"], formset=BaseBracketFormSet, extra=8
)
