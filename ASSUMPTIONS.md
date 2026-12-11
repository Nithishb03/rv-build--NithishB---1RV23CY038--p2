# Assumptions – Shadowfax Rider COD Reconciliation

## 1. SF3005 – Exact Duplicate Collection

- The two identical collection records for SF3005 (R1, ₹2,100, UPI, 20:06) are treated as a duplicate entry.
- Count only one ₹2,100 collection.
- Flag the second record as `EXACT_DUPLICATE`.
- Preserve the duplicate in the exception details.

## 2. SF3009 – Multiple Collection Entries

- Two collection records exist for R5, each for ₹299, at different timestamps (12:56 and 19:00).
- Treat the earlier entry (12:56) as the matched collection.
- Place the later entry (19:00) in a separate suspense/exception bucket.
- Do not include the second ₹299 in matched rider collections.
- Flag the shipment as `MULTIPLE_COLLECTIONS`.

## 3. SF3007 – Negative Amount and Rider Mismatch

- The expected rider R3 has a valid collection of ₹799.
- The negative ₹200 entry recorded by R4 is quarantined and excluded from rider collection totals.
- Flag the negative entry with `NEGATIVE_AMOUNT` and `RIDER_MISMATCH`.
- Keep the valid ₹799 collection for R3.

## 4. SF3022 – Rider and Amount Mismatch

- The expected record belongs to R3 for ₹299.
- The actual collection was recorded by R1 for ₹1,250.
- Attribute the ₹1,250 collection to R1 because R1 is the recorded collecting rider.
- Treat the expected ₹299 as uncollected for R3.
- Flag the shipment with `RIDER_MISMATCH` and `AMOUNT_MISMATCH`.
- Do not silently transfer the collection to R3.

## 5. SF3023 – Missing Collection

- The expected amount is ₹299 for R4.
- Since no collection record exists, treat the collected amount as ₹0.
- Report a ₹299 shortfall with `MISSING_COLLECTION`.

## 6. SF3024 – Missing Collection

- The expected amount is ₹299 for R5.
- Since no collection record exists, treat the collected amount as ₹0.
- Report a ₹299 shortfall with `MISSING_COLLECTION`.

## 7. SF3100 – Zero Expected COD

- The expected COD amount is ₹0 for R2.
- A missing collection entry for this shipment is treated as settled.
- Do not report it as a missing collection.
- Identify it as `ZERO_COD`.

## 8. SF3999 – Unexpected Shipment

- SF3999 has a collection of ₹650 recorded by R3 but has no matching expected COD record.
- Do not include this amount in matched rider collection totals.
- Keep the ₹650 in R3's separate unmatched/suspense amount.
- Flag the record as `UNEXPECTED_SHIPMENT`.
- Do not discard the collection.

## 9. SF3003 – Amount Mismatch

- The expected amount is ₹499 for R4.
- The actual recorded collection is ₹399.
- Accept ₹399 as the actual collected amount.
- Report a ₹100 shortfall with `SHORT_COLLECTION`.

## 10. SF3022 – Amount Formatting

- The collection amount "1,250" is treated as a valid amount of ₹1,250.
- Remove the thousands separator during numeric conversion.
- Keep the normalized amount for reconciliation.
- Record a `FORMAT_NORMALIZED` warning.

## General Reconciliation Rules

- Use `shipment_id` to match expected COD records with collection records.
- Expected amounts belong to the rider listed in the expected COD file.
- Actual collections belong to the rider listed in the collections file.
- Missing expected collections count as ₹0 collected.
- Quarantined and suspense amounts must remain visible but must not silently affect matched rider totals.
- Report shipment-level exceptions separately so that offsetting differences do not hide individual errors.
- Calculate monetary difference as:

  `Difference = Expected Amount - Matched Collected Amount`
