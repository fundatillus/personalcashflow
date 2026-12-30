from decimal import Decimal as D
from unittest import TestCase

from engine.taxes import Attribution, Bracket, TaxSchedule, attributed_tax, to_cents

# Invented figures. Real rates are user data and never belong in the code.
SCHEDULE = TaxSchedule(
    brackets=(
        Bracket(D(0), D("0.10")),
        Bracket(D(10000), D("0.20")),
        Bracket(D(40000), D("0.30")),
    ),
    standard_deduction=D(10000),
)


class TaxScheduleTests(TestCase):
    def test_progressive_tax(self):
        for income, expected in [
            (0, "0"),
            (10000, "0"),
            (20000, "1000"),
            (30000, "3000"),
            (50000, "7000"),
            (100000, "22000"),
        ]:
            with self.subTest(income=income):
                self.assertEqual(SCHEDULE.tax(D(income)), D(expected))

    def test_rejects_unordered_brackets(self):
        with self.assertRaises(ValueError):
            TaxSchedule((Bracket(D(0), D("0.1")), Bracket(D(0), D("0.2"))))

    def test_rounds_half_up(self):
        self.assertEqual(to_cents(D("1.005")), D("1.01"))


class AttributionTests(TestCase):
    def test_methods(self):
        # 40,000 stream out of 100,000 total
        for method, expected in [
            (Attribution.STANDALONE, "5000"),
            (Attribution.AVERAGE, "8800"),
            (Attribution.MARGINAL, "12000"),
        ]:
            with self.subTest(method=method):
                self.assertEqual(attributed_tax(SCHEDULE, D(40000), D(100000), method), D(expected))

    def test_flat_rate(self):
        tax = attributed_tax(SCHEDULE, D(40000), D(40000), Attribution.FLAT, D("0.15"))
        self.assertEqual(tax, D(6000))
        with self.assertRaises(ValueError):
            attributed_tax(SCHEDULE, D(40000), D(40000), Attribution.FLAT)

    def test_zero_income(self):
        self.assertEqual(attributed_tax(SCHEDULE, D(0), D(0), Attribution.AVERAGE), 0)
