# Architecture

Teftendo ServiceHub is a modular monolith for one workshop per installation. FastAPI serves the static vanilla frontend and a versioned JSON API from the same origin. The server owns validation, authorization, status transitions, prices and transactions. The browser renders API data and submits changes.

## Database

| Table             | Purpose and relationships                                                                                              |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `users`           | Unique employee emails, Argon2id hashes, administrator/technician roles and access state                               |
| `sessions`        | Hashed session tokens, synchronizer CSRF tokens and expiry; belongs to an employee                                     |
| `customers`       | Contact details, updated timestamp and optimistic edit version; one customer can have multiple repairs                 |
| `services`        | Published or archived catalogue entries with category, duration and starting price                                     |
| `repairs`         | Customer, optional service and assigned employee; status, request key, tracking token and version                      |
| `repair_history`  | Ordered status changes and optional employee actor                                                                     |
| `repair_items`    | Estimate descriptions, quantities and integer unit prices                                                              |
| `repair_comments` | Append-only body, public/internal visibility, repair, employee author and timestamp                                    |
| `repair_changes`  | Append-only repair action, actor, timestamp and JSON field differences                                                 |
| `audit_logs`      | Actual application actions and their actor/entity references                                                           |
| `settings`        | Singleton workshop details, currency and demo label                                                                    |
| `rate_limits`     | Expiring counters for login and public intake                                                                          |
| `suppliers`       | Versioned supplier contacts and archive state                                                                          |
| `parts`           | Unique normalized SKU, compatible models, prices, preferred supplier, physical/reserved balances and version           |
| `repair_parts`    | Repair/part relationship, reserved/used/released/returned state and historical quote snapshot                          |
| `stock_movements` | Immutable signed ledger, resulting balances, employee, prices, reason, supplier/repair references and idempotency data |

Foreign keys are enabled on every connection. Customer deletion is restricted while repairs refer to it. Repair history and items belong to an order; sessions belong to employees. Catalogue entries and employees are archived/disabled through the UI rather than deleted.

All timestamps are UTC Unix seconds. Money uses integer minor units. Public intake deliberately creates a customer contact snapshot for each independent request; it does not merge or overwrite an existing customer's contact data based on an unverified email address.

SQLite transactions use explicit `BEGIN`. Mutating API requests acquire `BEGIN IMMEDIATE` before reading records, serializing writers and preventing a stale read/write race. Repair versions additionally reject stale browser edits with HTTP 409. Idempotency keys protect repeated public submissions. Each request closes its session; only successful service operations commit.

## Repair lifecycle

```text
received → diagnosing → in_progress → testing → ready → completed
                  ↘ awaiting_approval ↗
                  ↘ awaiting_parts → in_progress
testing / ready → diagnosing
received / diagnosing / awaiting_approval / awaiting_parts / in_progress → cancelled
```

`backend/services/repairs.py` is the authoritative transition map. Invalid transitions are rejected by the API. Completed and cancelled orders have no next status and their estimate items are locked. Internal notes and comments can still be added by authorized employees. Every accepted status change creates both a status history entry and a staff change record in the same transaction. Estimate, assignment, detail and customer changes record their field differences. Public/internal comments are immutable through the API.

Public tracking has an explicit response allowlist and filters comments by visibility in the server serializer. It never serializes a staff repair response. Link replacement and customer transfers generate a new cryptographic token, revoke the old one and retire its intake fingerprint. Changing contact details on the same customer does not transfer ownership or change their link.

The visual tracker maps waiting states to the current real stage; returning to diagnosis moves the current marker back. Cancelled repairs keep their prior progress without claiming an active/completed stage.

## Authorization

| Capability                                                       | Public visitor | Technician    | Administrator |
| ---------------------------------------------------------------- | -------------- | ------------- | ------------- |
| View published catalogue and request repair                      | Yes            | Yes           | Yes           |
| Track through an opaque private link                             | Yes            | Yes           | Yes           |
| View workshop-wide customer/order details                        | No             | No            | Yes           |
| View/update assigned orders                                      | No             | Yes           | Yes           |
| Assign orders                                                    | No             | No            | Yes           |
| Create orders, edit customer/device/service details              | No             | No            | Yes           |
| Manage customer profiles and customer repair history             | No             | No            | Yes           |
| Add comments, edit estimates, replace links on accessible orders | No             | Assigned only | Yes           |
| Manage services, team, settings and audit                        | No             | No            | Yes           |
| Change own password                                              | No             | Yes           | Yes           |

Technician dashboard aggregates use the same assigned-only filter as repair reads. Inaccessible repairs return 404. Disabling an employee or changing their role revokes their sessions. An administrator cannot change their own role or active state through the API.

## API groups

- `/api/v1/public/settings`, `/public/services`, `/public/requests`, `/public/track`
- `/api/v1/auth/login`, `/auth/logout`, `/auth/me`, `/auth/password`
- `/api/v1/dashboard`, `/repairs`, `/repairs/{id}`, `/repairs/{id}/status`, `/repairs/{id}/items`
- `/api/v1/repairs/{id}/details`, `/repairs/{id}/items/{item_id}`, `/repairs/{id}/comments`, `/repairs/{id}/tracking-link`
- `/api/v1/customers`, `/customers/{id}`, `/customers/{id}/repairs`
- `/api/v1/services`, `/team`, `/assignees`, `/settings`, `/audit`
- `/api/v1/inventory/dashboard`, `/inventory/parts`, `/inventory/parts/{id}`, `/inventory/parts/{id}/movements`
- `/api/v1/inventory/movements`, `/inventory/suppliers`, `/inventory/suppliers/{id}`
- `/api/v1/repairs/{id}/available-parts`, `/repairs/{id}/parts`, `/repairs/{id}/parts/{allocation_id}/actions`
- `/api/v1/health`

See `/docs` or `/openapi.json` for exact methods and request schemas. JSON mutations require `X-ServiceHub-Request: 1`, same-origin checks and, for authenticated actions, `X-CSRF-Token` from `/auth/me` or `/auth/login`. Tracking uses `X-Tracking-Token`; the token is kept out of URL query strings and routine access logs.

## Workspace and aggregates

The existing `/staff` shell now has dedicated `/staff/repairs/{id}` and `/staff/customers/{id}` page URLs. These HTML shells contain no private data; API calls enforce authentication and roles. Public/auth/catalogue/team/settings modules remain in place. `repair-page.js`, `repair-create.js`, `customers.js`, `workspace-ui.js`, `activity-chart.js` and `tracking-ui.js` keep new browser responsibilities separate.

Repair filtering, sorting and pagination run in SQLite. Sort fields are allowlisted; search wildcard characters are escaped. Order creation accepts either an existing customer ID or a validated new customer, never both, and commits the customer, repair, initial estimate and history together. An idempotency UUID prevents duplicate submissions.

Dashboard counts use current repair status. “New” means received; “active” includes ready and waiting states and excludes completed/cancelled. The daily chart counts repair creation timestamps and actual transitions to completed using UTC day boundaries, zero-filling days with no events. It supports 7–90 days through the API; the UI offers 7/14/30. Recent repairs use creation time with an ID tiebreaker. All queries use the same authorization scope as repair reads, including technician aggregates.

## Setup and evolution

Alembic owns the schema. The first revision creates the tables and one non-demo settings row. It does not create users, services or repairs. `scripts/seed_demo.py` is an explicit transactional data loader with fictional records; it is separate from migrations and application startup.

`0002_operations` adds customer columns directly and creates comments/changes without rebuilding referenced tables or disabling foreign keys. It backfills customer update timestamps and imports available repair status history plus nonduplicate legacy repair audit actions into the change stream. Original rows and tokens remain intact. Legacy events have only their originally recorded detail; the populated migration test verifies fields, login, tracking, relationships and metadata. Downgrading discards new tables/fields, so restore a pre-migration backup when rolling back an installation.

The server checks the expected schema revision at startup. CLI maintenance applies migrations before local account/seed operations. No `create_all()` or automatic destructive reset is used.

## Inventory boundaries

Inventory mappings, write schemas, query helpers, commands and routes live in their corresponding `inventory.py` modules. Browser functionality is split into `inventory.js`, `inventory-ui.js` and `repair-parts.js`. The existing repair module calls the stock service only when completing/cancelling an order; it retains the existing lifecycle and authorization map. Dedicated `/staff/parts/{id}` and `/staff/suppliers/{id}` routes serve the same data-free authenticated workspace shell.

`0003_inventory` creates four new tables and indexes only. It does not rebuild or alter existing domain tables, seed records or rewrite estimates. Foreign keys restrict removal of referenced parts, repairs and suppliers; the app offers archiving instead. The populated migration test compares all original rows, including comments/change history, and verifies existing sessions and tracking capabilities afterward.

The physical balance and reserved balance are cached on each part and changed only alongside a signed movement. Transactions serialize writers before checking availability. Unique command keys plus fingerprints and allocation-state checks make retries safe. Allocation snapshots provide repair pricing independent of later catalog edits. The repair's existing estimate items remain its work/service subtotal; reserved/used parts add the parts subtotal. Sorting, tracking and completed-value aggregates use those same monetary rules.

Cancelling a repair releases all active reservations before status/history commit; any later failure rolls the release back as well. Completion rejects active reservations. Finalized repairs lock part mutations. Global inventory and procurement data remain administrator-only; assigned technicians receive a restricted part-search serializer and use authorized repair endpoints for stock actions.

The dashboard uses current balances, with disjoint active low/out-of-stock counts and current purchase-price valuation including archived/reserved physical units. Receipt unit costs remain in the ledger; no FIFO or financial accounting is implied. See [Inventory operations](INVENTORY.md) for the exact movement/state/price policies and supplier-history rules.

## Finance boundaries

`backend/models/finance.py`, `schemas/finance.py`, `services/finance.py`, `services/invoice_pdf.py` and `api/finance.py` contain the records, validation, transaction rules, PDF rendering and administrator routes. `frontend/js/finance.js` supplies the financial dashboard, payment/expense/invoice screens and repair finance panel without changing public tracking. `/staff/invoices/{id}` is a data-free HTML shell; its API, PDF and CSV resources check the administrator role.

`0004_finance` creates four tables (`invoices`, `payments`, `expenses`, `expense_changes`) and adds `repairs.labor_cost_cents NOT NULL DEFAULT 0`. The migration never creates fake transactions. Its populated migration test compares every pre-existing table row, including stock, allocations and session data. New records use restrictive foreign keys to retain history. Invoice numbers derive from committed database IDs; only draft invoices can refresh lines or change tax/discount/due date. A cancelled invoice remains stored and permits a replacement draft with a new number.

Payments are signed append-only rows. Receipt/refund/correction commands hold the SQLite write lock before checking the current sum and invoice/order limit. Unique UUID keys and actor/action/body fingerprints make identical retries safe. Corrections post a reversal plus optional replacement in one transaction. Expenses are editable by version; every change gets a before/after record. Linking a receipt to a cash expense is unique, and stock receipts themselves never contribute to cash outflows.

The dashboard derives cash flow from payment and expense records. Repair cost uses used-part purchase-price snapshots and explicit labor costs. Gross margin uses completed repairs with issued invoices, excluding the invoice tax, then subtracts repair cost. The period selects UTC activity; unpaid invoices are those issued in the period with their current outstanding balance. This is an operational demo calculation, not a general ledger. Full definitions and limitations are in [Financial rules](FINANCES.md).

### Finance API

- `GET /api/v1/finances/dashboard` — period totals, monthly chart and repair/service/category analytics.
- `GET/POST /api/v1/finances/payments`, `POST /finances/refunds`, `POST /finances/payments/{id}/correct` — signed history and commands.
- `GET /api/v1/finances/repairs/{id}/balance`, `PATCH /finances/repairs/{id}/labor-cost` — order integration.
- `GET/POST /api/v1/finances/expenses`, `GET/PATCH /finances/expenses/{id}` — expense records and change history.
- `GET/POST /api/v1/finances/invoices`, `GET/PATCH /finances/invoices/{id}`, `POST /finances/invoices/{id}/refresh|issue|cancel`, `GET /finances/invoices/{id}/pdf` — invoice lifecycle and snapshot output.
- `GET /api/v1/finances/export.csv?kind=payments|expenses|invoices` — protected CSV.

## Official references

- [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/)
- [SQLAlchemy SQLite transactions](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html)
- [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
- [Argon2-cffi API](https://argon2-cffi.readthedocs.io/en/stable/api.html)
- [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
