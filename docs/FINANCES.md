# Financial rules

Teftendo ServiceHub is a fictional portfolio demo, not a payment gateway or certified accounting system. All demonstration identities, workshop contacts and invoices use fictional data and `example.com` addresses. No bank or card numbers are stored. The UI is English and the bundled seed uses EUR.

## Money, time and reporting

- All persisted money values and API amounts use **integer cents**. Tax is calculated by the server with `Decimal` and half-up rounding after the invoice discount: `taxable = line subtotal − discount`; `tax = round_half_up(taxable × tax_rate_bps / 10000)`. The frontend never supplies the invoice total.
- Financial periods use UTC Unix seconds and a half-open `[start, end)` interval. The UI's inclusive end date is sent as the following UTC midnight. The default view covers the past 90 days; the API accepts at most five years.
- **Payments received** sums positive posted entries. **Refunds & reversals** is the magnitude of negative entries, including corrections. **Net payments** is their signed sum. **Expenses** sums recorded cash expense rows by their occurrence date. **Net cash flow = net payments − expenses**. It is cash movement, not profit.
- **Unpaid invoices issued in period** sums the current remaining balances of issued invoices whose issue date falls in the selected period. Drafts and cancelled invoices are excluded. A balance is never negative.
- **Repair costs** are used-part *historical purchase-price snapshots* plus explicitly entered internal labor costs on repairs completed in the selected period. Previous repairs migrate with labor cost zero; enter known costs before interpreting margins.
- **Gross repair profit** includes only completed repairs with an issued invoice: frozen invoice total **minus the invoice tax** and repair costs. It excludes operating expenses, financing, tax obligations and uninvoiced completed repairs. It is a demonstration operational margin, not accounting net profit.
- The monthly chart groups signed payments by posting month and expenses by occurrence month. Popular services count actual completed repairs. Expense categories and the profitability table use the same selected period.
- A stock receipt changes inventory and its valuation, but **does not become an expense automatically**. Record a cash purchase once under Expenses, optionally linked to its receipt. Each receipt can be linked to only one expense. Used-part cost belongs to gross repair margin and is not subtracted a second time from cash flow.

## Payment ledger

Administrators record a full or partial receipt using `cash`, `card` or `bank_transfer`. The server rejects an amount above the order balance. Before an issued invoice, the order's current work plus reserved/used part estimate is the limit; after issue, the invoice total is the limit. A cancelled repair cannot receive new payments. There is no external processor or automatic confirmation that money moved outside this application.

Refunds are negative entries and cannot exceed the current net amount received. To correct a positive entry, the server atomically writes a negative reversal and, if the corrected amount is nonzero, a positive replacement. The original entry remains visible. A corrected entry cannot be corrected again; its replacement can. The resulting net amount must remain between zero and the current order/invoice total.

Every payment/refund/correction carries a caller-generated UUID and an actor/action/body fingerprint. Retrying the same request returns its existing result. Reusing the UUID for different data returns 409. SQLite `BEGIN IMMEDIATE` serializes competing writers before balance checks; concurrent overpayments cannot both commit. Payment rows have no edit/delete endpoint.

## Expenses

Categories are parts purchase, rent, equipment, transport and other. Each row stores a date, amount, description, optional supplier and optional linked stock receipt. Editing requires the current version and writes an immutable before/after record with employee and timestamp. Changing an expense can restate an earlier period's cash totals; the full change history remains visible. Supplier IDs and linked receipts are validated on the server. Stock movement values are never treated as a cash expense by themselves.

## Invoice lifecycle

1. Create a **Draft** for an existing, non-cancelled repair. Work/service items and only **used** parts are copied from that repair. Reserved or returned parts are excluded. The draft also snapshots workshop and customer contact fields. Its number is unique and based on the database ID.
2. Change the draft due date, discount and tax rate or use **Refresh lines** after editing the repair. Issuing refuses a stale repair version, unresolved part reservations, a past due date or payments exceeding the invoice total.
3. **Issued** invoices have frozen line descriptions, quantities, prices, tax rate, discount, totals and contact snapshots. The server blocks changes to quoted work and billed part allocations on that repair. Changing a customer or stock catalog afterward does not rewrite the invoice. Repairs may still progress through their status flow.
4. The displayed status derives from the signed payment balance and due date: **Partially paid**, **Paid** or **Overdue**; the persisted lifecycle state remains issued. The PDF is generated from saved invoice snapshots, never live catalog fields. It has a white minimal layout and marks demo invoices prominently.
5. Cancel an invoice only after refunding its net payments to zero. Cancellation keeps the old invoice and number for history. A new draft can then be created for the repair with a new number. No automatic credit note or tax filing is generated.

One draft or issued invoice may exist for a repair at a time; SQLite serialized writes enforce the check. Invoice PDFs and CSV exports are administrator-only. CSV escapes leading spreadsheet formula characters in text fields while keeping numeric cents numeric. Public tracking exposes neither invoices nor payments, expenses, procurement costs or profit.

## Existing demonstration installations

`0004_finance` is additive: four new tables and a `repairs.labor_cost_cents` column with default zero. It never seeds financial rows. After backing up and applying migrations, run `python -m backend.cli seed-finance` **only** for an existing fictional demo if you want sample invoices, payments and expenses. The command refuses a non-demo database and leaves any nonempty financial ledger untouched. `seed-demo` on a new database already includes the fictional financial dataset. A clean database stays empty.
