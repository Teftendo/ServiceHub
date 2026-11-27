# Security implementation and boundaries

This repository is a local portfolio demonstration with opt-in fictional data. No preset credentials, private database, session cookies or configuration secrets are included in the release.

## Implemented controls

- Passwords use Argon2id with the library's recommended parameters and per-password random salts. Successful logins rehash when parameters change. Unknown-account checks perform dummy hash verification and return the same credential error as wrong/disabled accounts.
- Session cookies are random, HttpOnly, SameSite=Lax and host-only. The database stores only a digest of the session cookie, plus expiry and a per-session CSRF token. Session tokens rotate at login and are revoked at logout, password change or employee access changes.
- Authentication and role/assignment checks happen on the server. Technicians cannot obtain another employee's order by changing a URL or API body.
- JSON mutations require the application header, reject foreign origins/cross-site fetch metadata and enforce content type. Authenticated mutations also compare the session CSRF token. The application does not enable cross-origin API access.
- Fixed-window login/intake limits are persisted by client IP across server restarts. Old counters expire. Passwords, CSRF values and contact data are not recorded in audit entries.
- Models constrain input sizes, categories, statuses and prices. SQLAlchemy binds query values. User-controlled values are escaped before HTML insertion; validation responses omit submitted values.
- The public tracking response uses an explicit allowlist: status, device, estimate, stage history and public comments. It excludes customer contacts, issue text, employee identities, internal notes/comments and staff change records. Public comment authors appear as “Workshop”. A public comment is deliberately disclosed to anyone holding the link; staff choose its visibility explicitly.
- Random tracking links are bearer capabilities: possession grants the limited tracking view. Staff can replace a link; the former token then returns 404. Changing a repair's customer also replaces the token. Both operations retire its original intake fingerprint, preventing an old receipt retry from disclosing the replacement link. Ordinary unchanged requests remain idempotent.
- SQLite foreign keys, explicit transactions, serialized writes and repair versions protect relationships and concurrent changes. The seed refuses to mix fictional data into a populated non-demo database.
- Customer management and order creation/detail reassignment require an administrator on every endpoint. Technicians can read/change only their assigned repairs, including costs, comments and link replacement; inaccessible records return 404. Customer edits use a separate optimistic version and update affected repair histories/versions in the same transaction.
- Comment visibility is constrained in both schemas and SQLite. Comments and field-change records are append-only through the API. User text is escaped in comments, customer records, details and history. This protects rendered markup; it does not redact private information deliberately entered into a public comment.

## Inventory controls

Global inventory/catalog/supplier reads and manual stock mutations require an administrator. Technicians can search availability and reserve/use/release/return parts only through an assigned repair. Allocation IDs are resolved within that authorized order. Technician search and public tracking omit purchase prices and supplier contacts.

Stock mutations inherit same-origin JSON and synchronizer CSRF enforcement. Each command has an actor/operation/entity/payload-bound idempotency fingerprint and a unique request UUID. Identical retries do not duplicate movements, including concurrent use requests. Changed payloads or already resolved allocation states are rejected.

SQLite writes acquire `BEGIN IMMEDIATE` before reading balances. Version checks reject stale editors; check constraints prohibit negative physical/reserved balances and reservations exceeding stock. Physical balances, allocation state, repair history and movements commit together, including automatic release on cancellation. API movement/history records have no edit/delete endpoints.

Suppliers/parts are archived rather than deleted. Purchase and sale prices are integer cents; reservations retain immutable price/name/SKU snapshots. A part catalog edit cannot submit a direct balance override. Inventory existence also locks installation currency changes.

## Finance controls

Every `/api/v1/finances` endpoint, including dashboard, repair balances, history, CSV and PDF downloads, checks the administrator role on the server. A technician cannot gain access by guessing invoice, expense, payment or repair IDs. Public tracking never returns payment records, tax details, invoice snapshots, supplier costs, expenses, labor costs or profit. HTML workspace routes serve a data-free shell; private content loads only through authorized APIs.

Payment and refund records are append-only. Corrections append a signed reversal and optional replacement in one transaction; no edit/delete endpoint changes a posted amount. Unique request UUIDs plus actor/action/payload fingerprints prevent duplicate posts, and SQLite `BEGIN IMMEDIATE` serializes competing balance checks before committing. The server rejects overpayment, over-refund and repeat correction of an already reversed entry. Money stays in integer cents; invoice tax uses `Decimal`.

Only draft invoices can change line/contact snapshots, discount, tax rate or due date. Issuing requires the repair version to match, no unresolved part reservation and no excess payment. Issued invoices lock new quoted work/part reservations and retain saved snapshots for PDF generation. Cancelling requires net payment zero; the cancelled document and number remain for audit. A replacement gets a new number. Expense edits require an optimistic version and append a before/after record. A stock receipt can be linked to at most one cash expense.

CSV exports prefix spreadsheet formula characters in **text** fields before serialization. Numeric cents remain numeric, including signed refunds. PDF filenames derive from server-generated invoice numbers. The portfolio seed uses `example.com` contacts and no real banking/card information. This application does not process a real card or transfer, file taxes, manage credit notes or provide certified accounting controls.

## Local operation

The provided commands bind to loopback, disable proxy-header interpretation and use non-Secure cookies for local HTTP. For external hosting, configure HTTPS, `SERVICEHUB_COOKIE_SECURE=true`, accepted hostnames and explicit trusted-proxy behavior. Use operating-system permissions and backups to protect the SQLite file, which contains customer and financial data plus tracking capabilities. Database encryption, distributed deployment, email delivery, MFA and external payment processing are not implemented.

The demo seed asks for a password rather than shipping one. Its three accounts share the user-chosen demo password only as a local demonstration convenience. Create individual employee credentials for a clean installation.

An operator with local access can reset an employee password through `python -m backend.cli reset-password`; this revokes previous sessions. There is no online email-based reset flow.

## Reporting

When reporting an issue to the repository owner, include reproduction steps and affected versions. Do not include live customer data, passwords, session cookies or private tracking links in a public issue.
