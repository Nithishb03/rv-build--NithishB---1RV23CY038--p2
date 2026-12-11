from collections import defaultdict
import csv
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_EXPECTED_PATH = PROJECT_DIR / "data" / "p2_expected_cod.csv"
DEFAULT_COLLECTIONS_PATH = PROJECT_DIR / "data" / "p2_collections.csv"


def parse_amount(raw_value):
    """Parse an amount string to int and report whether commas were stripped."""
    text = str(raw_value).strip()
    normalized = "," in text
    cleaned = text.replace(",", "")
    return int(cleaned), normalized


def load_expected_cod(path=DEFAULT_EXPECTED_PATH):
    """Load expected COD rows keyed by shipment_id."""
    expected = {}
    with open(path, mode="r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            shipment_id = row["shipment_id"].strip()
            amount, _ = parse_amount(row["expected_amount"])
            expected[shipment_id] = {
                "shipment_id": shipment_id,
                "rider_id": row["rider_id"].strip(),
                "expected_amount": amount,
            }
    return expected


def load_collections(path=DEFAULT_COLLECTIONS_PATH):
    """Load collection rows with parsed amounts and format-normalization flags."""
    records = []
    with open(path, mode="r", newline="", encoding="utf-8") as handle:
        for row_num, row in enumerate(csv.DictReader(handle), start=2):
            amount, was_normalized = parse_amount(row["amount"])
            records.append(
                {
                    "row_num": row_num,
                    "rider_id": row["rider_id"].strip(),
                    "shipment_id": row["shipment_id"].strip(),
                    "raw_amount": row["amount"].strip(),
                    "amount": amount,
                    "format_normalized": was_normalized,
                    "mode": row["mode"].strip(),
                    "collected_at": row["collected_at"].strip(),
                }
            )
    return records


def _classify_collections(collections, expected_by_shipment):
    """Separate quarantined negatives and exact duplicates from valid entries."""
    seen_keys = set()
    valid_by_shipment = defaultdict(list)
    quarantined = []
    duplicates = []

    for rec in collections:
        shipment_id = rec["shipment_id"]
        expected = expected_by_shipment.get(shipment_id)

        if rec["amount"] < 0:
            flags = ["NEGATIVE_AMOUNT"]
            if expected and rec["rider_id"] != expected["rider_id"]:
                flags.append("RIDER_MISMATCH")
            quarantined.append({**rec, "flags": flags})
            continue

        # Exact duplicates share all five business fields regardless of CSV line.
        dedup_key = (
            rec["rider_id"],
            shipment_id,
            rec["amount"],
            rec["mode"],
            rec["collected_at"],
        )
        if dedup_key in seen_keys:
            duplicates.append({**rec, "flags": ["EXACT_DUPLICATE"]})
            continue

        seen_keys.add(dedup_key)
        valid_by_shipment[shipment_id].append(rec)

    return valid_by_shipment, quarantined, duplicates


def _reconcile_shipment(shipment_id, expected, valid_rows, quarantined_rows, duplicate_rows):
    """Reconcile one shipment and return its status, credits, suspense, and flags."""
    flags = []
    notes = []
    rider_credits = []
    suspense_entries = []

    for row in valid_rows:
        if row["format_normalized"]:
            flags.append("FORMAT_NORMALIZED")
            notes.append(f"Normalized amount '{row['raw_amount']}' to {row['amount']}")

    for row in duplicate_rows:
        flags.extend(row["flags"])
        notes.append(
            f"Duplicate collection ignored for {row['rider_id']} ({row['amount']} at {row['collected_at']})"
        )

    for row in quarantined_rows:
        flags.extend(row["flags"])
        notes.append(
            f"Quarantined negative entry from {row['rider_id']} ({row['amount']} at {row['collected_at']})"
        )

    if expected is None:
        for row in valid_rows:
            flags.append("UNEXPECTED_SHIPMENT")
            suspense_entries.append({**row, "reason": "UNEXPECTED_SHIPMENT"})
            notes.append(
                f"Unexpected shipment collected by {row['rider_id']} ({row['amount']}) placed in suspense"
            )
        return (
            {
                "shipment_id": shipment_id,
                "expected_rider": None,
                "expected_amount": 0,
                "matched_collected_amount": 0,
                "difference": 0,
                "status": "UNEXPECTED_SHIPMENT",
                "flags": _unique_ordered(flags),
                "notes": notes,
            },
            rider_credits,
            suspense_entries,
        )

    expected_rider = expected["rider_id"]
    expected_amount = expected["expected_amount"]

    same_rider_rows = sorted(
        [r for r in valid_rows if r["rider_id"] == expected_rider],
        key=lambda r: (r["collected_at"], r["row_num"]),
    )
    other_rider_rows = sorted(
        [r for r in valid_rows if r["rider_id"] != expected_rider],
        key=lambda r: (r["collected_at"], r["row_num"]),
    )

    matched_amount_for_expected_rider = 0

    if same_rider_rows:
        primary = same_rider_rows[0]
        matched_amount_for_expected_rider = primary["amount"]
        rider_credits.append(primary)

        for extra in same_rider_rows[1:]:
            flags.append("MULTIPLE_COLLECTIONS")
            suspense_entries.append({**extra, "reason": "MULTIPLE_COLLECTIONS"})
            notes.append(
                f"Later collection ({extra['amount']} at {extra['collected_at']}) placed in suspense"
            )

    # Collections recorded by another rider are attributed to that rider per Rule 4,
    # never silently transferred to the expected rider.
    for row in other_rider_rows:
        flags.append("RIDER_MISMATCH")
        rider_credits.append(row)
        if row["amount"] != expected_amount:
            flags.append("AMOUNT_MISMATCH")
        notes.append(
            f"Expected {expected_rider} ({expected_amount}), recorded by {row['rider_id']} ({row['amount']})"
        )

    if not same_rider_rows and not other_rider_rows:
        if expected_amount == 0:
            flags.append("ZERO_COD")
            status = "ZERO_COD"
            notes.append("Zero expected COD with no collection treated as settled")
        else:
            flags.append("MISSING_COLLECTION")
            status = "MISSING_COLLECTION"
            notes.append(f"No collection found; shortfall of {expected_amount} for {expected_rider}")
    elif same_rider_rows and matched_amount_for_expected_rider < expected_amount:
        flags.append("SHORT_COLLECTION")
        status = "SHORT_COLLECTION"
        notes.append(
            f"Collected {matched_amount_for_expected_rider} vs expected {expected_amount} for {expected_rider}"
        )
    elif same_rider_rows and matched_amount_for_expected_rider > expected_amount:
        flags.append("AMOUNT_MISMATCH")
        status = "AMOUNT_MISMATCH"
    elif other_rider_rows and not same_rider_rows:
        status = "RIDER_MISMATCH"
    elif flags:
        status = "MATCHED_WITH_EXCEPTIONS"
    else:
        status = "MATCHED"

    difference = expected_amount - matched_amount_for_expected_rider
    return (
        {
            "shipment_id": shipment_id,
            "expected_rider": expected_rider,
            "expected_amount": expected_amount,
            "matched_collected_amount": matched_amount_for_expected_rider,
            "difference": difference,
            "status": status,
            "flags": _unique_ordered(flags),
            "notes": notes,
        },
        rider_credits,
        suspense_entries,
    )


def _unique_ordered(items):
    """Preserve order while deduplicating flag strings."""
    return list(dict.fromkeys(items))


def _build_rider_summary(
    expected_by_shipment,
    rider_credits,
    suspense_entries,
    quarantined_entries,
    duplicate_entries,
):
    """Aggregate expected, collected, difference, suspense, and quarantined totals per rider."""
    riders = sorted(
        {rec["rider_id"] for rec in expected_by_shipment.values()}
        | {rec["rider_id"] for rec in rider_credits}
        | {rec["rider_id"] for rec in suspense_entries}
        | {rec["rider_id"] for rec in quarantined_entries}
    )

    summary = {}
    for rider_id in riders:
        expected_total = sum(
            rec["expected_amount"]
            for rec in expected_by_shipment.values()
            if rec["rider_id"] == rider_id
        )
        rider_rows = [rec for rec in rider_credits if rec["rider_id"] == rider_id]
        collected_total = sum(rec["amount"] for rec in rider_rows)
        cash_total = sum(rec["amount"] for rec in rider_rows if rec["mode"] == "CASH")
        upi_total = sum(rec["amount"] for rec in rider_rows if rec["mode"] == "UPI")
        suspense_total = sum(
            rec["amount"] for rec in suspense_entries if rec["rider_id"] == rider_id
        )
        quarantined_total = sum(
            rec["amount"] for rec in quarantined_entries if rec["rider_id"] == rider_id
        )
        duplicate_excluded = sum(
            rec["amount"] for rec in duplicate_entries if rec["rider_id"] == rider_id
        )

        summary[rider_id] = {
            "rider_id": rider_id,
            "expected_amount": expected_total,
            "collected_amount": collected_total,
            "difference": expected_total - collected_total,
            "cash_collected": cash_total,
            "upi_collected": upi_total,
            "suspense_amount": suspense_total,
            "quarantined_amount": quarantined_total,
            "duplicate_excluded_amount": duplicate_excluded,
        }
    return summary


def reconcile(expected_path=DEFAULT_EXPECTED_PATH, collections_path=DEFAULT_COLLECTIONS_PATH):
    """Run full COD reconciliation and return rider summaries, shipments, and exceptions."""
    expected_by_shipment = load_expected_cod(expected_path)
    collections = load_collections(collections_path)

    valid_by_shipment, quarantined, duplicates = _classify_collections(
        collections, expected_by_shipment
    )

    quarantined_by_shipment = defaultdict(list)
    for row in quarantined:
        quarantined_by_shipment[row["shipment_id"]].append(row)

    duplicates_by_shipment = defaultdict(list)
    for row in duplicates:
        duplicates_by_shipment[row["shipment_id"]].append(row)

    all_shipments = sorted(
        set(expected_by_shipment)
        | set(valid_by_shipment)
        | set(quarantined_by_shipment)
        | set(duplicates_by_shipment)
    )

    shipments = []
    exceptions = []
    all_credits = []
    all_suspense = []

    for shipment_id in all_shipments:
        result, credits, suspense = _reconcile_shipment(
            shipment_id,
            expected_by_shipment.get(shipment_id),
            valid_by_shipment.get(shipment_id, []),
            quarantined_by_shipment.get(shipment_id, []),
            duplicates_by_shipment.get(shipment_id, []),
        )
        shipments.append(result)
        all_credits.extend(credits)
        all_suspense.extend(suspense)
        if result["flags"]:
            exceptions.append(result)

    rider_summary = _build_rider_summary(
        expected_by_shipment,
        all_credits,
        all_suspense,
        quarantined,
        duplicates,
    )

    return {
        "rider_summary": rider_summary,
        "shipments": shipments,
        "exceptions": exceptions,
        "suspense_records": all_suspense,
        "quarantined_records": quarantined,
        "duplicate_records": duplicates,
    }


if __name__ == "__main__":
    report = reconcile()
    print("=== Rider-Wise Summary ===")
    for rider_id, row in report["rider_summary"].items():
        print(
            f"{rider_id}: expected={row['expected_amount']}, "
            f"collected={row['collected_amount']}, "
            f"difference={row['difference']}, "
            f"suspense={row['suspense_amount']}, "
            f"quarantined={row['quarantined_amount']}"
        )
    print("\n=== Shipment Exceptions ===")
    for item in report["exceptions"]:
        print(
            f"{item['shipment_id']}: status={item['status']}, "
            f"expected_rider={item['expected_rider']}, "
            f"expected={item['expected_amount']}, "
            f"matched_collected={item['matched_collected_amount']}, "
            f"diff={item['difference']}, flags={item['flags']}"
        )
