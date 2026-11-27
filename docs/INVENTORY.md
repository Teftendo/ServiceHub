# Inventory operations

This is a functional portfolio demonstration with fictional suppliers and parts. It is a single-workshop, single-currency inventory. It does not place real purchase orders, send supplier messages or process payments.

## Balances and dashboard

`on_hand` is the physical quantity in the workshop. `reserved` is the part of that quantity promised to open repairs. `available = on_hand - reserved`. Every stock command maintains `0 <= reserved <= on_hand` in a serialized SQLite write transaction; database check constraints enforce the same balance invariant.

- Units on hand sum all physical units, including reserved and archived stock.
- Stock value sums `on_hand × current purchase_price_cents`. It is a current catalog cost estimate, not FIFO, weighted-average, profit or financial accounting. A receipt's actual unit cost is stored independently in its immutable movement and does not silently change the catalog cost.
- Low stock counts active SKUs with `0 < available <= minimum_stock`.
- Out of stock counts active SKUs with zero available units, including fully reserved stock. These are separate from the low-stock count.

All monetary fields use integer cents. The installation currency is locked once services, repairs or parts exist.

## Permissions

| Action                                             | Administrator | Technician            | Public visitor |
| -------------------------------------------------- | ------------- | --------------------- | -------------- |
| Global inventory dashboard, parts and stock ledger | Yes           | No                    | No             |
| Create/edit/archive parts and suppliers            | Yes           | No                    | No             |
| Manual receipt, write-off, return or correction    | Yes           | No                    | No             |
| Search active parts for an accessible repair       | Yes           | Assigned repairs only | No             |
| Reserve/use/release/return repair parts            | Yes           | Assigned repairs only | No             |
| View supplier contacts and purchase costs          | Yes           | No                    | No             |
| Private tracking total                             | Bearer link   | Bearer link           | Bearer link    |

Server dependencies enforce every endpoint. A technician cannot get another employee's repair or forge an allocation ID in an accessible repair. Their part-search response contains sale prices and availability, excluding purchase prices and supplier contacts. Public tracking exposes only the existing allowlisted repair information and the combined estimate; it does not expose inventory movements or procurement data.

## Parts and suppliers

SKUs are normalized to uppercase and remain unique across active and archived parts. Editing a part cannot directly change its physical or reserved quantity. Use a stock movement instead. Compatible model names are searchable guidance: staff must verify the actual device revision before fitting a component.

Archiving hides a part from new reservations and deliveries without removing its stock, relationships or history. Restore it to receive a new delivery. Existing reservations can still be used or released; authorized write-offs/corrections/returns can reconcile archived stock. Catalog price/name changes never rewrite a repair allocation's stored quote.

A part has a preferred supplier. Receipts can name another supplier or explicitly choose no supplier. A supplier's supplied-part list includes preferred parts and any parts with a historical receipt/opening movement from that supplier, even after changing the preferred supplier. Their delivery history excludes repair usage and unrelated stock corrections. Archiving a supplier preserves relationships and receipts, and prevents choosing it for new deliveries.

## Stock movements

| Operation          | On hand       | Reserved  | Meaning                                                |
| ------------------ | ------------- | --------- | ------------------------------------------------------ |
| Opening / receipt  | +quantity     | Unchanged | Initial stock or incoming delivery                     |
| Reserve            | Unchanged     | +quantity | Promise available stock to a repair                    |
| Use                | −quantity     | −quantity | Install a previously reserved line                     |
| Release            | Unchanged     | −quantity | Make an unused reservation available again             |
| Return from repair | +quantity     | Unchanged | Remove a used line and restore reusable physical stock |
| Manual return      | +quantity     | Unchanged | Restore unlinked, unused workbench stock               |
| Write-off          | −quantity     | Unchanged | Remove unreserved damaged/lost stock                   |
| Adjustment         | Signed change | Unchanged | Reconcile a physical count, with a mandatory reason    |

The ledger stores the employee, timestamp, quantity, signed changes, balances after the operation, price snapshot, reason and optional supplier/repair references. There are no edit/delete endpoints for movements. Correct mistakes through a new reasoned movement. A zero-quantity opening entry is allowed when creating an empty SKU; ordinary operations require a nonzero valid quantity.

## Repair lifecycle and pricing

Reserve a quantity from the repair's **Parts** panel. The server verifies both the repair version and selected part version, availability and access, then stores the SKU, name, quantity and purchase/sale-price snapshots. Reserved and used lines contribute their snapshotted sale prices to the estimate. Changing the catalog price later does not change a quoted or used allocation.

Actions apply to an entire allocation line: `reserved → used` or `reserved → released`; a used line can become `returned`. Reserve separate lines for quantities that will be used independently. Releasing/returning removes that allocation from the repair estimate while retaining its history. Use deducts physical stock only once. A different request attempting to use/return an already resolved line is rejected; an identical retry returns the existing result without another movement.

The work/service subtotal retains existing estimate items. The parts subtotal includes reserved/used allocations, and the repair total adds both. Legacy service lines may bundle materials; edit those lines when quoting stock separately to avoid counting a component twice. New demo examples split the relevant work and component prices explicitly.

Cancelling a repair releases every unused reservation in the same transaction as its status/history change. Used components remain used and priced: cancellation does not invent a physical return. Return reusable components before finalizing if appropriate. Completed/cancelled repairs lock part changes; completing a repair with unresolved reservations is refused. These actions do not record a payment or refund.

## Concurrent requests and retries

SQLite mutating requests acquire `BEGIN IMMEDIATE` before reading. Versions reject stale repair, part and supplier forms. Each stock command has a UUID idempotency key and a fingerprint bound to its actor, operation, target and complete validated payload. Retrying the same body/key cannot deduct or receive stock twice; reusing it for a different command returns 409. The UI retains that key while retrying a failed form response. On a conflict, reload saved data before issuing a new operation.

Balances, allocation state, repair totals/history and stock movements commit together. Validation failures and database exceptions roll them all back. Tests exercise two competing repairs, identical concurrent use requests, forged allocation IDs and cancellation rollback.

## Demo seed and migrations

A fresh `seed-demo` also loads 15 fictional SKUs, three suppliers, receipt/write-off/return/adjustment history and repair reservation/use examples. Re-running it preserves existing data. `init-db` only applies schema migrations and creates no inventory.

For an upgraded demo with empty inventory, run `python -m backend.cli seed-inventory` explicitly. It requires the demo flag, refuses a business database and leaves any existing inventory untouched. This extension seed never changes old repairs or their estimates. Keep the old database/configuration backed up before applying `0003_inventory`. Restore that complete backup to roll back; downgrading discards the new inventory tables and is not a backup strategy.
