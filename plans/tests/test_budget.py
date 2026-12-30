"""End-to-end tests of planning. All figures are invented."""

from decimal import Decimal as D

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from plans.calculator import calculate
from plans.forms import make_key
from plans.models import Expense, Income, Plan, Tax


class BudgetTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alex", password="x")
        self.client.force_login(self.user)
        self.plan = Plan.objects.create(owner=self.user, name="Base", year=2027)
        self.federal = self.tax("Federal", 12000, (0, 10), (24000, 20))
        self.state = self.tax("State", 0, (0, 5))
        self.pension = self.income("Pension", 3000, self.federal)
        self.salary = self.income("Salary", 2000, self.federal, self.state)
        self.benefit = self.income("Benefit", 1000)

    def tax(self, name, deduction, *brackets):
        tax = Tax.objects.create(
            plan=self.plan, name=name, key=name.lower(), standard_deduction=deduction
        )
        for over, rate in brackets:
            tax.brackets.create(over=over, rate_percent=rate)
        return tax

    def income(self, name, amount, *taxes):
        income = Income.objects.create(plan=self.plan, name=name, key=name.lower(), amount=amount)
        income.taxes.set(taxes)
        return income

    def expense(self, name, value, **kwargs):
        field = "formula" if isinstance(value, str) else "amount"
        kwargs = {"category": "needs", "key": make_key(name, set()), field: value} | kwargs
        return Expense.objects.create(plan=self.plan, name=name, **kwargs)

    def url(self, name, *args):
        return reverse(f"plans:{name}", args=args or [self.plan.pk])

    def amounts(self, plan=None):
        return calculate(plan or self.plan).names


class CalculationTests(BudgetTestCase):
    def test_each_income_gets_only_its_own_taxes(self):
        # Federal: 60,000 - 12,000 = 48,000 -> 2,400 + 4,800 = 7,200. State: 24,000 * 5% = 1,200.
        result = calculate(self.plan)
        self.assertEqual([line.annual for line in result.taxes], [D(7200), D(1200)])
        names = result.names
        self.assertEqual(names["pension.state_tax"], 0)
        self.assertEqual(names["pension.tax"], D(360))
        self.assertEqual(names["salary.tax"], D(240) + D(100))
        self.assertEqual(names["benefit.net"], D(1000))
        self.assertEqual(result.net, D(5300))

    def test_share_of_pension_after_federal_tax_by_method(self):
        formula = "(pension.gross - pension.federal_tax) * 120 / 240 / 2"
        for method, expected in [
            ("average", "660.00"),  # tax 360
            ("standalone", "700.00"),  # tax 200
            ("marginal", "625.00"),  # tax 500
        ]:
            Expense.objects.all().delete()
            self.expense("Share", formula, tax_method=method)
            with self.subTest(method=method):
                self.assertEqual(self.amounts()["share"], D(expected))

    def test_frequencies(self):
        self.expense("Insurance", D(1200), frequency=1)
        self.expense("Lunch", D(12), frequency=52)
        self.assertEqual(self.amounts()["insurance"], D(100))
        self.assertEqual(self.amounts()["lunch"], D(52))

    def test_split_against_net_and_gross(self):
        self.expense("Rent", D(3000))
        needs = calculate(self.plan).buckets[0]
        self.assertEqual((needs.target, needs.flex), (D(2650), D(-350)))
        self.plan.basis = "gross"
        result = calculate(self.plan)
        self.assertEqual(result.buckets[0].flex, 0)
        self.assertIn("income.tax", result.hint)
        self.expense("Taxes", "income.tax", category="savings")
        result = calculate(self.plan)
        self.assertEqual(result.hint, "")
        self.assertEqual(result.left_over, D(2300))
        self.plan.basis = "net"
        self.assertIn("twice", calculate(self.plan).hint)

    def test_withholding_lowers_what_to_set_aside(self):
        self.salary.withheld = D(300)
        self.salary.save()
        result = calculate(self.plan)
        self.assertEqual(result.tax_due_annual, D(4800))
        self.assertEqual(result.tax_due_quarterly, D(1200))

    def test_empty_plan(self):
        empty = Plan.objects.create(owner=self.user, name="Empty", year=2027)
        self.assertEqual(calculate(empty).left_over, 0)
        self.assertEqual(self.client.get(self.url("detail", empty.pk)).status_code, 200)


class ScreenTests(BudgetTestCase):
    def brackets(self, *rows, initial=0):
        data = {"brackets-TOTAL_FORMS": len(rows), "brackets-INITIAL_FORMS": initial}
        for i, (over, rate) in enumerate(rows):
            data |= {f"brackets-{i}-over": over, f"brackets-{i}-rate_percent": rate}
        return data

    def expense_data(self, **kwargs):
        return {
            "name": "Tithe",
            "category": "needs",
            "frequency": 12,
            "tax_method": "average",
        } | kwargs

    def test_every_page_renders(self):
        rent = self.expense("Rent", D(3000))
        pages = [self.url(n) for n in ("detail", "update", "delete")]
        for kind, item in [("tax", self.federal), ("income", self.salary), ("expense", rent)]:
            pages += [self.url(f"{kind}_create")]
            pages += [self.url(f"{kind}_{n}", self.plan.pk, item.pk) for n in ("update", "delete")]
        for page in pages:
            with self.subTest(page=page):
                self.assertEqual(self.client.get(page).status_code, 200)
        self.assertContains(self.client.get(self.url("detail")), "-$350.00")

    def test_create_and_edit_tax_with_brackets(self):
        data = {"name": "Local", "standard_deduction": 0} | self.brackets((0, "1.5"), (5000, 2))
        self.client.post(self.url("tax_create"), data)
        tax = Tax.objects.get(key="local")
        self.assertEqual(tax.schedule().tax(D(10000)), D(175))
        first, second = tax.brackets.all()
        data = {"name": "Local", "key": "local", "standard_deduction": 100}
        data |= self.brackets((0, 3), (5000, 2), initial=2)
        data |= {
            "brackets-0-id": first.pk,
            "brackets-1-id": second.pk,
            "brackets-1-DELETE": "on",
        }
        self.client.post(self.url("tax_update", self.plan.pk, tax.pk), data)
        tax = Tax.objects.get(key="local")
        self.assertEqual(tax.schedule().tax(D(1100)), D(30))

    def test_invalid_brackets_are_explained(self):
        for rows in [((100, 5),), ((0, 5), (0, 6)), (("", ""),)]:
            data = {"name": "Bad", "standard_deduction": 0} | self.brackets(*rows)
            response = self.client.post(self.url("tax_create"), data)
            self.assertContains(response, "must start at 0")
        self.assertFalse(Tax.objects.filter(name="Bad").exists())

    def test_formula_errors_are_shown_and_nothing_is_saved(self):
        for formula, message in [
            ("nope * 2", "Unknown name: nope"),
            ("tithe + 1", "Circular reference"),
            ("2 ** 9", "are allowed"),
            ("1 / benefit.tax", "divides by zero"),
            ("999999999 * 999999999", "too large"),
        ]:
            with self.subTest(formula=formula):
                response = self.client.post(
                    self.url("expense_create"), self.expense_data(formula=formula)
                )
                self.assertContains(response, message)
        self.assertFalse(Expense.objects.exists())

    def test_expense_needs_exactly_one_of_amount_and_formula(self):
        for extra in ({}, {"amount": 5, "formula": "5"}):
            response = self.client.post(self.url("expense_create"), self.expense_data(**extra))
            self.assertContains(response, "either an amount or a formula")

    def test_cannot_delete_something_a_formula_uses(self):
        self.expense("Tithe", "pension.net * 0.1")
        response = self.client.post(self.url("income_delete", self.plan.pk, self.pension.pk))
        self.assertContains(response, "Unknown name: pension.net")
        self.assertTrue(Income.objects.filter(pk=self.pension.pk).exists())
        self.client.post(self.url("income_delete", self.plan.pk, self.benefit.pk))
        self.assertFalse(Income.objects.filter(pk=self.benefit.pk).exists())

    def test_keys_are_generated_safely(self):
        self.assertEqual(make_key("Car & Fuel", {"car_fuel"}), "car_fuel_2")
        self.assertEqual(make_key("401k", set()), "item_401k")
        self.assertEqual(make_key("Class", set()), "item_class")
        self.assertEqual(make_key("Income", set()), "item_income")
        self.assertEqual(make_key("🎁", set()), "item")


class SimulationTests(BudgetTestCase):
    def setUp(self):
        super().setUp()
        self.rent = self.expense("Rent", D(1000))
        self.expense("Tithe", "salary.state_tax * 2")

    def simulate(self):
        self.client.post(self.url("simulate"))
        return self.plan.simulations.latest("pk")

    def test_simulate_compare_apply(self):
        simulation = self.simulate()
        self.assertEqual(self.amounts(simulation), self.amounts())
        simulation.expenses.filter(key="rent").update(amount=1500)
        simulation.taxes.get(key="state").brackets.update(rate_percent=10)
        self.assertEqual(self.amounts()["rent"], 1000)
        self.assertEqual(self.amounts()["tithe"], 200)

        page = self.client.get(self.url("compare", simulation.pk))
        self.assertContains(page, "$500.00")
        self.assertNotContains(page, "has changed since")

        self.client.post(self.url("apply", simulation.pk))
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.name, "Base")
        self.assertEqual(self.amounts()["rent"], 1500)
        self.assertEqual(self.amounts()["tithe"], 400)
        self.assertEqual(Plan.objects.count(), 1)

    def test_discard_leaves_the_plan_alone(self):
        before = self.amounts()
        simulation = self.simulate()
        self.client.post(self.url("delete", simulation.pk))
        self.assertEqual(self.amounts(), before)

    def test_warns_when_the_plan_changed_meanwhile(self):
        simulation = self.simulate()
        self.client.post(self.url("expense_delete", self.plan.pk, self.rent.pk))
        page = self.client.get(self.url("compare", simulation.pk))
        self.assertContains(page, "has changed since")

    def test_simulations_cannot_nest_and_plans_cannot_be_applied(self):
        simulation = self.simulate()
        self.assertEqual(self.client.post(self.url("simulate", simulation.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("apply")).status_code, 404)
        self.assertEqual(self.client.get(self.url("compare")).status_code, 404)

    def test_copy_to_next_year_is_independent(self):
        self.client.post(self.url("copy"))
        copy = Plan.objects.get(year=2028)
        self.assertEqual(self.amounts(copy), self.amounts())
        copy.taxes.get(key="state").brackets.update(rate_percent=0)
        self.assertEqual(self.amounts()["tithe"], 200)
        self.assertEqual(self.amounts(copy)["tithe"], 0)
        self.client.post(self.url("copy"))
        self.assertTrue(Plan.objects.filter(year=2028, name="Base (2)").exists())


class ItemOwnershipTests(BudgetTestCase):
    def test_other_users_cannot_reach_anything_in_a_plan(self):
        rent = self.expense("Rent", D(1000))
        sim = Plan.objects.create(owner=self.user, name="S", year=2027, draft_of=self.plan)
        sam = User.objects.create_user("sam", password="x")
        own = Plan.objects.create(owner=sam, name="Own", year=2027)
        self.client.force_login(sam)
        urls = [self.url(n) for n in ("copy", "simulate")]
        urls += [self.url(n, sim.pk) for n in ("compare", "apply", "detail")]
        for kind, item in [("tax", self.federal), ("income", self.salary), ("expense", rent)]:
            urls.append(self.url(f"{kind}_create"))
            for name in ("update", "delete"):
                urls.append(self.url(f"{kind}_{name}", self.plan.pk, item.pk))
                # Right owner for the plan, but the item belongs to someone else's plan
                urls.append(self.url(f"{kind}_{name}", own.pk, item.pk))
        for url in urls:
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (404, 405))
                self.assertIn(self.client.post(url).status_code, (404, 405))
        self.assertEqual(Plan.objects.count(), 3)

    def test_cannot_attach_another_plans_tax(self):
        sam = User.objects.create_user("sam", password="x")
        own = Plan.objects.create(owner=sam, name="Own", year=2027)
        self.client.force_login(sam)
        data = {"name": "Job", "amount": 1, "frequency": 12, "withheld": 0}
        response = self.client.post(
            self.url("income_create", own.pk), data | {"taxes": [self.federal.pk]}
        )
        self.assertContains(response, "not one of the available choices")
        self.assertFalse(own.incomes.exists())
