# DATABASE_SCHEMA

**Version:** Phase 0 v2.6.2 · **Status:** Approved · **Engine:** MySQL 8.4, InnoDB, utf8mb4

## 0. Conventions

- Primary keys are auto-increment `BIGINT UNSIGNED`; timestamps are `DATETIME(6)` in UTC; money is integer IRR (`BIGINT`).
- Schema is Django-managed: migration `0001_initial` creates all tables; migration `0002_triggers` creates triggers T1-T14 (raw SQL). No earlier database exists, so no legacy archives are needed (v2.6-c).
- Enumerated columns are MySQL ENUMs. Domain tables are prefixed by app: `accounts_`, `catalog_`, `discounts_`, `orders_`, `payments_`, `audit_`.
- `lock_scope` (ARCHITECTURE W9) is the only lock-acquisition helper; the lock order is never encoded in SQL indexes.

## 1. Table inventory

| App | Table | Purpose |
|---|---|---|
| accounts | `accounts_user` | Django auth user; staff/owner permission via groups |
| accounts | `accounts_customerprofile` | Optional customer contact data for orders |
| catalog | `catalog_product` | Product catalogue |
| catalog | `catalog_productvariant` | Variant, physical `stock`, `reserved_stock_quantity`, `sales_count`, `refunded_sales_count`, `sku` |
| catalog | `catalog_variantcapacity` | Capacity per `(variant, delivery_date)` with `capacity_limit` and four counters |
| catalog | `catalog_productionbatch` | Batch with `quantity`, `status`, `delivery_date` |
| catalog | `catalog_productionbatchitem` | Batch membership rows |
| catalog | `catalog_wastagerecord` | Waste of physical stock by staff |
| discounts | `discounts_coupon` | Coupon code, kind, value, limits, usage |
| discounts | `discounts_couponredemption` | Coupon use per order |
| orders | `orders_order` | Order with `number`, status, payment status, coupon, delivery date |
| orders | `orders_orderitem` | Line: variant, quantity (immutable), `fulfilment_type`, `fulfilled_at` |
| orders | `orders_orderitemstock` | Stock allocation, one per stocked item |
| orders | `orders_orderitemcapacity` | Capacity allocation, one per made-to-order/preorder item |
| orders | `orders_allocationevent` | Append-only allocation events |
| payments | `payments_paymentattempt` | ZarinPal attempt: authority, amount, status, budgets, markers |
| payments | `payments_paymentverificationevent` | Append-only claim and outcome history |
| audit | `audit_auditlog` | Durable audit of owner actions and failures |

Django framework tables (`auth_*`, `django_admin_log`, `django_content_type`, `django_migrations`, `django_session`) are created by `0001_initial` as usual.

## 2. Unique constraints

| ID | Constraint | Rationale |
|---|---|---|
| UQ-1 | `orders_order.number` | Public order number |
| UQ-2 | `payments_paymentattempt.authority` | One attempt per gateway authority |
| UQ-3 | `orders_orderitemstock.order_item_id` | At most one stock allocation per item |
| UQ-4 | `orders_orderitemcapacity.order_item_id` | At most one capacity allocation per item |
| UQ-5 | `catalog_productionbatchitem (batch_id, capacity_allocation_id)` | An allocation joins a batch once |
| UQ-6 | `discounts_coupon.code` | Coupon lookup by code |
| UQ-7 | `catalog_product.slug` | Storefront URLs |
| UQ-8 | `catalog_productvariant.sku` | Variant identity |
| UQ-9 | `catalog_variantcapacity (variant_id, delivery_date)` | One capacity row per variant and date |
| UQ-10 | `payments_paymentverificationevent.claim_token` | One event per claim token |

Together with trigger T8, UQ-3 and UQ-4 enforce BR-08 and BR-26: an item has exactly one allocation, matching its fulfilment type, never both.

## 3. Foreign keys

| ID | Column | Target | On delete |
|---|---|---|---|
| FK-1 | `orders_orderitem.order_id` | `orders_order.id` | PROTECT |
| FK-2 | `orders_orderitem.variant_id` | `catalog_productvariant.id` | PROTECT |
| FK-3 | `orders_orderitemstock.order_item_id` | `orders_orderitem.id` | PROTECT |
| FK-4 | `orders_orderitemcapacity.order_item_id` | `orders_orderitem.id` | PROTECT |
| FK-5 | `payments_paymentattempt.order_id` | `orders_order.id` | PROTECT |
| FK-6 | `payments_paymentverificationevent.attempt_id` | `payments_paymentattempt.id` | PROTECT |
| FK-7 | `orders_allocationevent.order_id` | `orders_order.id` | PROTECT |
| FK-8 | `catalog_productionbatchitem.batch_id` | `catalog_productionbatch.id` | CASCADE only from a discarded batch (T9) |
| FK-9 | `catalog_productionbatchitem.capacity_allocation_id` | `orders_orderitemcapacity.id` | PROTECT |
| FK-10 | `orders_order.coupon_id` | `discounts_coupon.id` | SET NULL |

PROTECT means allocations and events are never deleted (BR-18, BR-33).

## 4. CHECK constraints

| ID | Table | Rule |
|---|---|---|
| C-1 | `orders_orderitem` | `quantity > 0` |
| C-2 | `catalog_productvariant` | `stock >= 0 AND reserved_stock_quantity >= 0 AND sales_count >= 0 AND refunded_sales_count >= 0 AND refunded_sales_count <= sales_count` |
| C-3 | `catalog_variantcapacity` | `capacity_limit > 0` and every counter `>= 0` |
| C-4 | `orders_orderitemstock` | `generation >= 1` |
| C-5 | `orders_orderitemcapacity` | `generation >= 1` |
| C-6 | `orders_allocationevent` | previous_state rule: `(event_type IN ('reserve','stock_reserve') AND previous_state IS NULL) OR (event_type NOT IN ('reserve','stock_reserve') AND previous_state IS NOT NULL)` |
| C-7 | `payments_paymentattempt` | `amount > 0` |
| C-8 | `catalog_productionbatch` | `quantity > 0` |
| C-9 | `discounts_coupon` | `(kind = 'percent' AND percent BETWEEN 1 AND 100 AND amount = 0) OR (kind = 'fixed' AND amount > 0)` |
| C-10 | `payments_paymentverificationevent` | `(outcome IS NULL) = (finalised_at IS NULL)` |
| C-11 | `orders_order` | `number <> ''` |

## 5. Enumerated values

| Column | Values |
|---|---|
| `orders_order.status` | `pending_payment`, `paid`, `cancelled`, `refunded` |
| `orders_order.payment_status` | `pending`, `paid_unfulfilled`, `successful`, `failed`, `cancelled`, `paid_after_expiry`, `refunded` |
| `orders_orderitem.fulfilment_type` | `stocked`, `made_to_order`, `preorder` |
| `orders_orderitemstock.state` | `reserved`, `consumed`, `released`, `restored` |
| `orders_orderitemcapacity.state` | `reserved`, `committed`, `in_production`, `produced`, `released` |
| `catalog_productionbatch.status` | `planned`, `in_production`, `completed`, `discarded` |
| `payments_paymentattempt.status` | `initiated`, `pending`, `verifying`, `verified`, `verified_late`, `failed`, `duplicate_success`, `needs_review`, `expired` |
| `payments_paymentattempt.needs_review_reason` | `amount_mismatch`, `unexpected_gateway_error`, `max_verify_attempts`, `max_claims_reached`, `late_claim_limit_reached` |
| `payments_paymentverificationevent.outcome` | NULL (claim open), `verified`, `verified_late`, `failed`, `duplicate_success`, `needs_review` |
| `orders_allocationevent.event_type` | the 23 values in section 6 |

## 6. Allocation event catalog (23 event types)

| # | event_type | Allocation | Written when |
|---|---|---|---|
| 1 | `reserve` | capacity | Order creation reserves a made-to-order/preorder line |
| 2 | `stock_reserve` | stock | Order creation reserves a stocked line |
| 3 | `confirm` | capacity | Payment verified: reserved becomes committed |
| 4 | `stock_consume` | stock | Payment verified: reserved becomes consumed |
| 5 | `release_unpaid` | capacity | Expiry/cancel releases a reserved capacity line |
| 6 | `stock_release` | stock | Expiry/cancel/refund-unpaid releases a stock reservation |
| 7 | `release_paid` | capacity | Paid order cancelled, unbatched committed released |
| 8 | `batch_assigned` | capacity | Batch created or allocation assigned |
| 9 | `batch_unassigned` | capacity | Batch discarded |
| 10 | `production_start` | capacity | Batch started |
| 11 | `production_complete` | capacity | Batch completed |
| 12 | `reopen_reactivate` | both | Owner reopen reactivates a released allocation (generation + 1) |
| 13 | `reopen_failed` | both | Reopen validation failed for this item (durable, outside the savepoint) |
| 14 | `refund_unfulfilled` | capacity | Refund of a reserved capacity line |
| 15 | `refund_committed_unbatched` | capacity | Refund of unbatched committed capacity |
| 16 | `refund_committed_batched` | capacity | Refund of batched committed capacity (no counter change) |
| 17 | `refund_in_production` | capacity | Refund while in production (no capacity freed) |
| 18 | `refund_produced` | capacity | Refund while produced (no capacity freed) |
| 19 | `refund_released_order` | both | Refund of an order whose allocations were already released |
| 20 | `refund_stock_restored` | stock | Refund restored physical stock (once) |
| 21 | `refund_stock_retained` | stock | Refund kept stock because the item was fulfilled |
| 22 | `item_fulfilled` | item | Handover recorded (`fulfilled_at`) |
| 23 | `waste_recorded` | variant | Staff recorded physical waste |

Every event row carries `order_id`, `order_item_id`, `previous_state`, `new_state`, `quantity`, `generation`, `actor`, `note`, `created_at`. Events are never updated or deleted (T1, T2).

## 7. Triggers (created by `0002_triggers`)

| ID | Table / timing | Effect |
|---|---|---|
| T1 | `orders_allocationevent` BEFORE UPDATE | SIGNAL: events are append-only |
| T2 | `orders_allocationevent` BEFORE DELETE | SIGNAL: events are append-only |
| T3 | `payments_paymentverificationevent` BEFORE UPDATE | Allow only finalising an open claim (set `outcome`, `finalised_at`); reject changes to immutable columns and any update when `outcome` is already set |
| T4 | `payments_paymentverificationevent` BEFORE DELETE | SIGNAL: history is append-only |
| T5 | `orders_orderitem` BEFORE UPDATE | Reject changes to `quantity` and `fulfilment_type` (BR-04) |
| T6 | `orders_orderitemstock` BEFORE UPDATE | Reject illegal stock transitions (only S2-S7 of ARCHITECTURE W4); `restored` only from `consumed`; generation increases only together with a reopen transition |
| T7 | `orders_orderitemcapacity` BEFORE UPDATE | Reject illegal capacity transitions (only the W4 table); a `released` row leaves only through `reopen_reactivate` |
| T8 | `orders_orderitemstock` BEFORE INSERT | The parent item must have `fulfilment_type = stocked` (BR-08, BR-26) |
| T9 | `orders_orderitemcapacity` BEFORE INSERT | The parent item must have `fulfilment_type IN (made_to_order, preorder)` |
| T10 | `catalog_productionbatchitem` BEFORE INSERT | The allocation must be `committed` and the batch `planned`; `quantity` must equal the allocation quantity |
| T11 | `catalog_productionbatchitem` BEFORE UPDATE | SIGNAL: membership is immutable (BR-27) |
| T12 | `catalog_productionbatchitem` BEFORE DELETE | Allowed only while the batch is `discarded` (the discard path) |
| T13 | `payments_paymentattempt` BEFORE UPDATE | `authority` and `amount` immutable; budget counters never decrease; terminal statuses are final |
| T14 | `catalog_productionbatch` BEFORE UPDATE | Only `planned -> in_production`, `in_production -> completed`, `planned -> discarded` |

## 8. Counter equations (invariants checked by tests and an admin check)

```
reserved_stock_quantity    = SUM(q) orderitemstock WHERE state = reserved
stock                      >= reserved_stock_quantity
variant.reserved_quantity  = SUM(q) orderitemcapacity WHERE state = reserved
variant.committed_quantity = SUM(q) orderitemcapacity WHERE state = committed
variant.in_production_qty  = SUM(q) orderitemcapacity WHERE state = in_production
variant.produced_quantity  = SUM(q) orderitemcapacity WHERE state = produced
occupancy = reserved_quantity + committed_quantity + in_production_quantity + produced_quantity <= capacity_limit (per variant and delivery date)
productionbatch.quantity   = SUM(productionbatchitem.quantity)
sales_count                = SUM(item qty) WHERE sales_counted_at IS NOT NULL (per variant)
refunded_sales_count       = SUM(item qty) WHERE refund_recorded_at IS NOT NULL AND sales_counted_at IS NOT NULL
net_sales                  = sales_count - refunded_sales_count
```

Physical stock ledger: stock decreases on stock consume (S2, S7), refund never restores twice (S4 guard `stock_restored_at IS NULL AND fulfilled_at IS NULL`), and waste decreases stock with a `waste_recorded` event. `sales_count` is gross and never decremented (BR-32).

## 9. Indexes

| Table | Index | Purpose |
|---|---|---|
| `orders_order` | `(payment_status, expires_at)` | expiry scan (W8) |
| `payments_paymentattempt` | `(status, authority_created_at)` | reconciliation classes 1-3 (W7) |
| `payments_paymentattempt` | `(order_id)` | attempts per order |
| `orders_orderitemstock` | `(variant_id, state)` | stock counter checks |
| `orders_orderitemcapacity` | `(variant_id, state)` | capacity counter checks |
| `catalog_productionbatchitem` | `(batch_id)` | batch membership sums |
| `orders_allocationevent` | `(order_id, created_at)` | order history |
| `payments_paymentverificationevent` | `(attempt_id, created_at)` | attempt history |

## 10. Related documents

State machines: ARCHITECTURE W4. Lock hierarchy: ARCHITECTURE W9. Gateway selectors: PAYMENT_INTEGRATION. Error codes: API_DOCUMENTATION. Test specifications: IMPLEMENTATION_PLAN.
