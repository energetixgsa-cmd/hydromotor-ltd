from decimal import Decimal, ROUND_HALF_UP


def validate_selection(invoices):
    if not invoices or any(m.move_type != 'out_invoice' or m.state != 'posted'
                           or not m.name or m.name == '/' for m in invoices):
        raise ValueError('Select one or more posted customer invoices.')
    if len({m.company_id for m in invoices}) != 1:
        raise ValueError('Select invoices from a single company.')
    if len({m.commercial_partner_id for m in invoices}) != 1:
        raise ValueError('Select invoices for a single customer.')


def _decimal(value, minimum_zero=False):
    result = Decimal(str(value))
    if not result.is_finite() or result < 0 or (not minimum_zero and not result):
        raise ValueError('Enter positive dimensions and net weight for each pallet and a non-negative total tare.')
    return result


def _plain(value):
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _volume(value):
    return format(value.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP), 'f')


def calculate(pallets, tare):
    if not pallets:
        raise ValueError('Add at least one pallet.')
    tare = _decimal(tare, minimum_zero=True)
    rows = []
    volumes = Decimal(0)
    nets = Decimal(0)
    for number, (length, width, height, net) in enumerate(pallets, 1):
        length, width, height, net = map(_decimal, (length, width, height, net))
        volume = length * width * height / 1_000_000
        volumes += volume
        nets += net
        rows.append({'number': number, 'dimensions': ' × '.join(map(_plain, (length, width, height))),
                     'volume': _volume(volume), 'net': _plain(net)})
    return rows, {'count': len(rows), 'volume': _volume(volumes), 'net': _plain(nets),
                  'tare': _plain(tare), 'gross': _plain(nets + tare)}
