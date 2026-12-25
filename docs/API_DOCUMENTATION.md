# API_DOCUMENTATION

**Version:** Phase 0 v2.6.2 · **Status:** Approved · **Base path:** `/api/v1/`

## 1. Conventions

- Single origin `https://fafashirini.ir`; Vue at `/`; API under `/api/` (Q8a).
- JSON in and out; money is integer IRR; timestamps ISO 8601 UTC; `delivery_date` is `YYYY-MM-DD`.
- Browser mutations use session authentication with CSRF header `X-CSRFToken` (Q6). Admin endpoints require staff.
- Error envelope:

```json
{"error": {"code": "stock_below_reserved", "message": "...", "details": {}}}
```

- List endpoints are paginated with `count`, `next`, `previous`, `results`.

## 2. Public endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/catalog/products/` | Product list |
| GET | `/api/v1/catalog/products/{slug}/` | Product with variants |
| GET | `/api/v1/catalog/variants/{sku}/availability/?delivery_date=` | Available stock or remaining capacity |
| POST | `/api/v1/orders/` | Create order (reserves stock/capacity) |
| GET | `/api/v1/orders/{number}/` | Order summary |
| POST | `/api/v1/orders/{number}/pay/` | Start or resume payment |
| GET | `/api/v1/payments/zarinpal/callback/` | ZarinPal return redirect |
| GET | `/api/v1/orders/{number}/result/` | Result page data |

### POST /api/v1/orders/

```json
{
  "items": [
    {"variant_sku": "CAKE-CHOC-1KG", "quantity": 2, "fulfilment_type": "made_to_order", "delivery_date": "2027-01-05"},
    {"variant_sku": "COOKIE-VANILLA-500G", "quantity": 1, "fulfilment_type": "stocked"}
  ],
  "coupon_code": "NOWRUZ10",
  "customer_name": "...",
  "phone": "...",
  "address": "...",
  "note": "..."
}
```

`201` response includes the order number and one allocation per item:

```json
{
  "number": "FA-2026-000042",
  "status": "pending_payment",
  "payment_status": "pending",
  "amount_total": 1250000,
  "allocations": [
    {"order_item_id": 7, "kind": "capacity", "state": "reserved", "quantity": 2},
    {"order_item_id": 8, "kind": "stock", "state": "reserved", "quantity": 1}
  ]
}
```

Errors: `400 validation_error`, `400 invalid_quantity`, `400 invalid_fulfilment_type`, `409 stock_below_reserved`, `409 capacity_unavailable`, `409 coupon_invalid`.

### POST /api/v1/orders/{number}/pay/

Empty body. Responses:

| Status | Body | Meaning |
|---|---|---|
| 200 | `{"attempt_id": 31, "authority": "A000...", "payment_url": "https://www.zarinpal.com/pg/StartPay/A000...", "resumed": true}` | Live attempt reused |
| 201 | same shape, `resumed: false` | New attempt created |
| 409 | `authority_expired` | Authority expiry passed; reconcile before retrying |
| 409 | `authority_recheck_required` | Expiry unknown (S5 open); inquiry first |
| 409 | `payment_in_progress` | Verification in flight |
| 409 | `order_not_payable` | Order not payable |

### GET /api/v1/payments/zarinpal/callback/

Receives `Authority` and `Status` query parameters, looks up the attempt by authority and runs the verification dispatcher. Parameters are never trusted; the amount and status come from ZarinPal verify. Duplicate callbacks are idempotent. Responds `303 See Other` to `/?order={number}&payment=return`.

### GET /api/v1/orders/{number}/result/

```json
{"number": "FA-2026-000042", "state": "paid_after_expiry", "message": "...", "amount_total": 1250000}
```

| state | Condition | UI message |
|---|---|---|
| `pending` | Payment not finished | Payment is being processed |
| `paid` | `paid` + `successful` | Order confirmed |
| `paid_unfulfilled` | Paid, confirmation incomplete | Support will confirm shortly |
| `paid_after_expiry` | `verified_late` | Paid after expiry; contact support |
| `failed` | Last attempt failed, no live attempt | Payment failed; retry |
| `cancelled` | Order cancelled | Order expired |
| `refunded` | Order refunded | Order refunded |
| `review` | Attempt `needs_review` | Payment under review |

## 3. Admin endpoints (staff session, CSRF)

All under `/api/v1/admin/` (Q9: the Vue dashboard lives at `/admin/`).

| Method | Path | Purpose | Required body |
|---|---|---|---|
| GET | `/orders/?status=&payment_status=&q=` | Order list | - |
| GET | `/orders/{id}/` | Order detail with items, allocations, attempts | - |
| POST | `/orders/{id}/reopen/` | Owner reopen | `reason`, `evidence_note`, `inquiry_reference` (optional) |
| POST | `/orders/{id}/refund/` | Full refund | `reason`, `evidence_note` |
| POST | `/orders/{id}/items/{item_id}/fulfil/` | Record handover | `note` (optional) |
| POST | `/orders/{id}/recover-fulfilment/` | Recover `paid_unfulfilled` | `evidence_note` |
| GET | `/payments/attempts/?status=&reason=` | Attempts, including `needs_review` | - |
| POST | `/payments/{attempt_id}/retry-verification/` | Manual authorisation | `reason` (allowed list), `evidence_note` |
| POST | `/payments/{attempt_id}/inquiry/` | Read-only gateway inquiry | - |
| GET | `/production-batches/?variant_id=&delivery_date=` | Batch list | - |
| POST | `/production-batches/` | Create batch (FIFO from committed) | `variant_id`, `delivery_date`, `allocation_ids` (optional) |
| POST | `/production-batches/{id}/start/` | Start | - |
| POST | `/production-batches/{id}/complete/` | Complete | - |
| POST | `/production-batches/{id}/discard/` | Discard | `evidence_note` |
| POST | `/variants/{id}/waste/` | Record waste | `quantity`, `reason` |
| GET | `/audit/?order_id=&actor=` | Audit log | - |

Owner actions (`reopen`, `refund`, `retry-verification`, `discard` with loss, waste) require an evidence note (BR-15). The retry `reason` must be one of `max_verify_attempts`, `unexpected_gateway_error`, `max_claims_reached`, `late_claim_limit_reached`.

### Per-allocation response arrays

Operations spanning several items return one result per allocation. Reopen example (`409` shown; a `200` has `"ok": true` and `"rolled_back": false`):

```json
{
  "order_id": 42,
  "ok": false,
  "rolled_back": true,
  "results": [
    {"order_item_id": 7, "allocation": "orderitemstock", "allocation_id": 11, "previous_state": "released", "new_state": "consumed", "generation": 2, "event": "reopen_reactivate", "ok": true},
    {"order_item_id": 8, "allocation": "orderitemcapacity", "allocation_id": 12, "previous_state": "released", "new_state": "released", "generation": 1, "event": "reopen_failed", "ok": false, "error": "allocation_not_reopenable"}
  ]
}
```

The same array shape is used by refund (`refund_*` events) and recovery. When `rolled_back` is true nothing was applied, even for entries with `"ok": true`.

## 4. Error codes

| code | HTTP | Where |
|---|---|---|
| `validation_error` | 400 | Any body validation |
| `invalid_quantity` | 400 | Order creation, waste |
| `invalid_fulfilment_type` | 400 | Order creation |
| `not_authenticated` | 401 | Admin endpoints |
| `not_staff` | 403 | Admin endpoints |
| `csrf_failed` | 403 | Session mutations |
| `not_found` | 404 | Unknown order, attempt or item |
| `order_not_payable` | 409 | Payment initiation |
| `payment_in_progress` | 409 | Payment initiation |
| `authority_expired` | 409 | Payment initiation |
| `authority_recheck_required` | 409 | Payment initiation |
| `stock_below_reserved` | 409 | Order creation |
| `capacity_unavailable` | 409 | Order creation |
| `coupon_invalid` | 409 | Order creation |
| `reopen_not_applicable` | 409 | Reopen |
| `refund_not_applicable` | 409 | Refund |
| `recovery_not_applicable` | 409 | Recover fulfilment |
| `retry_not_allowed` | 409 | Retry verification |
| `invalid_batch_transition` | 409 | Batch start/complete/discard |
| `batch_quantity_mismatch` | 409 | Batch complete/create |
| `item_not_fulfillable` | 409 | Handover |
| `fulfilment_already_recorded` | 409 | Handover |
| `method_not_allowed` | 405 | Wrong verb |
| `rate_limited` | 429 | Throttled endpoints |
| `server_error` | 500 | Unexpected failure (audited) |

## 5. Security notes

- Admin access is authentication-based, not URL-based: hiding `/django-admin/` behind `DJANGO_ADMIN_PATH` is not a security control (Q9).
- The callback endpoint is public by design and performs gateway verification before any state change (BR-21).
- No SMS, email or OTP endpoints exist in v1 (Q7).
