"""Turns a stored plan into monthly results using the calculation engine."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from engine.formulas import Formula, resolve
from engine.taxes import attributed_tax

from .models import Basis, Category, Expense, Income, Plan, Tax, TaxMethod

ZERO = Decimal(0)
MONTHS = 12


@dataclass(frozen=True)
class IncomeLine:
    income: Income
    gross: Decimal
    tax: Decimal

    @property
    def net(self):
        return self.gross - self.tax


@dataclass(frozen=True)
class TaxLine:
    tax: Tax
    taxed_income: Decimal
    annual: Decimal

    @property
    def monthly(self):
        return self.annual / MONTHS


@dataclass(frozen=True)
class ExpenseLine:
    expense: Expense
    amount: Decimal


@dataclass(frozen=True)
class Bucket:
    key: str
    label: str
    percent: Decimal
    target: Decimal
    lines: list[ExpenseLine]

    @property
    def actual(self):
        return sum((line.amount for line in self.lines), ZERO)

    @property
    def flex(self):
        return self.target - self.actual


@dataclass(frozen=True)
class Result:
    incomes: list[IncomeLine]
    taxes: list[TaxLine]
    buckets: list[Bucket]
    names: dict[str, Decimal]
    basis_amount: Decimal
    withheld_annual: Decimal
    hint: str

    @property
    def gross(self):
        return self.names["income.gross"]

    @property
    def tax(self):
        return self.names["income.tax"]

    @property
    def net(self):
        return self.names["income.net"]

    @property
    def tax_annual(self):
        return sum((line.annual for line in self.taxes), ZERO)

    @property
    def tax_due_annual(self):
        return self.tax_annual - self.withheld_annual

    @property
    def tax_due_quarterly(self):
        return self.tax_due_annual / 4

    @property
    def tax_due_monthly(self):
        return self.tax_due_annual / MONTHS

    @property
    def expenses(self):
        return sum((bucket.actual for bucket in self.buckets), ZERO)

    @property
    def left_over(self):
        return self.basis_amount - self.expenses


def _income_names(
    incomes: Iterable[Income], taxes: Iterable[Tax], bases: dict, method: str
) -> dict[str, Decimal]:
    names = {}
    for income in incomes:
        applies = set(income.taxes.all())
        total = ZERO
        for tax in taxes:
            amount = ZERO
            if tax in applies:
                amount = attributed_tax(tax.schedule(), income.annual, bases[tax.pk], method)
            names[f"{income.key}.{tax.key}_tax"] = amount / MONTHS
            total += amount
        names[f"{income.key}.gross"] = income.annual / MONTHS
        names[f"{income.key}.tax"] = total / MONTHS
        names[f"{income.key}.net"] = (income.annual - total) / MONTHS
    return names


def calculate(plan: Plan) -> Result:
    """Raises FormulaError when an expense formula cannot be worked out."""
    taxes = list(plan.taxes.prefetch_related("brackets"))
    incomes = list(plan.incomes.prefetch_related("taxes"))
    expenses = list(plan.expenses.all())

    bases = {
        tax.pk: sum((i.annual for i in incomes if tax in i.taxes.all()), ZERO) for tax in taxes
    }
    tax_lines = [TaxLine(tax, bases[tax.pk], tax.schedule().tax(bases[tax.pk])) for tax in taxes]

    by_method = {m: _income_names(incomes, taxes, bases, m) for m in TaxMethod.values}
    gross = sum((i.annual for i in incomes), ZERO) / MONTHS
    total_tax = sum((line.monthly for line in tax_lines), ZERO)
    names = by_method[TaxMethod.AVERAGE] | {
        "income.gross": gross,
        "income.tax": total_tax,
        "income.net": gross - total_tax,
    }
    for line in tax_lines:
        names[f"income.{line.tax.key}_tax"] = line.monthly

    formulas = {
        e.key: Formula(e.formula or f"{e.amount} * {e.frequency} / {MONTHS}") for e in expenses
    }
    amounts = resolve(formulas, names, {e.key: by_method[e.tax_method] for e in expenses})

    basis_amount = gross if plan.basis == Basis.GROSS else gross - total_tax
    buckets = []
    for category in Category:
        percent = getattr(plan, f"{category}_percent")
        buckets.append(
            Bucket(
                key=category.value,
                label=category.label,
                percent=percent,
                target=basis_amount * percent / 100,
                lines=[ExpenseLine(e, amounts[e.key]) for e in expenses if e.category == category],
            )
        )

    return Result(
        incomes=[IncomeLine(i, names[f"{i.key}.gross"], names[f"{i.key}.tax"]) for i in incomes],
        taxes=tax_lines,
        buckets=buckets,
        names=names | amounts,
        basis_amount=basis_amount,
        withheld_annual=sum((i.withheld * i.frequency for i in incomes), ZERO),
        hint=_tax_hint(plan, expenses, total_tax),
    )


def _tax_hint(plan: Plan, expenses: list[Expense], total_tax: Decimal) -> str:
    budgeted = any(e.formula.strip() == "income.tax" for e in expenses)
    if plan.basis == Basis.GROSS and total_tax and not budgeted:
        return (
            "This plan measures income before taxes, so taxes need to be an expense. "
            "Unless you already have one, add an expense with the formula income.tax."
        )
    if plan.basis == Basis.NET and budgeted:
        return (
            "Taxes are counted twice: this plan measures income after taxes, "
            "and an expense also subtracts income.tax."
        )
    return ""
