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

    def test_standard_deduction_can_be_turned_off(self):
        self.federal.apply_deduction = False
        self.federal.save()
        # 60,000 with no deduction -> 2,400 + 7,200
        self.assertEqual(calculate(self.plan).taxes[0].annual, D(9600))
        self.assertContains(self.client.get(self.url("detail")), "Standard deduction off")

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
        data = {"name": "Local", "key": "local", "standard_deduction": 100, "apply_deduction": "on"}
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
        data = {"name": "Bad", "standard_deduction": 0} | self.brackets((0, 101))
        response = self.client.post(self.url("tax_create"), data)
        self.assertContains(response, "less than or equal to 100")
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

    def test_custom_formula_names(self):
        self.expense("Rent", D(1))
        for key, message in [
            ("2nd", "Start with a letter"),
            ("a-b", "Start with a letter"),
            ("income", "reserved"),
            ("class", "reserved"),
            ("rent", "already used"),
        ]:
            with self.subTest(key=key):
                data = self.expense_data(amount=1, key=key)
                self.assertContains(self.client.post(self.url("expense_create"), data), message)
        self.client.post(self.url("expense_create"), self.expense_data(amount=1, key="Gift"))
        self.assertTrue(Expense.objects.filter(name="Tithe", key="gift").exists())

    def test_a_broken_plan_can_still_be_opened_and_compared(self):
        simulation = Plan.objects.create(owner=self.user, name="S", year=2027, draft_of=self.plan)
        self.expense("Broken", "missing + 1")
        for url in (self.url("detail"), self.url("compare", simulation.pk)):
            self.assertContains(self.client.get(url), "Unknown name: missing")

    def test_bracket_label(self):
        self.assertEqual(str(self.federal.brackets.first()), "10.000% over 0.00")

    def test_keys_are_generated_safely(self):
        self.assertEqual(make_key("Car & Fuel", {"car_fuel"}), "car_fuel_2")
        self.assertEqual(make_key("401k", set()), "item_401k")
        self.assertEqual(make_key("Class", set()), "item_class")
        self.assertEqual(make_key("Income", set()), "item_income")
        self.assertEqual(make_key("🎁", set()), "item")


class SortingTests(BudgetTestCase):
    def order(self, query=""):
        result = self.client.get(self.url("detail") + query).context["result"]
        return (
            [line.income.key for line in result.incomes],
            [line.tax.key for line in result.taxes],
            [line.expense.key for line in result.buckets[0].lines],
        )

    def test_sorts_each_table_and_remembers(self):
        self.expense("Rent", D(900))
        self.expense("apples", D(50))
        self.expense("Zoo", D(100))
        self.assertEqual(self.order("?sort_income=name")[0], ["benefit", "pension", "salary"])
        self.assertEqual(self.order("?sort_income=-net")[0], ["pension", "salary", "benefit"])
        self.assertEqual(self.order("?sort_tax=amount")[1], ["state", "federal"])
        self.assertEqual(self.order("?sort_expense=name")[2], ["apples", "rent", "zoo"])
        self.assertEqual(self.order("?sort_expense=-amount")[2], ["rent", "zoo", "apples"])
        self.assertEqual(
            self.order(),
            (["pension", "salary", "benefit"], ["state", "federal"], ["rent", "zoo", "apples"]),
        )

    def test_headers_toggle_direction(self):
        page = self.client.get(self.url("detail") + "?sort_income=-gross")
        self.assertContains(page, 'aria-sort="descending"', count=1)
        self.assertContains(page, 'href="?sort_income=gross#income"')

    def test_unknown_columns_are_ignored(self):
        for value in ("nope", "-", "--name", "__class__"):
            self.assertEqual(self.order(f"?sort_income={value}")[0][0], "pension")


class BulkExpenseTests(BudgetTestCase):
    def setUp(self):
        super().setUp()
        self.rent = self.expense("Rent", D(1000))
        self.fun = self.expense("Fun", D(100), category="wants")

    def save(self, existing=(), new=(), **extra):
        data = {"form-INITIAL_FORMS": len(existing), "form-TOTAL_FORMS": len(existing) + len(new)}
        for i, row in enumerate([*existing, *new]):
            row = {"category": "needs", "frequency": 12} | row
            data |= {f"form-{i}-{field}": value for field, value in row.items()}
        return self.client.post(self.url("expense_bulk"), data | extra)

    def row(self, expense, **changes):
        fields = ("name", "category", "amount", "frequency", "formula")
        values = {f: getattr(expense, f) for f in fields if getattr(expense, f) is not None}
        return {"id": expense.pk} | values | changes

    def test_add_edit_and_remove_together(self):
        response = self.save(
            existing=[self.row(self.rent, amount=1200), self.row(self.fun, DELETE="on")],
            new=[
                {"name": "Gas", "amount": 40},
                {"name": "Gas", "amount": 60},
                {"name": "Tithe", "formula": "(gas + gas_2) / 10", "category": "savings"},
                {"category": "wants"},
                {},
            ],
        )
        self.assertRedirects(response, self.url("detail") + "#expenses")
        self.assertEqual(
            set(self.plan.expenses.values_list("key", flat=True)), {"rent", "gas", "gas_2", "tithe"}
        )
        self.assertEqual(self.amounts()["rent"], 1200)
        self.assertEqual(self.amounts()["tithe"], 10)

    def test_one_bad_row_saves_nothing(self):
        for new, message in [
            ({"name": "Bad"}, "either an amount or a formula"),
            ({"amount": 5}, "This field is required"),
            ({"name": "Bad", "formula": "2 ** 3"}, "are allowed"),
            ({"name": "Bad", "formula": "missing + 1"}, "Unknown name: missing"),
            ({"name": "Bad", "formula": "bad + 1"}, "Circular reference"),
            ({"name": "Bad", "amount": 5, "category": ""}, "This field is required"),
        ]:
            with self.subTest(new=new):
                good = {"name": "Good", "amount": 5}
                response = self.save([self.row(self.rent, amount=1)], [good, new])
                self.assertContains(response, message)
                self.assertContains(response, 'value="Good"')
                self.assertEqual(self.plan.expenses.count(), 2)
                self.assertEqual(self.amounts()["rent"], 1000)

    def test_cannot_remove_an_expense_a_formula_uses(self):
        self.expense("Half", "rent / 2")
        response = self.save([self.row(self.rent, DELETE="on")])
        self.assertContains(response, "Unknown name: rent")
        self.assertTrue(self.plan.expenses.filter(key="rent").exists())

    def test_keeps_settings_that_are_not_shown(self):
        self.rent.tax_method = "marginal"
        self.rent.save()
        self.save([self.row(self.rent, name="Mortgage")])
        self.rent.refresh_from_db()
        self.assertEqual(
            (self.rent.name, self.rent.key, self.rent.tax_method), ("Mortgage", "rent", "marginal")
        )

    def test_add_more_and_prefilled_category(self):
        response = self.save(new=[{"name": "Gas", "amount": 40}], more="1")
        self.assertRedirects(response, self.url("expense_bulk"))
        page = self.client.get(self.url("expense_bulk") + "?category=wants")
        self.assertEqual(page.context["formset"].extra_forms[0]["category"].value(), "wants")
        self.assertEqual(
            self.client.get(self.url("expense_bulk") + "?category=zzz").status_code, 200
        )

    def test_other_users_are_kept_out(self):
        sam = User.objects.create_user("sam", password="x")
        own = Plan.objects.create(owner=sam, name="Own", year=2027)
        self.client.force_login(sam)
        self.assertEqual(self.client.get(self.url("expense_bulk")).status_code, 404)
        self.assertEqual(self.save([self.row(self.rent, amount=1)]).status_code, 404)
        # Sam's own plan, but the row points at someone else's expense
        self.plan = own
        for changes in ({"amount": 1}, {"DELETE": "on"}):
            self.save([self.row(self.rent, **changes)])
        self.rent.refresh_from_db()
        self.assertEqual((self.rent.amount, own.expenses.count()), (1000, 0))

    def test_failed_create_is_still_a_create_page(self):
        data = {"name": "X", "category": "needs", "frequency": 12, "tax_method": "average"}
        page = self.client.post(self.url("expense_create"), data | {"formula": "x + 1"})
        self.assertContains(page, "Add expense")
        self.assertNotContains(page, 'href="delete/"')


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
        simulation.taxes.filter(key="federal").update(apply_deduction=False)
        Plan.objects.filter(pk=simulation.pk).update(needs_label="Fixed")
        simulation.taxes.get(key="state").brackets.update(rate_percent=10)
        self.assertEqual(self.amounts()["rent"], 1000)
        self.assertEqual(self.amounts()["tithe"], 200)

        page = self.client.get(self.url("compare", simulation.pk))
        self.assertContains(page, "$500.00")
        self.assertNotContains(page, "has changed since")

        self.client.post(self.url("apply", simulation.pk))
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.name, "Base")
        self.assertEqual(self.plan.needs_label, "Fixed")
        self.assertFalse(self.plan.taxes.get(key="federal").apply_deduction)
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
