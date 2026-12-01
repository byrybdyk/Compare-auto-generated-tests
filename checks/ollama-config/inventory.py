"""Reconcile stock after ordered receipts, shipments and reservations."""


def _name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('invalid item')
    return value.strip().upper()


def _number(value, allow_zero):
    if type(value) is not int or value < int(not allow_zero):
        raise ValueError('invalid quantity')
    return value


def _starting(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError('snapshot must be a mapping')
    state = {}
    for name, quantity in snapshot.items():
        normalized = _name(name)
        if normalized in state:
            raise ValueError('duplicate item')
        state[normalized] = [_number(quantity, True), 0]
    return state


def _event(value):
    if not isinstance(value, dict) or 'item' not in value:
        raise ValueError('invalid stock event')
    operation = value.get('type')
    if operation not in ('receive', 'ship', 'reserve', 'release'):
        raise ValueError('unsupported event')
    return _name(value['item']), operation, _number(value.get('quantity'), False)


def _apply(stock, operation, quantity):
    available = stock[0] - stock[1]
    if operation == 'receive':
        stock[0] += quantity
    elif operation == 'ship' and quantity < available:
        stock[0] -= quantity
    elif operation == 'reserve' and quantity <= available:
        stock[1] += quantity
    elif operation == 'release' and quantity <= stock[1]:
        stock[1] -= quantity
    else:
        return False
    return True


def reconcile(snapshot, events, *, strict=True, include_empty=False):
    if not isinstance(events, list) or type(strict) is not bool or type(include_empty) is not bool:
        raise ValueError('invalid controls')
    state = _starting(snapshot)
    rejected = []
    for index, value in enumerate(events):
        item, operation, quantity = _event(value)
        stock = state.setdefault(item, [0, 0])
        if not _apply(stock, operation, quantity):
            if strict:
                raise ValueError('insufficient stock')
            rejected.append(index)
    items = {}
    for name, (on_hand, reserved) in state.items():
        if on_hand or reserved or include_empty:
            items[name] = {'on_hand': on_hand, 'reserved': reserved, 'available': on_hand - reserved}
    return {'items': items, 'rejected': rejected}
