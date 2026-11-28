# Order status map

`events.TRANSITIONS` is the only list of allowed moves. `handlers.set_status()` is the only code that writes `orders.status`; it locks the row and refuses any move not in the map (the database itself does not enforce it).

```
created ──> scoring ──> cleared ─────────────┐
                │                             ├──> dispatched ──> delivered
                ├──> awaiting_confirmation ─┐ │                ├──> refused
                │         │                 │ │                └──> returned
                │         └──> needs_human ─┤ │
                └──> needs_human            ├─> confirmed ─────┘
                                            └─> cancelled
cleared ──> cancelled        confirmed ──> cancelled
```

| From | To | Who moves it |
|---|---|---|
| created | scoring | worker, on `order.created` |
| scoring | cleared / awaiting_confirmation / needs_human | worker, from the risk score (low → cleared) |
| awaiting_confirmation | confirmed / cancelled / needs_human | customer's confirmation link or call result; or the seller (Confirm / Cancel) |
| needs_human | confirmed / cancelled | the seller |
| cleared, confirmed | dispatched | the seller taps **Ship** (`order.ship_requested`) |
| cleared, confirmed | cancelled | the seller cancels (added 2026-11-29, see below) |
| dispatched | delivered / refused / returned | the seller taps Delivered / Returned, or a courier result |

Cancelled, refused and returned orders put their reserved stock back exactly once.

## Change log

**2026-11-29: `cleared → cancelled` and `confirmed → cancelled` added.**
Why: orders no longer ship by themselves (the seller taps Ship), so a ready order can wait for hours. If the customer calls to cancel in that time, the seller needs a way to cancel it and return the stock. Before this change the only way out of `cleared`/`confirmed` was `dispatched`.
Tests: `tests/test_seller_flow.py` (`test_seller_can_confirm_or_cancel_and_link_stops_working` cancels a confirmed order, restores stock and refuses Ship afterwards).

**2026-11-29: automatic dispatch removed.** `orchestrator_dispatch` used to move every cleared/confirmed order to `dispatched` with a fake "TCS (demo)" courier. Now `ship_order` does it only on the seller's tap, books the courier through `couriers/`, and writes one billing row. The map itself did not change for this.
