import inventory
import pricing
import routing
import timeline

WORKLOADS = {
    'tuning': [
        (pricing.invoice, (
            'Return an invoice in integer cents with subtotal, coupon, tax, total and tax_by_category. '
            'Each cart line is a mapping with a nonnegative integer price, positive quantity (integer or decimal '
            'string), category retail, food or exempt, and an optional nonnegative line discount. Quantity defaults '
            'to one and category defaults to retail. Subtract the discount from price times quantity. Reject '
            'discounts exceeding that line total. The nonnegative coupon is capped at the sum of line amounts and '
            'applied in category order retail, food, exempt. Return the actual coupon applied. Tax each adjusted '
            'category separately, rounding half up to whole cents. Rates are in basis points, default 1000 for '
            'retail, 500 for food and zero for exempt. An optional policy may override retail and food. When '
            'include_tax is False every category tax is zero. Total is adjusted subtotal plus tax. Raise ValueError '
            'for invalid categories, quantities, discounts, coupons, policy or controls. An empty cart is valid.'
        ), 'Return an invoice with subtotal, coupon, tax, total and tax by category. Invalid lines raise ValueError.'),
        (timeline.summarize, (
            'Summarize sorted nonoverlapping segments within a requested half-open window. A timestamp is an '
            'integer minute from 0 to 1440 or an HH:MM string for that minute. Reject a reversed, empty or '
            'malformed interval with ValueError. Each rule has a window, an optional status (open by default, '
            'or busy or closed) and an optional integer priority (default zero). Clip each rule to the window. '
            'Where rules overlap, choose the largest priority and use the later rule in the input list on '
            'a tie. Without an active rule use the default status. Merge adjacent equal-status segments. '
            'Return a mapping with segments (records containing start, end and status) and minutes (a mapping '
            'with totals for all three statuses). If include_closed is False, omit closed segments and '
            'exclude their lengths from the totals. Empty rules are allowed. Invalid status, priority, '
            'timestamp or controls raise ValueError.'
        ), 'Summarize availability inside the given window as segments and minute totals. Invalid input raises ValueError.'),
    ],
    'control': [
        (routing.find_route, (
            'Find a route in a directed graph. The table maps a source label to a list of edge records. '
            'Each edge has a destination to, a nonnegative integer cost (default one) and a list of flags. '
            'Normalize labels and flags by stripping whitespace and case-folding. Reject invalid names, '
            'duplicate normalized source labels, malformed records, negative costs and hop limits outside '
            '0 through 8 with ValueError. A route may use only edges that have all required flags. A route '
            'does not repeat a vertex and uses at most max_hops edges. If source equals destination the '
            'zero-edge route is allowed. Return None if no route is possible. Otherwise return a mapping '
            'with the sum of edge costs and the path, including both endpoints. Choose minimum total cost, '
            'then fewest edges, then lexicographically smallest normalized path.'
        ), 'Return the cheapest route as a mapping with cost and path, or None when no route meets the restrictions.'),
        (inventory.reconcile, (
            'Apply stock events in input order. The initial mapping gives nonnegative integer on-hand counts. '
            'Normalize item names by trimming and making them uppercase. Each event has item, type and '
            'positive integer quantity. A receipt increases on-hand. Shipping decreases on-hand only if '
            'the amount is available after subtracting reservations. Reserving increases reservations '
            'only if the amount is available. Releasing decreases reservations only up to the reserved '
            'amount. In strict mode reject an impossible operation with ValueError. Otherwise skip it and '
            'record its zero-based index in rejected. A previously unseen item starts at zero. Return '
            'items with on_hand, reserved and available for each normalized name, plus rejected event '
            'indexes. Empty items appear only when include_empty is True. Invalid names, quantities and '
            'event types raise ValueError independently of strict mode.'
        ), 'Apply ordered inventory events and return item balances and rejected indexes. Strict mode raises ValueError for impossible operations.'),
    ],
}
