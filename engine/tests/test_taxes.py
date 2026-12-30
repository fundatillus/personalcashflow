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

    def test_rejects_invalid_schedules(self):
        for brackets, deduction in [
            ([(0, "0.1"), (0, "0.2")], 0),  # duplicate start
            ([(5, "0.1")], 0),  # does not start at 0
            ([], 0),
            ([(0, "1.1")], 0),
            ([(0, "0.1")], -1),
        ]:
            with self.subTest(brackets=brackets, deduction=deduction):
                rows = tuple(Bracket(D(over), D(rate)) for over, rate in brackets)
                with self.assertRaises(ValueError):
                    TaxSchedule(rows, D(deduction))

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

    def test_rejects_invalid_input(self):
        for stream, total, method in [
            (2, 1, Attribution.AVERAGE),
            (-1, 1, Attribution.AVERAGE),
            (1, 1, "unknown"),
        ]:
            with self.subTest(stream=stream, method=method), self.assertRaises(ValueError):
                attributed_tax(SCHEDULE, D(stream), D(total), method)

    def test_zero_income(self):
        self.assertEqual(attributed_tax(SCHEDULE, D(0), D(0), Attribution.AVERAGE), 0)
