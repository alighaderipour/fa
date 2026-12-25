# PAYMENT_INTEGRATION

**Version:** Phase 0 v2.6.2 · **Status:** Approved · **Gateway:** ZarinPal only (BR-02)

## 1. Gateway configuration

| Setting | Purpose |
|---|---|
| `ZARINPAL_MERCHANT_ID` | Merchant identifier (environment only) |
| `ZARINPAL_SANDBOX` | Sandbox on/off |
| `ZARINPAL_REQUEST_URL`, `ZARINPAL_VERIFY_URL`, `ZARINPAL_INQUIRY_URL` | REST endpoints |
| `ZARINPAL_CALLBACK_URL` | `https://fafashirini.ir/api/v1/payments/zarinpal/callback/` (Q8a) |

Amounts are stored and sent as integer IRR with `currency = IRR`. The callback is public; the amount and status are never read from its query parameters.

## 2. Request, verify and inquiry

**Request** (payment initiation, W2): create the attempt (`initiated`), call ZarinPal outside the database transaction, persist `authority`, `authority_created_at` and move to `pending`. `authority_expires_at` stays NULL while sandbox item S5 is open.

**Verify** (`verify_from_authority`, W5-W6):

| Result | Meaning | Handling |
|---|---|---|
| code 100 | Paid | Compare amount with `attempt.amount` and the order total, then apply |
| -51 | Failed verification / no payment | `failed`, no fulfilment |
| -54 | Invalid authority | `failed` after inquiry confirmation |
| -101 | Already verified | `duplicate_success`; no second fulfilment |
| timeout / unexpected | Unknown | `needs_review(unexpected_gateway_error)` |

**Inquiry** is read-only: it refreshes gateway knowledge (paid / unpaid / unknown) and never mutates an attempt by itself. It is used by the reconciliation selectors, the admin inquiry endpoint and the expiry check. Only the shared dispatcher can mutate, and only after a verify call.

## 3. Budgets

| Budget | Setting | Counter | Effect |
|---|---|---|---|
| Automatic claims | `PAYMENT_MAX_VERIFY_ATTEMPTS=5` | `verify_attempts` | Exhausted -> `needs_review(max_verify_attempts)` |
| Manual authorisations | `PAYMENT_MAX_MANUAL_RETRIES=3` | `manual_retry_count` | Exhausted -> retry endpoint returns `409 retry_not_allowed` |
| Claims per authorisation | `PAYMENT_MAX_CLAIMS_PER_MANUAL_AUTHORIZATION=3` | `manual_authorization_claims` | Exhausted -> `needs_review(max_claims_reached)` |
| Late claims (all classes) | `PAYMENT_MAX_LATE_CLAIMS=3` | `late_claim_attempts` | Exhausted -> `needs_review(late_claim_limit_reached)` |
| Claim lease | `PAYMENT_VERIFY_LEASE_SECONDS=120` | `lease_expires_at` | Expired lease is reclaimable (class 3) |
| Authority safety window | `PAYMENT_AUTHORITY_SAFETY_WINDOW_MINUTES=30` | - | Used while S5 is open |
| Expired reconcile window | `PAYMENT_EXPIRED_RECONCILE_WINDOW_DAYS=7` | - | Class 4 horizon |

## 4. Claim paths

A claim is one guarded `UPDATE` with a single winner; the claim appends a verification event with `outcome NULL`, finalised once (W5).

| Order state | Payment status | Path |
|---|---|---|
| `pending_payment` | `pending` or `failed` | normal |
| `cancelled` | `pending`, `failed` or `cancelled` | late |
| anything else | anything else | inconsistent: reject, audit, `needs_review(unexpected_gateway_error)` |

Normal and late paths differ only in fulfilment effects:

| Effect | Normal | Late |
|---|---|---|
| Attempt | `verified` | `verified_late` |
| Order | `paid` | stays `cancelled` |
| Payment status | `successful` | `paid_after_expiry` |
| Stock/capacity counters | reserved -> consumed / committed | none |
| Sales counters | counted | none |

## 5. Late claims

Late verification never releases stock, capacity or sales counters (BR-09, BR-10). Every late claim in every class increments `late_claim_attempts`; at the limit the attempt becomes `needs_review(late_claim_limit_reached)` and an attention alert fires. The order remains cancelled and refundable/reopenable through owner actions.

## 6. Reconciliation (`payments_reconcile`)

Scheduled command; processes bounded batches. Four classes, all using the original authority and amount through the shared dispatcher:

| # | Class | Selector | Action | Outcome |
|---|---|---|---|---|
| 1 | Aged pending, no callback | `pending` and (authority expiry passed, or safety window elapsed) | inquire, then verify through dispatcher | paid -> normal/late; unpaid -> terminal |
| 2 | Authorised, unclaimed manual retry | `pending AND manual_retry_authorized_at IS NOT NULL` | claim under the manual budget | normal/late/inconsistent |
| 3 | Lease recovery | `verifying AND lease_expires_at <= now` | reclaim the lease | normal/late/inconsistent |
| 4 | Expired attempt, lost callback | `expired`, order cancelled, payment unpaid, authority present, `expired_unpaid_confirmed_at IS NULL`, within `PAYMENT_EXPIRED_RECONCILE_WINDOW_DAYS` | inquire, then verify | late if paid; else mark confirmed unpaid |

Reconciliation never creates a replacement attempt (BR-17). Inquiry unknown -> leave for the next run; after the class-4 horizon, mark `expired_unpaid_confirmed_at` and stop.

## 7. authority_expired vs authority_recheck_required

| Code | Condition | Meaning | Client action |
|---|---|---|---|
| `authority_expired` | `authority_expires_at` is set and has passed | The authority is known to be dead | Run reconcile or wait for the expiry worker; then start a new attempt |
| `authority_recheck_required` | `authority_expires_at` is NULL (S5 open) | Expiry unknown; the authority may still be alive | Do not create a new attempt; inquiry/reconcile first |

Both are `409` on `POST /orders/{number}/pay/`. Because S5 is open, the second code is the common one in v1.

## 8. Manual retry and owner controls

`POST /api/v1/admin/payments/{attempt_id}/retry-verification/` with `reason` in `max_verify_attempts`, `unexpected_gateway_error`, `max_claims_reached`, `late_claim_limit_reached` and an `evidence_note`:

1. The attempt must be `needs_review` with that reason, and `manual_retry_count < 3`.
2. `manual_retry_authorized_at` is set and `manual_retry_count` incremented; the next claim runs under the manual budget and increments `manual_authorization_claims`.
3. At 3 claims the authorisation is exhausted (`needs_review(max_claims_reached)`); another authorisation is needed for further claims.

Admin controls never bypass amount-mismatch or duplicate-payment protections (BR-28): an `amount_mismatch` attempt cannot be retried into fulfilment, and a `duplicate_success` attempt is never fulfilled twice.

## 9. Failure handling

- Verify timeout: `needs_review(unexpected_gateway_error)`; the order is unchanged.
- Worker crash mid-claim: the lease expires and class 3 reclaims.
- Callback replay: idempotent; the event is finalised once (`WHERE outcome IS NULL`).
- Gateway down: attempts stay `pending`; the expiry worker does not expire orders with unresolved attempts (BR-16).
- Any counter drift or quantity mismatch raises an attention alert for staff review.

## 10. Sandbox status

S5 is OPEN: the real ZarinPal authority lifetime has not been confirmed. Until it is, `authority_expires_at` stays NULL, the internal safety window is used for class 1, and `pay/` answers `authority_recheck_required`. Closing S5 only fills `authority_expires_at` from the gateway; no schema change is required.
