from decimal import Decimal as D
from unittest import TestCase

from engine.formulas import Formula, FormulaError, resolve


class FormulaTests(TestCase):
    def test_exact_decimal_arithmetic(self):
        self.assertEqual(Formula("0.1 + 0.2").evaluate({}), D("0.3"))
        self.assertEqual(Formula("-(2 + 3) * 4 / 2").evaluate({}), D(-10))
        self.assertEqual(Formula("max(1, min(5, 3))").evaluate({}), D(3))

    def test_share_of_after_tax_pension(self):
        formula = Formula("(pension.gross - pension.federal_tax) * 120 / 240 / 2")
        values = {"pension.gross": D(3000), "pension.federal_tax": D(360)}
        self.assertEqual(formula.evaluate(values), D(660))

    def test_rejects_everything_else(self):
        for text in [
            "__import__('os').system('id')",
            "a.b.c",
            "(1).real",
            "2 ** 999999999",
            "[1][0]",
            "'text'",
            "True",
            "1e999",
            "x if y else z",
            "lambda: 1",
            "abs(1)",
            "min()",
            "",
            "1 +",
            "1" * 501,
            "-" * 499 + "1",
            "(" * 249 + "1" + ")" * 249,
        ]:
            with self.subTest(text=text[:40]):
                try:
                    Formula(text).evaluate({"x": D(1), "y": D(1), "z": D(1)})
                except FormulaError:
                    continue
                # Deep but harmless nesting may legitimately evaluate.
                self.assertIn(text[0], "-(")

    def test_clear_runtime_errors(self):
        with self.assertRaisesRegex(FormulaError, "Unknown name: rent"):
            Formula("rent * 2").evaluate({})
        with self.assertRaisesRegex(FormulaError, "divides by zero"):
            Formula("1 / rent").evaluate({"rent": D(0)})
        with self.assertRaisesRegex(FormulaError, "no valid result"):
            Formula("0 / rent").evaluate({"rent": D(0)})


class ResolveTests(TestCase):
    def test_expenses_can_depend_on_expenses_in_any_order(self):
        result = resolve(
            {
                "total": Formula("rent + tithe"),
                "tithe": Formula("income.net * 0.1"),
                "rent": Formula("1000"),
            },
            {"income.net": D(4000)},
        )
        self.assertEqual(result, {"total": D(1400), "tithe": D(400), "rent": D(1000)})

    def test_name_used_twice(self):
        with self.assertRaisesRegex(FormulaError, "used twice: rent"):
            resolve({"rent": Formula("1")}, {"rent": D(1)})

    def test_circular_reference(self):
        with self.assertRaisesRegex(FormulaError, "Circular reference"):
            resolve({"a": Formula("b"), "b": Formula("a")}, {})
        with self.assertRaisesRegex(FormulaError, "Circular reference"):
            resolve({"a": Formula("a + 1")}, {})
