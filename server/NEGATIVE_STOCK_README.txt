NOOR POS - NEGATIVE STOCK UPDATE
================================

Sales are now allowed when available unexpired stock is insufficient.
The available batches are consumed FEFO first; the shortage is recorded in
a special NEGATIVE-STOCK ledger batch and appears as a negative quantity on
the Stock by batch page.

When a purchase is entered for that item, the received quantity first clears
the outstanding negative balance. Any quantity left after clearing the
shortage is added to the received batch. Example: stock 0, sell 5 => -5;
purchase 8 => negative shortage cleared and stock becomes +3.

This changes stock movement logic only; it does not create or backdate a
purchase invoice. It applies to new sales and purchases after this update.
Existing historical stock is not automatically rewritten.
