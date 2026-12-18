import unittest
from io import BytesIO

from PIL import Image

from modules.appliance_estimator import estimate_appliances
from modules.bill_comparison import compare_bills
from modules.bill_parser import parse_bill
from modules.investigation_engine import evidence_completeness, investigate
from modules.meter_verification import verify_meter_readings
from modules.report_generator import report_pdf
from modules.tariff_engine import calculate_tariff, select_tariff


class CoreTests(unittest.TestCase):
    def test_comparison_division_by_zero(self):
        result = compare_bills(
            {"amount": 0, "units": 0, "days": 0},
            {"amount": 50, "units": 10, "days": 10},
        )
        self.assertIsNone(result["amount_change_pct"])
        self.assertIsNone(result["unit_change_pct"])
        self.assertEqual(result["current_daily_units"], 1)

    def test_meter_multiplier_and_difference(self):
        result = verify_meter_readings(5000, 5230, 300, 1)
        self.assertEqual(result["meter_units"], 230)
        self.assertEqual(result["difference"], 70)
        with self.assertRaises(ValueError):
            verify_meter_readings(9, 8, 1)

    def test_appliance_energy_formula(self):
        result = estimate_appliances([{"name": "Fan", "watts": 60, "quantity": 2,
                                       "hours_per_day": 5, "days": 30}])
        self.assertEqual(result[0]["units"], 18)
        self.assertEqual(result[0]["share_pct"], 100)

    def test_tariff_requires_verified_rates(self):
        with self.assertRaises(ValueError):
            calculate_tariff(100, 30, 2, {"verified": False})

    def test_progressive_tariff_breakdown(self):
        tariff = {
            "verified": True, "name": "Test tariff", "days_per_month": 30,
            "fixed_charge_per_kw_month": 10, "customer_charge_per_month": 3,
            "slabs": [{"upto_units": 50, "rate_per_unit": 1},
                      {"upto_units": None, "rate_per_unit": 2}],
        }
        result = calculate_tariff(100, 30, 2, tariff)
        self.assertEqual([row["units"] for row in result["breakdown"]], [50, 50])
        self.assertEqual(result["energy_charges"], 150)
        self.assertEqual(result["known_total"], 173)
        with self.assertRaises(ValueError):
            calculate_tariff(100, 30, 2, dict(tariff, fixed_charge_per_kw_month=-1))

    def test_select_tariff_by_effective_date(self):
        tariffs = [{"verified": True, "category": "Domestic", "discom": "TGSPDCL",
                    "effective_from": "2026-04-01", "effective_to": "2027-03-31"}]
        self.assertIsNotNone(select_tariff(tariffs, "2026-12-01", "TGSPDCL"))
        self.assertIsNone(select_tariff(tariffs, "2025-12-01", "TGSPDCL"))
        self.assertIsNone(select_tariff(tariffs, "2026-12-01", "TGNPDCL"))

    def test_investigation_and_completeness(self):
        previous = {"amount": 1200, "units": 200, "days": 30}
        current = {"amount": 2100, "units": 230, "days": 30,
                   "previous_reading": 5000, "current_reading": 5230}
        comparison = compare_bills(previous, current)
        meter = verify_meter_readings(5000, 5230, 230)
        findings = investigate(previous, current, comparison, meter)
        self.assertTrue(any("Amount rose faster" in item["title"] for item in findings))
        self.assertEqual(evidence_completeness(previous, current)["available"], 8)

    def test_pdf_download_is_readable_by_bill_parser(self):
        pdf = report_pdf("Total Bill Amount: Rs. 2100.00\nBilled Units: 230")
        extracted = parse_bill("bill.pdf", pdf)
        self.assertEqual(extracted["amount"], 2100)
        self.assertEqual(extracted["units"], 230)

    def test_parser_gracefully_handles_unreadable_uploads(self):
        self.assertFalse(parse_bill("broken.pdf", b"not a pdf")["text_available"])
        image_bytes = BytesIO()
        Image.new("RGB", (4, 4), "white").save(image_bytes, format="PNG")
        self.assertFalse(parse_bill("blank.png", image_bytes.getvalue())["text_available"])


if __name__ == "__main__":
    unittest.main()
