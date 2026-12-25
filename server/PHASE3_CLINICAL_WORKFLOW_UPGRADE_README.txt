NOOR POS - PHASE 3 CLINICAL WORKFLOW UPGRADE

This package builds on Phase 2 Inventory Health & Alerts.

NEW IN PHASE 3
- Export pharmacist's current clinical worklist to a UTF-8 CSV file for offline handoff, review, or follow-up coordination.
- Export is available from the Clinical Centre worklist and is protected by the existing clinical.view permission.
- Queue rows cover received prescriptions, prescriptions awaiting independent verification, refill due items, due follow-ups, allergy review, encounter review, adverse-event review, and expiring prescriptions.
- Export is generated from live application data at request time; it does not create a separate copy of clinical records in the database.

SAFETY / PRIVACY
- The CSV contains patient-identifying details (patient name and phone) and clinical queue information. Store it securely and delete it when no longer needed.
- Existing clinical safeguards, review status, and permission checks remain in place.
- This is an administrative workflow export, not medical advice or validated clinical decision support. It does not diagnose, recommend treatment, or certify medication safety.

INSTALL
- Extract this ZIP to a separate test folder.
- Preserve your current Noor POS folder and live data/database; test the updated app with a backup or copied test database first.
- Open Clinical Centre. The Pharmacist worklist now includes "Export queue CSV".

VALIDATION
- app.py passed Python syntax compilation in the build environment.
- ZIP integrity was checked after packaging.
- Full Windows runtime, authentication/permission, and real-database testing has not been performed. Test in a copy before replacing a working installation.
