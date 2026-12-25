# NOOR POS

Unified pharmacy, clinical and retail management software.

## Start

For a fresh installation, run the ZIP's top-level `INSTALL_NOOR_POS.bat`. It creates a private
`.venv`, installs the required packages and creates a Windows desktop shortcut. The first
launch opens the Admin account setup page.

The complete user guide is available at `manual/NOOR_POS_User_Manual.pdf` (editable Word copy
is beside it). Once signed in, open the **User Manual** tab.

## Main areas

- Home and dashboards
- Transaction / Sales, held sales, returns, customer advances and POS counters
- Purchases, purchase orders, quotations, stock, batches, warehouses and transfers
- Clinical patient records and review workflows
- Medicine Instructions — separate patient handouts, not part of Sales
- Reports, accounts, journal entries and cash book
- Printer Studio, staff roles, internal chat, audit and system checks

Medicine Instructions lets staff select frequency and meal timing and prints the corresponding
English and Urdu wording on a separate handout. Directions must match the authorised prescription
or verified professional instructions. NOOR POS does not prescribe, calculate or recommend doses.

## Data safety

The package contains no `data` folder or business database. On first launch, NOOR POS creates
`data/noor.db` and `data/secret.key`. Back up the complete `data` folder regularly. Never delete
or overwrite it during an application update.

## LAN access

The desktop shortcut starts the app on port 5001 and listens on local network interfaces.
For other devices on the same trusted LAN, run `ALLOW_NOOR_POS_LAN.bat` as Administrator once,
then run `SHOW_NOOR_POS_LAN_ADDRESS.bat`. Do not expose the service directly to the public internet.


## DDInter 2.0 offline interaction reference

This build includes a compressed local copy of the DDInter 2.0 interaction-pair CSV data supplied by the user (`reference_data/ddinter_pairs.json.gz`). It contains 222383 original CSV rows, 160235 unique unordered DDInter drug-ID pairs and 1939 distinct ingredient names. Duplicate pairs are consolidated and the most severe supplied level is retained. Severity levels are Major, Moderate, Minor or Unknown. The supplied CSVs do not include effect descriptions or management advice; NOOR displays that limitation and asks staff to verify in an authoritative current reference. This is a reference aid, not a safety clearance or substitute for pharmacist judgement.

The uploaded archive did not contain a licence file. The user stated they have commercial-use permission; retain the separate permission/attribution documentation with your project. Dataset attribution: DDInter 2.0.
