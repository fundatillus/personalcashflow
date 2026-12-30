"""Tax estimates. Pure functions over annual Decimal amounts; no Django imports."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from itertools import pairwise

ZERO = Decimal(0)


def to_cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Bracket:
    over: Decimal
    rate: Decimal


@dataclass(frozen=True)
class TaxSchedule:
    """One jurisdiction's rates for one year and filing status."""

    brackets: tuple[Bracket, ...]
    standard_deduction: Decimal = ZERO

    def __post_init__(self):
        starts = [b.over for b in self.brackets]
        if not starts or starts[0] != 0 or any(a >= b for a, b in pairwise(starts)):
            raise ValueError("Brackets must start at 0 and be in ascending order.")
        if any(not 0 <= b.rate <= 1 for b in self.brackets):
            raise ValueError("Rates must be between 0 and 1.")
        if self.standard_deduction < 0:
            raise ValueError("The standard deduction cannot be negative.")

    def tax(self, income: Decimal) -> Decimal:
        taxable = max(income - self.standard_deduction, ZERO)
        total = ZERO
        for i, bracket in enumerate(self.brackets):
            if taxable <= bracket.over:
                break
            top = taxable
            if i + 1 < len(self.brackets):
                top = min(taxable, self.brackets[i + 1].over)
            total += (top - bracket.over) * bracket.rate
        return total


class Attribution(StrEnum):
    """How much of a combined tax bill belongs to one income stream."""

    STANDALONE = "standalone"  # as if this stream were the only income
    AVERAGE = "average"  # its proportional share of the whole bill
    MARGINAL = "marginal"  # the extra tax caused by adding it last
    FLAT = "flat"  # a rate the user supplies


def attributed_tax(
    schedule: TaxSchedule,
    stream: Decimal,
    total_income: Decimal,
    method: Attribution,
    flat_rate: Decimal | None = None,
) -> Decimal:
    """Tax on ``stream``, which is part of ``total_income`` taxed by ``schedule``."""
    if not 0 <= stream <= total_income:
        raise ValueError("A stream must be between 0 and the total income.")
    match method:
        case Attribution.STANDALONE:
            return schedule.tax(stream)
        case Attribution.AVERAGE:
            return schedule.tax(total_income) * stream / total_income if total_income else ZERO
        case Attribution.MARGINAL:
            return schedule.tax(total_income) - schedule.tax(total_income - stream)
        case Attribution.FLAT:
            if flat_rate is None or not 0 <= flat_rate <= 1:
                raise ValueError("A flat rate between 0 and 1 is required.")
            return stream * flat_rate
    raise ValueError(f"Unknown method: {method}")
