from decimal import Decimal

from django import template

from engine.taxes import to_cents

register = template.Library()


@register.filter
def money(value):
    if value in (None, ""):
        return ""
    value = to_cents(Decimal(value))
    return f"{'-' if value < 0 else ''}${abs(value):,.2f}"
