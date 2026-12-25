# BRIEF

**Project:** fafashirini.ir · **Document version:** Phase 0 v2.6.2 · **Status:** Approved specification · **Date:** 2026-12-25

## 1. Product

fafashirini.ir is a single-origin, Persian-language (RTL) online shop for bakery and confectionery products. Customers browse a catalogue, build an order (optionally with a coupon), pay online through ZarinPal and receive an order number. Staff manage physical stock, production capacity for made-to-order and preorder items, payment problems, production batches, refunds and order reopening.

**Stack:** Django 5.2 (REST API) · MySQL 8.4 / InnoDB · Vue 3 single-page application.

## 2. Actors and surfaces

| Actor | Surface | Authentication |
|---|---|---|
| Customer | `/` (Vue storefront), `/api/v1/...` | anonymous or session |
| Staff / owner | `/admin/` (Vue dashboard), `/api/v1/admin/...` | session + CSRF |
| Django admin user | `/django-admin/` (path from `DJANGO_ADMIN_PATH`) | session |
| ZarinPal | callback `/api/v1/payments/zarinpal/callback/` | public endpoint |
| Workers | expiry worker, `payments_reconcile`, verification dispatcher | internal |

## 3. Scope of v1

**Included:** catalogue and variants; physical stock; production capacity by variant and delivery date; orders and order items with `fulfilment_type` (`stocked`, `made_to_order`, `preorder`); coupons; ZarinPal payment request/verify/inquiry; bounded payment verification; reconciliation; unpaid-order expiry; production batches (create, start, complete, discard); fulfilment recovery; full refunds; owner-authorised reopening; append-only allocation and verification events; audit log; admin API and Vue admin.

**Excluded:** SMS, email, OTP, phone/email verification or automated account recovery (Q7); partial refunds; partial production of a single order item; multiple gateways; carrier integration.

## 4. Core concepts

| Concept | Meaning |
|---|---|
| Order | Customer purchase with 1..n order items, an order status and a payment status |
| Order item | One variant line with `fulfilment_type` and immutable quantity |
| Stock allocation | `orders_orderitemstock` row for a stocked line (hard inventory reservation) |
| Capacity allocation | `orders_orderitemcapacity` row for a made-to-order/preorder line |
| Production batch | Group of capacity allocations for one variant and delivery date |
| Payment attempt | One ZarinPal authority with status, budgets and verification history |
| Verification event | Append-only record of every payment claim and its outcome |
| Allocation event | Append-only record of every stock/capacity allocation operation |

## 5. Business requirements

| ID | Requirement |
|---|---|
| BR-01 | Storefront is Persian RTL on a single origin; amounts are integer IRR. |
| BR-02 | ZarinPal is the only payment gateway. |
| BR-03 | Orders have a public order number, an order status (`pending_payment`, `paid`, `cancelled`, `refunded`) and a payment status (`pending`, `paid_unfulfilled`, `successful`, `failed`, `cancelled`, `paid_after_expiry`, `refunded`). |
| BR-04 | Each order item declares `fulfilment_type` and quantity; quantity is immutable after creation. |
| BR-05 | Stocked lines are tracked against physical stock; made-to-order and preorder lines against production capacity per variant and delivery date. |
| BR-06 | Physical stock is hard-reserved at order creation; available stock = `stock - reserved_stock_quantity`. |
| BR-07 | Capacity occupancy = reserved + committed + in_production + produced, always ≤ capacity limit. |
| BR-08 | Each order item has exactly one allocation matching its fulfilment type. |
| BR-09 | Late verification never releases stock, capacity or sales counters. |
| BR-10 | Payment after expiry yields `verified_late` and `paid_after_expiry` with no stock, capacity or sales movement. |
| BR-11 | A production batch quantity always equals the sum of its allocations' quantities. |
| BR-12 | Refunds are full-order only (no partial refunds). |
| BR-13 | A refund never frees capacity for an allocation that is in production or produced. |
| BR-14 | Only an owner-authorised reopen may reactivate a released allocation. |
| BR-15 | Every owner action requires an evidence note; inquiry reference where available. |
| BR-16 | Unresolved payment attempts block expiry of their order. |
| BR-17 | A replacement payment attempt is created only after authoritative non-payment. |
| BR-18 | One allocation per order item; allocations are never reused or deleted. |
| BR-19 | Admin actions are performed by authenticated staff over session auth with CSRF. |
| BR-20 | All money and inventory changes are idempotent and auditable. |
| BR-21 | Callbacks are idempotent and verified against the gateway before any state change. |
| BR-22 | Order expiry releases reservations; production delivery dates are per batch. |
| BR-23 | Full refunds are allowed from `paid_unfulfilled`, `paid_after_expiry` and successful paid orders. |
| BR-24 | Handover is recorded per order item (`fulfilled_at`); refunds restore stock only for unfulfilled items. |
| BR-25 | Every stock or capacity mutation runs in one transaction that locks in the single global hierarchy: order → payment attempt → variant → capacity row → order item → stock allocation → capacity allocation → production batch → batch item → coupon. |
| BR-26 | No order item may hold both a stock and a capacity allocation. |
| BR-27 | Production batch membership is derived from `catalog_productionbatchitem` and is immutable after creation. |
| BR-28 | Admin payment controls never bypass amount-mismatch or duplicate-payment protections. |
| BR-29 | Unresolved payment states are protected from expiry; late claims keep the late path; authority validity is documented (`authority_expired` vs `authority_recheck_required`). |
| BR-30 | Retries and owner recovery are bounded and audited: automatic attempts, manual authorisations, claims per authorisation, late claims, one savepoint per reopen. |
| BR-31 | Allocation rows are the per-line source of truth; aggregate counters always equal the allocation sums; batches cannot represent a quantity different from their allocations. |
| BR-32 | `sales_count` is gross and never decremented; `refunded_sales_count` records refunds; net = gross − refunded; stock is restored at most once. |
| BR-33 | Allocation events are append-only; failed owner operations are audited even when the business operation is rolled back. |

## 6. Owner decisions

| ID | Status | Content |
|---|---|---|
| Q1–Q5 | OPEN | Unchanged owner decisions from earlier revisions; not restated or resolved here. |
| Q6 | CLOSED–CONFIRMED | Session authentication with CSRF; cookies HttpOnly, Secure in production, SameSite=Lax, host-only. |
| Q7 | CLOSED–CONFIRMED | No SMS, email, OTP, verification or automated account recovery in v1. |
| Q8a | CLOSED–CONFIRMED | Single origin `https://fafashirini.ir`; Vue at `/`; API under `/api/`; callback `/api/v1/payments/zarinpal/callback/`; `www` → apex 301; no `api.` subdomain. |
| Q8b | OPEN | Go-live checklist. |
| Q9 | CLOSED–CONFIRMED | `/admin/` Vue staff dashboard; `/django-admin/` Django Admin; `DJANGO_ADMIN_PATH` configurable; admin security is authentication-based, not URL-based. |

## 7. Sandbox confirmations

S1–S4 were confirmed in earlier revisions (unchanged). **S5 is OPEN:** the real ZarinPal authority lifetime has not yet been confirmed; `authority_expires_at` stays NULL and the internal safety window is used (see PAYMENT_INTEGRATION).

## 8. Glossary

Stocked · made-to-order · preorder · allocation · generation · occupancy · available stock · late verification · reopen · recovery · durable audit · claim · budget · authority.

## 9. Recorded assumptions (owner acknowledgement pending)

| ID | Assumption |
|---|---|
| v2.6-a | An order may mix stocked and made-to-order items. |
| v2.6-b | Handover is recorded per order item (policy B). |
| v2.6-c | Legacy archives are not needed because no earlier database exists. |
