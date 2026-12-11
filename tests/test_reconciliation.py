from pathlib import Path
import tempfile
import unittest

from reconciliation import parse_amount, reconcile


class ReconciliationTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = reconcile()
        cls.by_shipment = {item["shipment_id"]: item for item in cls.report["shipments"]}
        cls.riders = cls.report["rider_summary"]

    def test_parse_amount_normalizes_commas(self):
        self.assertEqual(parse_amount('"1,250"'.strip('"')), (1250, True))
        self.assertEqual(parse_amount("1,250"), (1250, True))
        self.assertEqual(parse_amount("2100"), (2100, False))
        self.assertEqual(parse_amount("-200"), (-200, False))

    def test_sf3005_exact_duplicate_counted_once(self):
        item = self.by_shipment["SF3005"]
        self.assertEqual(item["expected_amount"], 2100)
        self.assertEqual(item["matched_collected_amount"], 2100)
        self.assertEqual(item["difference"], 0)
        self.assertIn("EXACT_DUPLICATE", item["flags"])

        dups = [d for d in self.report["duplicate_records"] if d["shipment_id"] == "SF3005"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["amount"], 2100)
        self.assertEqual(self.riders["R1"]["duplicate_excluded_amount"], 2100)

    def test_sf3009_multiple_collections_later_in_suspense(self):
        item = self.by_shipment["SF3009"]
        self.assertEqual(item["expected_amount"], 299)
        self.assertEqual(item["matched_collected_amount"], 299)
        self.assertEqual(item["difference"], 0)
        self.assertIn("MULTIPLE_COLLECTIONS", item["flags"])

        suspense = [s for s in self.report["suspense_records"] if s["shipment_id"] == "SF3009"]
        self.assertEqual(len(suspense), 1)
        self.assertEqual(suspense[0]["collected_at"], "2026-12-05 19:00")
        self.assertEqual(suspense[0]["amount"], 299)

    def test_sf3007_negative_quarantined_and_valid_kept(self):
        item = self.by_shipment["SF3007"]
        self.assertEqual(item["expected_rider"], "R3")
        self.assertEqual(item["expected_amount"], 799)
        self.assertEqual(item["matched_collected_amount"], 799)
        self.assertEqual(item["difference"], 0)
        self.assertIn("NEGATIVE_AMOUNT", item["flags"])
        self.assertIn("RIDER_MISMATCH", item["flags"])

        quarantined = [
            q for q in self.report["quarantined_records"] if q["shipment_id"] == "SF3007"
        ]
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(quarantined[0]["rider_id"], "R4")
        self.assertEqual(quarantined[0]["amount"], -200)
        self.assertEqual(self.riders["R4"]["quarantined_amount"], -200)

    def test_sf3022_rider_mismatch_amount_mismatch_and_format_normalized(self):
        item = self.by_shipment["SF3022"]
        self.assertEqual(item["expected_rider"], "R3")
        self.assertEqual(item["expected_amount"], 299)
        self.assertEqual(item["matched_collected_amount"], 0)
        self.assertEqual(item["difference"], 299)
        self.assertIn("RIDER_MISMATCH", item["flags"])
        self.assertIn("AMOUNT_MISMATCH", item["flags"])
        self.assertIn("FORMAT_NORMALIZED", item["flags"])

    def test_sf3023_and_sf3024_missing_collections(self):
        for shipment_id, rider_id in [("SF3023", "R4"), ("SF3024", "R5")]:
            item = self.by_shipment[shipment_id]
            self.assertEqual(item["expected_rider"], rider_id)
            self.assertEqual(item["expected_amount"], 299)
            self.assertEqual(item["matched_collected_amount"], 0)
            self.assertEqual(item["difference"], 299)
            self.assertEqual(item["status"], "MISSING_COLLECTION")
            self.assertIn("MISSING_COLLECTION", item["flags"])

    def test_sf3100_zero_cod_settled_not_missing(self):
        item = self.by_shipment["SF3100"]
        self.assertEqual(item["expected_rider"], "R2")
        self.assertEqual(item["expected_amount"], 0)
        self.assertEqual(item["matched_collected_amount"], 0)
        self.assertEqual(item["difference"], 0)
        self.assertEqual(item["status"], "ZERO_COD")
        self.assertIn("ZERO_COD", item["flags"])
        self.assertNotIn("MISSING_COLLECTION", item["flags"])

    def test_sf3999_unexpected_shipment_in_r3_suspense(self):
        item = self.by_shipment["SF3999"]
        self.assertIsNone(item["expected_rider"])
        self.assertEqual(item["expected_amount"], 0)
        self.assertEqual(item["matched_collected_amount"], 0)
        self.assertEqual(item["status"], "UNEXPECTED_SHIPMENT")
        self.assertIn("UNEXPECTED_SHIPMENT", item["flags"])

        suspense = [s for s in self.report["suspense_records"] if s["shipment_id"] == "SF3999"]
        self.assertEqual(len(suspense), 1)
        self.assertEqual(suspense[0]["rider_id"], "R3")
        self.assertEqual(suspense[0]["amount"], 650)

    def test_sf3003_short_collection(self):
        item = self.by_shipment["SF3003"]
        self.assertEqual(item["expected_rider"], "R4")
        self.assertEqual(item["expected_amount"], 499)
        self.assertEqual(item["matched_collected_amount"], 399)
        self.assertEqual(item["difference"], 100)
        self.assertEqual(item["status"], "SHORT_COLLECTION")
        self.assertIn("SHORT_COLLECTION", item["flags"])

    def test_rider_totals_and_suspense_quarantine_isolation(self):
        # Expected - Collected = Difference for every rider
        for rider in self.riders.values():
            self.assertEqual(
                rider["expected_amount"] - rider["collected_amount"],
                rider["difference"],
            )

        # R1 includes SF3022 (1250) attributed to R1, excludes SF3005 duplicate (2100)
        self.assertEqual(self.riders["R1"]["expected_amount"], 7199)
        self.assertEqual(self.riders["R1"]["collected_amount"], 8449)
        self.assertEqual(self.riders["R1"]["difference"], -1250)
        self.assertEqual(self.riders["R1"]["suspense_amount"], 0)

        # R2 settles SF3100 zero-COD cleanly
        self.assertEqual(self.riders["R2"]["expected_amount"], 5447)
        self.assertEqual(self.riders["R2"]["collected_amount"], 5447)
        self.assertEqual(self.riders["R2"]["difference"], 0)

        # R3 excludes SF3999 (650 suspense) and keeps SF3022 (299) uncollected
        self.assertEqual(self.riders["R3"]["expected_amount"], 2695)
        self.assertEqual(self.riders["R3"]["collected_amount"], 2396)
        self.assertEqual(self.riders["R3"]["difference"], 299)
        self.assertEqual(self.riders["R3"]["suspense_amount"], 650)

        # R4 excludes quarantined -200, keeps SF3003 (-100) and SF3023 (-299) shortfalls
        self.assertEqual(self.riders["R4"]["expected_amount"], 2646)
        self.assertEqual(self.riders["R4"]["collected_amount"], 2247)
        self.assertEqual(self.riders["R4"]["difference"], 399)
        self.assertEqual(self.riders["R4"]["quarantined_amount"], -200)

        # R5 keeps SF3009 (19:00) in suspense so SF3024 (-299) shortfall stays visible
        self.assertEqual(self.riders["R5"]["expected_amount"], 4296)
        self.assertEqual(self.riders["R5"]["collected_amount"], 3997)
        self.assertEqual(self.riders["R5"]["difference"], 299)
        self.assertEqual(self.riders["R5"]["suspense_amount"], 299)

    def test_synthetic_csv_suspense_and_quarantine_do_not_inflate_matched_totals(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            exp_path = tmp / "expected.csv"
            col_path = tmp / "collections.csv"

            exp_path.write_text(
                "shipment_id,rider_id,expected_amount\n"
                "S1,R1,500\n"
                "S2,R1,300\n",
                encoding="utf-8",
            )
            col_path.write_text(
                "rider_id,shipment_id,amount,mode,collected_at\n"
                "R1,S1,500,CASH,2026-12-05 10:00\n"
                "R1,S1,500,CASH,2026-12-05 15:00\n"
                "R1,S99,400,UPI,2026-12-05 16:00\n"
                "R1,S2,-100,CASH,2026-12-05 17:00\n",
                encoding="utf-8",
            )

            res = reconcile(exp_path, col_path)
            r1 = res["rider_summary"]["R1"]
            self.assertEqual(r1["expected_amount"], 800)
            self.assertEqual(r1["collected_amount"], 500)
            self.assertEqual(r1["difference"], 300)
            self.assertEqual(r1["suspense_amount"], 900)
            self.assertEqual(r1["quarantined_amount"], -100)


if __name__ == "__main__":
    unittest.main()
