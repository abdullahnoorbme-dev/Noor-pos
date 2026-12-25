DRAP registered-medicine reference data
=======================================
File: drap_registry.json.gz  (built by tools/build_drap_data.py)

Source: Drug Regulatory Authority of Pakistan (DRAP) - Pharmaceutical Product Price Index and Registered Drugs Index.
Compiled from the open GitHub project UnknownEng/sasta-dawa-finder (data/medicines.json, data/registry.json), synced November 2026.
That project does not publish a licence; the underlying records are DRAP's public regulatory listings. This extract is bundled for
local use inside NOOR POS only.

DRAP describes these lists as provisional; they may contain errors, omissions or out-of-date prices. Prices are maximum retail prices
per pack in PKR. Always confirm with DRAP (https://www.dra.gov.pk) and your suppliers.

Cleaning applied: expired registrations ("-EX") removed; the priced and unpriced lists merged; brand + strength (+ pack) used to keep each
variant separate; veterinary / non-human products flagged; misspelled generic names corrected where they closely match the drug library.
