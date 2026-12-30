"""Copying plans, and simulations built on top of those copies."""

from django.db import transaction

from .models import Plan

SETTINGS = [
    "needs_label",
    "needs_percent",
    "wants_label",
    "wants_percent",
    "savings_label",
    "savings_percent",
    "basis",
]


class NotASimulation(ValueError):
    pass


def _duplicate(item, **changes):
    values = {
        f.attname: getattr(item, f.attname) for f in item._meta.concrete_fields if not f.primary_key
    }
    return type(item).objects.create(**(values | changes))


def _copy_contents(source: Plan, target: Plan) -> None:
    taxes = {}
    for tax in source.taxes.all():
        taxes[tax.pk] = _duplicate(tax, plan_id=target.pk)
        for bracket in tax.brackets.all():
            _duplicate(bracket, tax_id=taxes[tax.pk].pk)
    for income in source.incomes.all():
        new = _duplicate(income, plan_id=target.pk)
        new.taxes.set([taxes[tax.pk] for tax in income.taxes.all()])
    for expense in source.expenses.all():
        _duplicate(expense, plan_id=target.pk)


def _settings(plan: Plan) -> dict:
    return {name: getattr(plan, name) for name in SETTINGS}


@transaction.atomic
def copy_to_next_year(plan: Plan) -> Plan:
    year = plan.year + 1
    taken = set(Plan.objects.filter(owner=plan.owner, year=year).values_list("name", flat=True))
    name, n = plan.name, 2
    while name in taken:
        suffix = f" ({n})"
        name, n = plan.name[: 100 - len(suffix)] + suffix, n + 1
    copy = Plan.objects.create(owner=plan.owner, name=name, year=year, **_settings(plan))
    _copy_contents(plan, copy)
    return copy


@transaction.atomic
def start_simulation(plan: Plan) -> Plan:
    if plan.draft_of_id:
        raise NotASimulation("Simulations cannot be nested.")
    simulation = Plan.objects.create(
        owner=plan.owner,
        name=f"Simulation {plan.simulations.count() + 1}",
        year=plan.year,
        draft_of=plan,
        base_updated_at=plan.updated_at,
        **_settings(plan),
    )
    _copy_contents(plan, simulation)
    return simulation


@transaction.atomic
def apply_simulation(simulation: Plan) -> Plan:
    """Replace the original's contents and settings; its name and year stay."""
    plan = simulation.draft_of
    if plan is None:
        raise NotASimulation("This plan is not a simulation.")
    plan.expenses.all().delete()
    plan.incomes.all().delete()
    plan.taxes.all().delete()
    _copy_contents(simulation, plan)
    for name, value in _settings(simulation).items():
        setattr(plan, name, value)
    plan.save()
    simulation.delete()
    return plan


def compare(before, after) -> list[dict]:
    """Rows of (label, before, after, change) for two calculated results."""

    def row(label, old, new, group):
        return {
            "label": label,
            "before": old,
            "after": new,
            "change": new - old,
            "group": group,
        }

    rows = [
        row("Income before taxes", before.gross, after.gross, "Totals"),
        row("Estimated taxes", before.tax, after.tax, "Totals"),
        row("Income after taxes", before.net, after.net, "Totals"),
        row("Expenses", before.expenses, after.expenses, "Totals"),
        row("Left over", before.left_over, after.left_over, "Totals"),
    ]
    for old, new in zip(before.buckets, after.buckets, strict=True):
        rows.append(row(f"{new.label}: spent", old.actual, new.actual, "Split"))
        rows.append(row(f"{new.label}: remaining", old.flex, new.flex, "Split"))

    def items(result):
        found = {("Income", x.income.key): (x.income.name, x.gross) for x in result.incomes}
        for bucket in result.buckets:
            for x in bucket.lines:
                found["Expenses", x.expense.key] = (x.expense.name, x.amount)
        return found

    old_items, new_items = items(before), items(after)
    for key in sorted(old_items.keys() | new_items.keys(), key=lambda k: (k[0] != "Income", k[1])):
        name = (new_items.get(key) or old_items[key])[0]
        old = old_items.get(key, (name, 0))[1]
        new = new_items.get(key, (name, 0))[1]
        if old != new:
            rows.append(row(name, old, new, f"Changed {key[0].lower()}"))
    return rows
