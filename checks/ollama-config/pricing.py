"""Compute an invoice from a mixed cart and an explicit tax policy."""


def _quantity(value):
    if isinstance(value, bool):
        raise ValueError('boolean quantity')
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if not isinstance(value, int) or value <= 0:
        raise ValueError('invalid quantity')
    return value


def _cents(value, label):
    if type(value) is not int or value < 0:
        raise ValueError('invalid ' + label)
    return value


def _line(item):
    if not isinstance(item, dict):
        raise ValueError('line must be a mapping')
    category = item.get('category', 'retail')
    if category not in ('retail', 'food', 'exempt'):
        raise ValueError('invalid category')
    price = _cents(item.get('price'), 'price')
    quantity = _quantity(item.get('quantity', 1))
    discount = _cents(item.get('discount', 0), 'discount')
    base = price * quantity
    if discount > base:
        raise ValueError('discount exceeds line total')
    return category, base - discount


def _split_discount(totals, coupon):
    remaining = coupon
    adjusted = dict(totals)
    for category in ('retail', 'food', 'exempt'):
        applied = min(remaining, adjusted[category])
        remaining -= applied
        adjusted[category] -= applied
    return adjusted


def _policy(policy):
    if policy is None:
        return {'retail': 1000, 'food': 500, 'exempt': 0}
    if not isinstance(policy, dict) or set(policy) - {'retail', 'food'}:
        raise ValueError('invalid policy')
    rates = {'retail': 1000, 'food': 500, 'exempt': 0}
    for key, value in policy.items():
        rate = _cents(value, 'tax rate')
        if rate > 10000:
            raise ValueError('tax rate exceeds 100 percent')
        rates[key] = rate
    return rates


def invoice(lines, coupon=0, *, policy=None, include_tax=True):
    if not isinstance(lines, list) or type(include_tax) is not bool:
        raise ValueError('invalid invoice controls')
    coupon = _cents(coupon, 'coupon')
    rates = _policy(policy)
    totals = {'retail': 0, 'food': 0, 'exempt': 0}
    for item in lines:
        category, amount = _line(item)
        totals[category] += amount
    before_coupon = sum(totals.values())
    capped_coupon = min(coupon, before_coupon)
    adjusted = _split_discount(totals, capped_coupon)
    tax_by_category = {}
    for category, amount in adjusted.items():
        rate = rates[category] if include_tax else 0
        tax_by_category[category] = (amount * rate + 4999) // 10000
    subtotal = sum(adjusted.values())
    tax = sum(tax_by_category.values())
    return {
        'subtotal': subtotal,
        'coupon': capped_coupon,
        'tax': tax,
        'total': subtotal + tax,
        'tax_by_category': tax_by_category,
    }
