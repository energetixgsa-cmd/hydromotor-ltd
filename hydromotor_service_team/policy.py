"""Pure rules. One labour entry belongs to exactly one issue."""
from math import isfinite


def minutes(hours):
    if type(hours) not in (int, float) or not 0 < hours <= 24 or not isfinite(hours):
        raise ValueError('Времето трябва да е над 0 и до 24 часа.')
    value = hours * 60
    if not round(value) or abs(value - round(value)) > 0.00001:
        raise ValueError('Въвеждайте цели минути, например 1:30.')
    return round(value)


def totals(entries):
    result = {}
    for person, hours in entries:
        result[person] = result.get(person, 0) + minutes(hours)
    return {key: value / 60 for key, value in result.items()}


def issue_error(kind, symptom, primary, extra, state, cause, result):
    if not (symptom or '').strip():
        return 'Опишете симптома или планираната дейност.'
    if primary in extra:
        return 'Основната система е маркирана и като допълнителна.'
    if state == 'done':
        if kind == 'fault' and not (cause or '').strip():
            return 'Посочете установената причина.'
        if not (result or '').strip():
            return 'Опишете резултата от работата и пробата.'
    return None


def locked(state, technician, customer):
    return state not in ('new', 'planned', 'progress') or bool(technician or customer)
