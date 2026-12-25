NOOR POS PHASE 2 - INVENTORY HEALTH REPORTS

Added /stock/insights, a read-only inventory health page protected by the existing stock.view permission.
Shows expired positive stock, batches expiring within 90 days, low stock based on item reorder threshold, active items with no eligible stock, and negative batch quantities.
Added a link from the existing Stock by batch screen. Does not alter stock quantities, purchases, sales, database schema, or existing records.

Test on a backup/copy first. ZIP and Python syntax checks passed. Full Windows application/runtime and database test not performed in this environment.
