"""Billing meter: price per shipped order, shown to the seller before it costs.

The numbers are a starting guess to test with real sellers (docs/DECISION_MEMO.md).
A row in billing_events is written once per order when it is shipped.
"""
FREE_ORDERS_PER_MONTH = 30
PRICE_PER_ORDER_RS = 15
MONTHLY_CAP_RS = 5000

# Months follow Pakistan time.
TZ = "Asia/Karachi"


def bill_for(shipped: int) -> int:
    paid = max(0, shipped - FREE_ORDERS_PER_MONTH)
    return min(paid * PRICE_PER_ORDER_RS, MONTHLY_CAP_RS)


def plan() -> dict:
    return {"free_orders": FREE_ORDERS_PER_MONTH, "price_per_order": PRICE_PER_ORDER_RS,
            "monthly_cap": MONTHLY_CAP_RS, "currency": "PKR"}


def month_usage(cur, seller_id) -> dict:
    cur.execute(
        "select count(*) from billing_events where seller_id=%s and "
        "date_trunc('month', timezone(%s, created_at)) = date_trunc('month', timezone(%s, now()))",
        (seller_id, TZ, TZ))
    shipped = cur.fetchone()[0]
    return {"shipped": shipped,
            "free_left": max(0, FREE_ORDERS_PER_MONTH - shipped),
            "bill_rs": bill_for(shipped),
            "next_order_costs_rs": 0 if shipped < FREE_ORDERS_PER_MONTH or bill_for(shipped) >= MONTHLY_CAP_RS
            else PRICE_PER_ORDER_RS,
            "capped": bill_for(shipped) >= MONTHLY_CAP_RS}


def history(cur, seller_id, months=6) -> list[dict]:
    cur.execute(
        "select to_char(date_trunc('month', timezone(%s, created_at)), 'YYYY-MM') m, count(*) "
        "from billing_events where seller_id=%s group by 1 order by 1 desc limit %s",
        (TZ, seller_id, months))
    return [{"month": m, "shipped": n, "bill_rs": bill_for(n)} for m, n in cur.fetchall()]
