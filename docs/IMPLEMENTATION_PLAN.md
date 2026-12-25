# IMPLEMENTATION_PLAN

**Version:** Phase 0 v2.6.2 · **Status:** Phase 0 = documentation only; Phase 1 not started

## 1. Phase 0 (this deliverable)

Seven approved documents in `docs/`: BRIEF, ARCHITECTURE, DATABASE_SCHEMA, API_DOCUMENTATION, PAYMENT_INTEGRATION, IMPLEMENTATION_PLAN, DEPLOYMENT. No application code, migrations or tests exist yet.

## 2. Phase 1 build order

| Step | Deliverable | Depends on | Milestone |
|---|---|---|---|
| 1 | Project skeleton: Django 5.2, settings split, MySQL 8.4, pytest-django harness on real MySQL | DEPLOYMENT | M1 |
| 2 | `0001_initial` + `0002_triggers`; catalog models; capacity rows; accounts; `DJANGO_ADMIN_PATH` | 1 | M1 |
| 3 | `lock_scope` + order creation + allocations + events (W1, W4, W9) | 2 | M2 |
| 4 | Payments: attempt model, ZarinPal client (fake in tests), dispatcher, apply, callback (W2, W3, W5, W6) | 3 | M3 |
| 5 | Expiry worker + `payments_reconcile` (W7, W8) | 4 | M3 |
| 6 | Production batches (W10) | 3 | M4 |
| 7 | Refund, reopen, recovery, handover (W11, W13, W14, W15) | 5, 6 | M5 |
| 8 | Admin API (W16) | 7 | M5 |
| 9 | Vue storefront and admin dashboard | 8 | M6 |
| 10 | Deployment runbook validation (backup/restore, partial DDL recovery) | 9 | M6 |

## 3. Test harness

All tests run against **real MySQL 8.4**, never SQLite: triggers, CHECKs, `FOR UPDATE`, ENUMs and the locking order are MySQL-specific. Concurrency tests use separate connections in threads and assert single-winner outcomes.

## 4. MySQL test specifications P60-P138

### A. Order creation and allocations (P60-P71)

| ID | Test | Expected |
|---|---|---|
| P60 | Create stocked order | `reserved_stock_quantity +q`; `stock` unchanged; `stock_reserve` event with NULL previous_state |
| P61 | Create made-to-order order | Capacity `reserved +q`; `reserve` event |
| P62 | Create preorder with delivery date | Capacity row for `(variant, delivery_date)` used |
| P63 | Mixed order | Exactly one allocation per item matching `fulfilment_type` |
| P64 | Insufficient stock | `409 stock_below_reserved`; no order, allocation or counter change |
| P65 | Capacity exceeded | `409 capacity_unavailable`; nothing written |
| P66 | Coupon valid / invalid | Usage incremented / `409 coupon_invalid` with no order |
| P67 | Two concurrent creations, same variant, last unit | Exactly one succeeds; `stock >= reserved_stock_quantity` |
| P68 | Concurrent capacity creation | Occupancy never exceeds `capacity_limit` |
| P69 | Quantity 0 or bad fulfilment type | `400 invalid_quantity` / `400 invalid_fulfilment_type` |
| P70 | Creation events | `reserve` / `stock_reserve` rows appended, never updated |
| P71 | Lock order instrumentation | Locks acquired 3 -> 4 -> 10, ascending ids, deduplicated |

### B. Payment verification (P72-P87)

| ID | Test | Expected |
|---|---|---|
| P72 | Callback, code 100, amount matches | Order `paid`/`successful`; stock consumed; capacity committed; sales counted |
| P73 | Duplicate callback | Second call changes nothing; one finalised event |
| P74 | Late verification | `verified_late`, `paid_after_expiry`, order stays cancelled, no counter change |
| P75 | Amount mismatch | `needs_review(amount_mismatch)`; no fulfilment; admin retry refused |
| P76 | Code -51 | Attempt `failed`; order unchanged |
| P77 | Code -54 after inquiry | Attempt `failed` |
| P78 | Code -101 | `duplicate_success`; no second fulfilment |
| P79 | Verify timeout | `needs_review(unexpected_gateway_error)` |
| P80 | Two workers claim at once | One guarded UPDATE wins; one event per claim |
| P81 | Five automatic claims used | `needs_review(max_verify_attempts)`; alert |
| P82 | Manual retry authorisation | Claim runs under manual budget; `manual_retry_count +1` |
| P83 | Three claims under one authorisation | Exhausted -> `needs_review(max_claims_reached)` |
| P84 | Late claim limit | `needs_review(late_claim_limit_reached)` on the 4th late claim |
| P85 | Inconsistent state combination | Rejected, audited, `needs_review` |
| P86 | Stale worker finalises | `WHERE outcome IS NULL` blocks overwrite |
| P87 | `pay/` responses | 200 `resumed:true`, 201 `resumed:false`, 409 `authority_recheck_required`, `payment_in_progress`, `order_not_payable` |

### C. Expiry and reconciliation (P88-P97)

| ID | Test | Expected |
|---|---|---|
| P88 | Expire unpaid order | Stock reservation released, capacity reserved released, events `release_unpaid`/`stock_release` |
| P89 | Expiry with unresolved attempt | Order stays `pending_payment` |
| P90 | Expiry sets payment status | `payment_status = cancelled` |
| P91 | Class 1 selector | Only aged pending attempts without callback |
| P92 | Class 2 selector | Only `manual_retry_authorized_at` attempts |
| P93 | Class 3 lease reclaim | Expired lease reclaimed; a live lease is not |
| P94 | Class 4 expired attempt | Lost callback reconciled within the window |
| P95 | Reconciliation creates no attempt | Attempt count unchanged |
| P96 | Inquiry unknown | Attempt left for the next run |
| P97 | After the horizon | `expired_unpaid_confirmed_at` set; selector stops |

### D. Production batches (P98-P105)

| ID | Test | Expected |
|---|---|---|
| P98 | Create batch FIFO | Members are oldest `committed` allocations; `quantity = SUM(items)` |
| P99 | Start batch | `planned -> in_production`; allocations `committed -> in_production`; `production_start` |
| P100 | Complete batch | `in_production -> completed`; allocations -> `produced`; quantity re-validated |
| P101 | Discard batch | `planned -> discarded`; items deleted; allocations stay `committed`; `batch_unassigned` |
| P102 | Illegal transition | T14 rejects `planned -> completed`, `completed -> ...` with `409 invalid_batch_transition` |
| P103 | Membership immutability | UPDATE of a batch item rejected by T11 |
| P104 | Quantity mismatch | `409 batch_quantity_mismatch`; no status change |
| P105 | Concurrent batch creation | Same capacity rows serialized at level 8; no allocation in two batches |

### E. Refunds (P106-P114)

| ID | Test | Expected |
|---|---|---|
| P106 | Refund of a reserved stock line | Released, reservation -q, stock unchanged, no sales change |
| P107 | Refund of consumed unfulfilled | Stock restored once; `refund_stock_restored` |
| P108 | Refund of consumed fulfilled | Stock retained; `refund_stock_retained`; event only |
| P109 | Refund while in production | No capacity counter freed; `refund_in_production` |
| P110 | Refund while produced | No capacity freed; `refund_produced` |
| P111 | Refund committed unbatched | Released; committed -q; `refund_committed_unbatched` |
| P112 | Refund committed batched | No counter change; `refund_committed_batched` |
| P113 | Second refund | `409 refund_not_applicable`; nothing written twice |
| P114 | Refunded sales counter | `refunded_sales_count` increases only for counted items; `sales_count` never decreases |

### F. Reopen (P115-P121)

| ID | Test | Expected |
|---|---|---|
| P115 | Reopen a `paid_after_expiry` order | Released allocations go to `consumed`/`committed`; generation +1; order `paid` |
| P116 | One invalid item | Whole savepoint rolled back; `reopen_failed` events; audit row; 409 |
| P117 | No partial reopen | No item changed when the operation fails |
| P118 | Reopen of a non-`paid_after_expiry` order | `409 reopen_not_applicable` |
| P119 | Counters after reopen | All counter equations hold |
| P120 | Stock no longer available | Guarded stock update fails; 409; no partial state |
| P121 | Concurrent reopen | Order-level lock serializes; second call sees fresh state |

### G. Recovery and handover (P122-P127)

| ID | Test | Expected |
|---|---|---|
| P122 | Recover `paid_unfulfilled` | Missing confirmation completed; allocations no longer reserved |
| P123 | Recover with non-reserved allocation | `409 recovery_not_applicable` |
| P124 | Handover | `fulfilled_at` set once; `item_fulfilled` event |
| P125 | Duplicate handover | `409 fulfilment_already_recorded` |
| P126 | Refund after handover | Stock retained for fulfilled item |
| P127 | Handover of a released item | `409 item_not_fulfillable` |

### H. Audit, events and constraints (P128-P134)

| ID | Test | Expected |
|---|---|---|
| P128 | UPDATE / DELETE an allocation event | MySQL error from T1 / T2 |
| P129 | Finalise a verification event twice; DELETE | T3 rejects the second finalisation; T4 rejects delete |
| P130 | Change an order item quantity | T5 rejects |
| P131 | Insert a stock allocation for a made-to-order item | T8 rejects (and UQ-3 / UQ-4 hold BR-08, BR-26) |
| P132 | Allocation event previous_state rule | CHECK C-6 rejects creation events with a state and transition events without one |
| P133 | Delete a batch item of a live batch | T12 rejects; allowed only for `discarded` |
| P134 | Change a terminal attempt | T13 rejects; budgets never decrease |

### I. Security and API contract (P135-P138)

| ID | Test | Expected |
|---|---|---|
| P135 | Anonymous / non-staff admin call | 401 / 403 |
| P136 | Missing CSRF on a session mutation | 403 `csrf_failed` |
| P137 | Public callback | Reachable anonymously; idempotent; no amount trust |
| P138 | Error contract | Every documented code returns its documented HTTP status; result page states match API_DOCUMENTATION section 2 |

## 5. Definition of done for Phase 1

All P60-P138 pass against MySQL 8.4; counter equations (DATABASE_SCHEMA section 8) verified; lock-order instrumentation clean; no unresolved item from BRIEF sections 6-7 silently assumed (S5 handled as documented); deployment runbook executed once on a staging copy.
