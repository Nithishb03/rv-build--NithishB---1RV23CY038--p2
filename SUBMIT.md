# 1. How to run

## Requirements

- Python 3 (developed and tested with Python 3.14)
- `streamlit` (listed in `requirements.txt`; installed version `1.68.0`)
- Original input files in `data/`:
  - `data/p2_expected_cod.csv`
  - `data/p2_collections.csv`

## Installation

Create a virtual environment in the project directory and install the dependency:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run Unit Tests (Optional)

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Start the Application

```bash
.venv/bin/streamlit run app.py
```

## Local URL

- `http://localhost:8501`

# 2. My first prompt

I used **Antigravity with Gemini Hydrogen** as my AI coding tool. My exact first prompt in the conversation was:

```text
We are building a Shadowfax Rider COD Cash Reconciliation application based on the provided problem statement.

For this task, ONLY inspect the existing problem statement and the two CSV files:
- p2_expected_cod.csv
- p2_collections.csv

Your tasks:
1. Identify all columns in both CSV files and explain their meanings based on the actual data.
2. Report the number of rows in each file.
3. Identify all unique rider IDs.
4. Identify data-quality issues and unusual records using actual shipment IDs and row values.
5. Check for duplicate rows, multiple collection entries, missing expected/actual matches, unexpected shipment IDs, rider mismatches, negative amounts, zero amounts, and inconsistent amount formats.
6. Show the exact records supporting every identified issue.
7. Explain which records could affect rider-wise totals.

STRICT RULES:
- Do not create, edit, or delete any files.
- Do not write application code.
- Do not make assumptions or decide how anomalies should be handled.
- Do not modify the CSV data.
- Do not create Git commits.
- Do not invent data or shipment IDs.

At the end, provide a concise report of findings and list the decisions that the developer must make before implementation.

This is an inspection-only task. Wait for further instructions.
```

# 3. Assumptions I made

Before writing code, I finalized all ten data-anomaly decisions and general rules in `ASSUMPTIONS.md`:

1. **`SF3005` – Exact Duplicate Collection:** Two identical collection rows (`R1`, ₹2,100, `UPI`, `20:06`) are deduplicated so ₹2,100 is counted once, and the second record is flagged as `EXACT_DUPLICATE` and preserved in exception details.
2. **`SF3009` – Multiple Collection Entries:** Two ₹299 `CASH` records exist for `R5` at different timestamps (`12:56` and `19:00`). The earlier entry (`12:56`) is treated as the matched collection, the later entry (`19:00`) is placed into suspense/exceptions without affecting matched rider totals, and the shipment is flagged `MULTIPLE_COLLECTIONS`.
3. **`SF3007` – Negative Amount and Rider Mismatch:** `R3` has the valid ₹799 collection, while `R4`'s negative `-200` entry is quarantined, excluded from matched rider collection totals, and flagged with `NEGATIVE_AMOUNT` and `RIDER_MISMATCH`.
4. **`SF3022` – Rider and Amount Mismatch:** Expected under `R3` for ₹299, but recorded by `R1` for ₹1,250. The ₹1,250 collection is attributed to `R1` (the recorded collecting rider), `R3`'s ₹299 is treated as uncollected, and the shipment is flagged `RIDER_MISMATCH` and `AMOUNT_MISMATCH` without transferring the collection to `R3`.
5. **`SF3023` – Missing Collection:** Expected ₹299 for `R4` with no collection row is treated as ₹0 collected and reported as a ₹299 shortfall with `MISSING_COLLECTION`.
6. **`SF3024` – Missing Collection:** Expected ₹299 for `R5` with no collection row is treated as ₹0 collected and reported as a ₹299 shortfall with `MISSING_COLLECTION`.
7. **`SF3100` – Zero Expected COD:** Expected ₹0 for `R2` with no collection row is treated as settled (`ZERO_COD`), not as a missing collection.
8. **`SF3999` – Unexpected Shipment:** Collection of ₹650 recorded by `R3` with no expected record is excluded from matched rider totals, held in `R3`'s separate unmatched/suspense bucket, and flagged `UNEXPECTED_SHIPMENT` without discarding it.
9. **`SF3003` – Amount Mismatch:** Expected ₹499 for `R4` with ₹399 collected is accepted as ₹399 collected and reported as a ₹100 shortfall with `SHORT_COLLECTION`.
10. **`SF3022` – Amount Formatting:** The string `"1,250"` is normalized by stripping the thousands comma to `1250` and flagged with a `FORMAT_NORMALIZED` warning.

General rules applied across all records:
- Match records using `shipment_id`.
- Expected amounts belong to the rider in the expected COD file, and actual collections belong to the rider in the collections file.
- Missing expected collections count as ₹0 collected.
- Suspense and quarantined amounts remain visible separately and do not affect matched rider totals.
- Shipment-level exceptions remain visible so offsetting differences (such as `SF3009` and `SF3024` for `R5`) do not hide individual errors.
- Monetary difference is calculated as `Difference = Expected Amount - Matched Collected Amount`.

# 4. One thing AI got wrong / how I caught it

When generating `ASSUMPTIONS.md` locally, the AI introduced minor wording and formatting drift compared to the canonical version already committed on GitHub (for example, adding inline backticks around identifiers and changing phrasing such as `Identify it as ZERO_COD` to `Flag it as ZERO_COD` and `Record a FORMAT_NORMALIZED warning` to `Flag a FORMAT_NORMALIZED warning`).

I caught this during Git synchronization before pushing, when `git fetch origin` showed that `origin/main` already contained the first commit (`8e7f87847c38b519d45624a439e926bd48ea2c6d`, `Declare COD reconciliation assumptions`), and a `git diff` comparison revealed the differences against the local `ASSUMPTIONS.md`. To fix it without overwriting remote history or adding an extra commit, I backed up the local file and synchronized local `main` directly to `origin/main`, keeping the original first commit unchanged with only `ASSUMPTIONS.md`.

# 5. One bug / how I fixed it

When integrating `app.py` with `reconciliation.py`, the shipment exception dictionaries returned by `reconcile()` only included `expected_rider` and human-readable `notes`, and did not expose an `actual_collecting_rider` field directly. This affected the Shipment-Wise Exceptions table in the Streamlit dashboard, where I needed to display the actual collecting rider(s) clearly for multi-rider and mismatched shipments—specifically `SF3022` (collected by `R1` instead of expected rider `R3`) and `SF3007` (valid `799` collected by `R3` alongside quarantined `-200` recorded by `R4`).

Instead of modifying `reconciliation.py` or changing any reconciliation business rules, I fixed this at the dashboard integration layer in `app.py` by calling the engine's existing `load_collections()` helper and mapping each `shipment_id` to its recorded collecting rider(s) via `build_collecting_riders_map()`. That kept the core reconciliation engine and all 11 unit tests unchanged while displaying accurate collecting riders in the dashboard.

# 6. What I would do with more time

- **Include collecting riders directly in `reconcile()` output:** Add an explicit `actual_collecting_riders` field to each shipment result in `reconciliation.py` so `app.py` does not need a second `load_collections()` lookup.
- **Stronger input validation:** Validate required CSV columns, timestamp formats (`YYYY-MM-DD HH:MM`), allowed payment modes (`CASH`/`UPI`), and non-numeric or decimal amounts with structured row-level error reporting instead of failing on the first `int()` conversion error.
- **Broader automated test coverage:** Add tests for malformed CSV headers, missing columns, decimal or empty amounts, multiple unexpected shipments, and Streamlit `AppTest` checks inside `tests/` (including missing-file error paths).
- **Dashboard usability for finance operations:** Add read-only CSV download buttons for the exception, suspense, and quarantine tables, plus optional rider/flag filters for larger daily datasets.
- **Production readiness:** Package the app with pinned dependency versions in `requirements.txt`, containerize it for deployment, and back it with persistent audit logging when moving beyond static CSV files.
