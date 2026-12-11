from collections import defaultdict
import csv
import streamlit as st

from reconciliation import (
    DEFAULT_COLLECTIONS_PATH,
    DEFAULT_EXPECTED_PATH,
    load_collections,
    reconcile,
)


def format_inr(amount):
    """Format an integer amount in Indian Rupee notation."""
    sign = "-" if amount < 0 else ""
    digits = str(abs(int(amount)))
    if len(digits) <= 3:
        return f"{sign}₹{digits}"
    last_three = digits[-3:]
    rest = digits[:-3]
    groups = []
    while rest:
        groups.append(rest[-2:])
        rest = rest[:-2]
    formatted = ",".join(reversed(groups)) + "," + last_three
    return f"{sign}₹{formatted}"


def build_collecting_riders_map(collections):
    """Map each shipment_id to its recorded collecting rider(s) from the CSV."""
    riders_by_shipment = defaultdict(list)
    for row in collections:
        if row["rider_id"] not in riders_by_shipment[row["shipment_id"]]:
            riders_by_shipment[row["shipment_id"]].append(row["rider_id"])
    return {sid: ", ".join(riders) for sid, riders in riders_by_shipment.items()}


def load_dashboard_data():
    """Run reconciliation and load collecting rider lookup with friendly error handling."""
    if not DEFAULT_EXPECTED_PATH.exists():
        raise FileNotFoundError(f"Missing expected COD file: {DEFAULT_EXPECTED_PATH}")
    if not DEFAULT_COLLECTIONS_PATH.exists():
        raise FileNotFoundError(f"Missing collections file: {DEFAULT_COLLECTIONS_PATH}")

    report = reconcile()
    collecting_riders = build_collecting_riders_map(load_collections())
    return report, collecting_riders


def main():
    st.set_page_config(page_title="Shadowfax Rider COD Reconciliation", layout="wide")
    st.title("Shadowfax Rider COD Reconciliation")

    try:
        report, collecting_riders = load_dashboard_data()
    except FileNotFoundError as exc:
        st.error(f"Required data file not found: {exc}")
        st.stop()
    except (KeyError, ValueError, csv.Error) as exc:
        st.error(f"Invalid CSV data encountered while reconciling: {exc}")
        st.stop()
    except OSError as exc:
        st.error(f"Unable to read CSV data: {exc}")
        st.stop()

    rider_summary = report["rider_summary"]
    exceptions = report["exceptions"]

    total_expected = sum(row["expected_amount"] for row in rider_summary.values())
    total_collected = sum(row["collected_amount"] for row in rider_summary.values())
    total_difference = sum(row["difference"] for row in rider_summary.values())

    st.subheader("Overall Summary")
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Total Expected COD", format_inr(total_expected))
    col2.metric("Total Accepted Collected", format_inr(total_collected))
    col3.metric("Total Difference", format_inr(total_difference))
    col4.metric("Number of Riders", len(rider_summary))
    col5.metric("Shipment Exceptions", len(exceptions))

    st.subheader("Rider-Wise Reconciliation")
    rider_rows = [
        {
            "Rider ID": row["rider_id"],
            "Expected Amount": format_inr(row["expected_amount"]),
            "Collected Amount": format_inr(row["collected_amount"]),
            "Difference": format_inr(row["difference"]),
            "Suspense Amount": format_inr(row["suspense_amount"]),
            "Quarantined Amount": format_inr(row["quarantined_amount"]),
        }
        for row in rider_summary.values()
    ]
    st.dataframe(rider_rows, hide_index=True, width="stretch")

    st.subheader("Shipment-Wise Exceptions")
    exception_rows = [
        {
            "Shipment ID": item["shipment_id"],
            "Status": item["status"],
            "Expected Rider": item["expected_rider"] or "-",
            "Expected Amount": format_inr(item["expected_amount"]),
            "Actual Collecting Rider": collecting_riders.get(item["shipment_id"], "-"),
            "Matched Collected Amount": format_inr(item["matched_collected_amount"]),
            "Difference": format_inr(item["difference"]),
            "Exception Flags": ", ".join(item["flags"]),
            "Reason": "; ".join(item["notes"]),
        }
        for item in exceptions
    ]
    st.dataframe(exception_rows, hide_index=True, width="stretch")

    st.subheader("Suspense Records")
    suspense_rows = [
        {
            "Shipment ID": row["shipment_id"],
            "Rider ID": row["rider_id"],
            "Amount": format_inr(row["amount"]),
            "Mode": row["mode"],
            "Collected At": row["collected_at"],
            "Reason": row["reason"],
        }
        for row in report["suspense_records"]
    ]
    if suspense_rows:
        st.dataframe(suspense_rows, hide_index=True, width="stretch")
    else:
        st.info("No suspense records.")

    st.subheader("Quarantined Records")
    quarantined_rows = [
        {
            "Shipment ID": row["shipment_id"],
            "Rider ID": row["rider_id"],
            "Amount": format_inr(row["amount"]),
            "Mode": row["mode"],
            "Collected At": row["collected_at"],
            "Reason": ", ".join(row["flags"]),
        }
        for row in report["quarantined_records"]
    ]
    if quarantined_rows:
        st.dataframe(quarantined_rows, hide_index=True, width="stretch")
    else:
        st.info("No quarantined records.")

    st.subheader("Duplicate Collections Excluded")
    duplicate_rows = [
        {
            "Shipment ID": row["shipment_id"],
            "Rider ID": row["rider_id"],
            "Amount": format_inr(row["amount"]),
            "Mode": row["mode"],
            "Collected At": row["collected_at"],
            "Reason": ", ".join(row["flags"]),
        }
        for row in report["duplicate_records"]
    ]
    if duplicate_rows:
        st.dataframe(duplicate_rows, hide_index=True, width="stretch")
    else:
        st.info("No duplicate collection records.")


if __name__ == "__main__":
    main()
