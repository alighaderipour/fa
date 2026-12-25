# ARCHITECTURE

**Version:** Phase 0 v2.6.2 · **Status:** Approved · **Companions:** BRIEF, DATABASE_SCHEMA, API_DOCUMENTATION, PAYMENT_INTEGRATION, IMPLEMENTATION_PLAN, DEPLOYMENT

## 1. System context

```
Vue SPA (/) --HTTPS--> Django 5.2 API (/api/) --> MySQL 8.4 InnoDB
                            |
                            +--> ZarinPal REST (payment request / verify / inquiry)
Cron --> expiry worker, payments_reconcile
```

Single origin `https://fafashirini.ir`: Vue at `/`, API under `/api/`, ZarinPal callback `/api/v1/payments/zarinpal/callback/`, Vue staff dashboard `/admin/`, Django Admin `/django-admin/` (`DJANGO_ADMIN_PATH`). `www` 301-redirects to apex; no `api.` subdomain (Q8a). Browser mutations use session authentication with CSRF (Q6).

## 2. Components

| Component | Responsibilities | Primary tables |
|---|---|---|
| Storefront API | catalogue, order creation, payment initiation, result page | `orders_order`, `orders_orderitem`, allocations |
| Payment service | ZarinPal client, `verify_from_authority`, `apply_verification` | `payments_paymentattempt`, `payments_paymentverificationevent` |
| Reconciliation | `payments_reconcile`, candidate classes 1-4, reclaims | payment attempts |
| Expiry worker | cancel unpaid orders, release reservations | orders, allocations |
| Production service | batch create/start/complete/discard, quantity validation | `catalog_productionbatch`, `catalog_productionbatchitem` |
| Recovery service | `recover_fulfilment`, `reopen_order`, `refund_order`, handover, waste | allocations, orders |
| Admin API | staff-only endpoints; all mutations go through services | all |
| Audit | durable records of owner actions and failures | audit table |
| `lock_scope` | the single lock-acquisition helper | none |

Every service that mutates stock or capacity calls `lock_scope` (W9). No service writes a counter without the matching allocation transition in the same transaction.

## 3. Workflows

### W1 Order creation
1. Validate lines: `fulfilment_type` in (`stocked`,`made_to_order`,`preorder`), quantity > 0 (BR-04).
2. `lock_scope(variant_ids, capacity_keys, coupon_ids)` - levels 3 -> 4 -> 10 (no order row exists yet).
3. Stocked line: guarded `UPDATE catalog_productvariant SET reserved_stock_quantity = reserved_stock_quantity + %s WHERE id = %s AND stock - reserved_stock_quantity >= %s`; 0 rows -> `409 stock_below_reserved`.
4. Made-to-order/preorder line: locking aggregate read of occupancy; `occupancy + q > capacity_limit` -> `409 capacity_unavailable`.
5. Insert order (`pending_payment` / `pending`), items, exactly one matching allocation per item (`reserved`), and `reserve` / `stock_reserve` events.
6. Apply the coupon with its validity guard and increment its usage.
All steps run in one transaction (BR-25, BR-31).

### W2 Payment initiation
- Create an attempt (`initiated` -> `pending`) with `authority`, `amount`, `authority_created_at`; call ZarinPal outside the database transaction and persist the authority afterwards.
- `POST /api/v1/orders/{no}/pay/`: `200 resumed:true` (live attempt exists), `201 resumed:false` (new attempt), `409 authority_expired`, `409 authority_recheck_required`, `409 payment_in_progress`, `409 order_not_payable`.
- A replacement attempt is created only after authoritative non-payment (BR-17, BR-29).

### W3 Callback
Public and idempotent (BR-21). The callback's authority is looked up; amount and status are never trusted from callback parameters. The attempt is claimed through the dispatcher (W5) and verified with ZarinPal before any state change. Duplicate callbacks find the attempt claimed or terminal and change nothing.

### W4 Allocations, capacity and stock

**Capacity allocation `orders_orderitemcapacity`** - states `reserved`, `committed`, `in_production`, `produced`, `released`.

| From -> To | Caller | reserved | committed | Event |
|---|---|---|---|---|
| insert -> `reserved` | order creation | +q | - | `reserve` |
| `reserved` -> `committed` | verification, recovery | -q | +q | `confirm` |
| `reserved` -> `released` | expiry, unpaid cancel, refund unpaid | -q | - | `release_unpaid` / `refund_unfulfilled` |
| `committed` -> `committed` | batch assign / discard | - | - | `batch_assigned` / `batch_unassigned` |
| `committed` -> `in_production` | batch start | - | - | `production_start` |
| `in_production` -> `produced` | batch complete | - | - | `production_complete` |
| `committed` (unassigned) -> `released` | refund / cancel | - | -q | `refund_committed_unbatched` / `release_paid` |
| `committed` (assigned) -> `committed` | refund | - | - | `refund_committed_batched` |
| `in_production` -> `in_production` | refund | - | - | `refund_in_production` |
| `produced` -> `produced` | refund | - | - | `refund_produced` |
| `released` -> `released` | refund of paid_after_expiry | - | - | `refund_released_order` |
| `released` -> `committed` | **reopen only**, generation +1 | - | +q | `reopen_reactivate` |
| `released` -> `released` | reopen failure | - | - | `reopen_failed` |

No release is possible from `in_production` or `produced`; no transition out of `released` other than reopen; generation changes only on reopen.

**Stock allocation `orders_orderitemstock`** - states `reserved`, `consumed`, `released`, `restored`.

| # | From -> To | Caller | stock | reserved_stock | Event | Guard |
|---|---|---|---|---|---|---|
| S1 | insert -> `reserved` | order creation | - | +q | `stock_reserve` | available check |
| S2 | `reserved` -> `consumed` | verification, recovery | -q | -q | `stock_consume` | `stock_consumed_at IS NULL` |
| S3 | `reserved` -> `released` | expiry, cancel, refund unpaid | - | -q | `stock_release` | state `reserved` |
| S3b | `reserved` -> `released` | refund of `paid_unfulfilled` | - | -q | `stock_release` | sales never counted |
| S4 | `consumed` -> `restored` | refund, unfulfilled | +q | - | `refund_stock_restored` | `stock_restored_at IS NULL AND fulfilled_at IS NULL` |
| S5 | `consumed` -> `consumed` | refund, fulfilled | - | - | `refund_stock_retained` | event only, no UPDATE |
| S6 | `released` -> `released` | refund of paid_after_expiry | - | - | `refund_released_order` | event only |
| S7 | `released` -> `consumed` | **reopen only**, generation +1 | -q | - | `reopen_reactivate` | guarded stock update |
| S8 | `restored` -> `restored` | repeat refund | - | - | rejected `409 refund_not_applicable` | - |
`reacquire()` validates only; every counter and stock effect belongs to the transition, so each consumption decrements stock exactly once.

### W5 Verification dispatcher (`verify_from_authority`)

```python
def claim_allowed(attempt, source, now):
    if attempt.active_budget == 'manual':
        if attempt.status == 'pending':
            return attempt.manual_retry_authorized_at is not None
        if attempt.status == 'verifying':
            return attempt.lease_expires_at <= now
        return False
    if attempt.verify_attempts >= PAYMENT_MAX_VERIFY_ATTEMPTS:
        return False
    return True
```

A claim is one guarded `UPDATE` with a single winner: it clears the manual marker, sets `status=verifying`, the lease and `claim_token`, and appends a `PaymentVerificationEvent` with `outcome NULL`.

| Current state | Order state | Claim path |
|---|---|---|
| `pending` or lease reclaim | `pending_payment`, payment `pending`/`failed` | normal |
| `pending`, reclaim or expired-reconcile | `cancelled`, payment `pending`/`failed`/`cancelled` | late |
| any other combination | any | inconsistent: reject, audit, `needs_review(unexpected_gateway_error)` |

| Budget | Setting | Counter |
|---|---|---|
| Automatic claims | `PAYMENT_MAX_VERIFY_ATTEMPTS=5` | `verify_attempts` |
| Manual authorisations | `PAYMENT_MAX_MANUAL_RETRIES=3` | `manual_retry_count` |
| Claims per authorisation | `PAYMENT_MAX_CLAIMS_PER_MANUAL_AUTHORIZATION=3` | `manual_authorization_claims` |
| Late claims (all classes) | `PAYMENT_MAX_LATE_CLAIMS=3` | `late_claim_attempts` |

When a limit is reached the attempt moves to `needs_review(max_claims_reached)` or `needs_review(late_claim_limit_reached)`, an attention alert is raised, and the automatic dispatcher stops.

### W6 Apply verification

HTTP verify runs outside the transaction. The apply step runs in one locked transaction: amount comparison, authority identity, duplicate-success check, state transitions, allocation effects, then event finalisation with `UPDATE ... WHERE outcome IS NULL`, so a stale worker cannot overwrite an outcome.

| Gateway result | Attempt | Order |
|---|---|---|
| 100, amount matches, normal | `verified` | `paid` / `successful` |
| 100, late | `verified_late` | `paid_after_expiry` (no stock, capacity or sales) |
| 100, authority already paid | `duplicate_success` | no second fulfilment |
| -51 or -54 | `failed` | unchanged |
| 100, amount mismatch | `needs_review(amount_mismatch)` | unchanged |
| timeout or unexpected | `needs_review(unexpected_gateway_error)` | unchanged |

### W7 Reconciliation (`payments_reconcile`)

| # | Class | Selector |
|---|---|---|
| 1 | Aged pending, no callback | `pending` and (authority expiry passed, or safety window elapsed) |
| 2 | Authorised, unclaimed manual retry | `pending AND manual_retry_authorized_at IS NOT NULL` |
| 3 | Lease recovery | `verifying AND lease_expires_at <= now` |
| 4 | Expired attempt, lost callback | `expired`, order cancelled, payment unpaid, authority present, `expired_unpaid_confirmed_at IS NULL`, within `PAYMENT_EXPIRED_RECONCILE_WINDOW_DAYS` |

Every class uses the original authority and amount through the shared dispatcher. Reconciliation never creates a replacement attempt; authoritative non-payment makes the attempt terminal.

### W8 Expiry

Orders in `pending_payment` whose window has elapsed with **no unresolved attempt** are cancelled, their reservations released (`release_unpaid` / `stock_release`), and `payment_status` set to `cancelled`. Unresolved attempts protect the order (BR-16, BR-29).

### W9 Locking and concurrency

| Level | Table |
|---|---|
| 1 | `orders_order` |
| 2 | `payments_paymentattempt` |
| 3 | `catalog_productvariant` |
| 4 | `catalog_variantcapacity` |
| 5 | `orders_orderitem` |
| 6 | `orders_orderitemstock` |
| 7 | `orders_orderitemcapacity` |
| 8 | `catalog_productionbatch` |
| 9 | `catalog_productionbatchitem` |
| 10 | `discounts_coupon` |

Rules: ascending primary key within each level; capacity rows by `(variant_id, delivery_date)`; ids de-duplicated and sorted; the union of all ids is locked level by level before any validation or aggregate read; aggregates and stock are read with locking reads (`FOR UPDATE`) because MySQL's default `REPEATABLE READ` snapshot may be stale; the level-3 variant row serializes both stock and capacity. Order creation locks 3, then 4, then 10 because no order row exists yet. No service locks a coupon before a variant.

Per-operation levels: creation 3,4,10; verification, expiry and recovery 1-7; refund and reopen 1-9; batches 1,3,4,5,7,8,9; handover 1,5 and 6 or 7.

Transaction boundaries: validation and mutation share one transaction. Reopening uses exactly **one** inner savepoint for the whole multi-item operation (W13). Expected business failures are audited in the outer transaction; a `DatabaseError` rolls the outer transaction back and the audit is retried in a fresh transaction, or logged with an alert when the database is unavailable.

### W10 Production batches

| Operation | Batch | Allocations | Event |
|---|---|---|---|
| Create/assign (FIFO from `committed`) | insert `planned`, `quantity = sum of allocations` | stay `committed` | `batch_assigned` |
| Start | `planned -> in_production` first | `committed -> in_production` | `production_start` |
| Complete | `in_production -> completed` first, re-validate quantity | `in_production -> produced` | `production_complete` |
| Discard | `planned -> discarded`, delete items | stay `committed` | `batch_unassigned` |

Only `planned -> in_production`, `in_production -> completed` and `planned -> discarded` are legal; trigger T14 rejects every other status change. Batch membership is derived from `catalog_productionbatchitem` and is immutable after creation.

### W11 Refunds (`refund_order`)

Order-wide and atomic: all items are locked, each item is dispatched on its own allocation state, and the order status changes once at the end. Full refunds only.

| Allocation state | Capacity effect | Stock effect |
|---|---|---|
| `reserved` | `refund_unfulfilled`: released, reserved -q | `stock_release`: reservation -q, physical stock unchanged, no sales change |
| `committed`, unassigned | `refund_committed_unbatched`: released, committed -q | n/a |
| `committed`, assigned | `refund_committed_batched`: none | n/a |
| `in_production` | `refund_in_production`: none | n/a |
| `produced` | `refund_produced`: none | n/a |
| `released` | `refund_released_order`: none | none |
| `consumed`, unfulfilled | n/a | `refund_stock_restored`: stock +q once |
| `consumed`, fulfilled | n/a | `refund_stock_retained`: none |

`refunded_sales_count` increases by q only when `sales_counted_at IS NOT NULL`, guarded by `refund_recorded_at`; `sales_count` is never decremented.

### W12 Events and audit

`orders_allocationevent` is append-only (23 event types; catalog in DATABASE_SCHEMA). `payments_paymentverificationevent` has one row per claim, finalised once. Triggers forbid UPDATE and DELETE. Owner actions and failures write durable audit rows carrying the evidence note.

### W13 Reopening (`reopen_order`)

Order-wide and atomic with exactly one inner savepoint: lock all levels, validate every allocation (`released`, order `paid_after_expiry`), then inside the savepoint validate and process every item, applying generations, counters, stock, item markers, events and the order status. Any failure rolls the whole savepoint back; `reopen_failed` events and an audit row are then written in the outer transaction and the API returns 409. No partial reopening exists.

### W14 Recovery and owner actions

- `recover_fulfilment`: only for `paid_unfulfilled` orders whose allocations are `reserved`; completes the missing confirmation.
- `retry_verification_after_review`: allowed reasons `max_verify_attempts`, `unexpected_gateway_error`, `max_claims_reached`, `late_claim_limit_reached`; an evidence note is required.
- `reopen_order`, `refund_order`, waste recording (`waste_recorded`) and handover are staff-authorised with evidence notes.

### W15 Handover

Per order item: `POST /api/v1/admin/orders/{id}/items/{item_id}/fulfil/` sets `fulfilled_at` once and writes an `item_fulfilled` event. Refunds restore stock only for unfulfilled items.

### W16 Admin API and permissions

Staff-only session endpoints under `/api/v1/admin/`; CSRF enforced; every mutating endpoint delegates to a service above; responses use per-allocation result arrays when an order has several items.

## 4. Owner decisions (summary)

Q6, Q7, Q8a and Q9 are CLOSED-CONFIRMED (BRIEF section 6). Q1-Q5 and Q8b remain OPEN; sandbox S5 remains OPEN.

## 5. Invariants

1. Exactly one allocation per order item, matching its fulfilment type.
2. Capacity counters equal the allocation sums; stock is never below its reservations.
3. Sales counters equal the sum of counted items; refunds never create sales.
4. Batch quantity equals the sum of its allocations.
5. Every event is append-only and every failure is audited.
6. No unresolved payment state is ever expired.

## 6. Security

Session authentication with CSRF (Q6); cookies HttpOnly, Secure in production, SameSite=Lax and host-only; staff-only admin endpoints; the callback validates with the gateway instead of trusting query parameters; secrets come only from environment variables (DEPLOYMENT).

## 7. Observability

Structured logs with correlation ids, attention alerts (manual claims exhausted, late claims exhausted, counter drift, quantity mismatch) and a health endpoint. Metrics: attempts by status, `needs_review` reasons, late claims, reconciliation batch sizes and invariant failures.

## 8. Cross-document map

- Business rules: BRIEF section 5.
- Tables, triggers and event catalog: DATABASE_SCHEMA.
- Endpoints and errors: API_DOCUMENTATION.
- Gateway flows and budgets: PAYMENT_INTEGRATION.
- Tests and milestones: IMPLEMENTATION_PLAN.
- Runtime configuration and runbooks: DEPLOYMENT.
