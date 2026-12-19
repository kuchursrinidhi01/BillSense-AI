import json
import os
import unittest
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image
import pytesseract

from modules.appliance_estimator import estimate_appliances
from modules.bill_comparison import compare_bills
from modules.bill_parser import parse_bill
from modules.investigation_store import (
    delete_all_investigations,
    get_investigation,
    list_investigations,
    save_investigation,
)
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

    def test_meter_verification_does_not_assume_unknown_factor(self):
        result = verify_meter_readings(5000, 5230, 230, None)
        self.assertIsNone(result["meter_units"])
        self.assertIsNone(result["difference"])
        self.assertIsNone(result["multiplier"])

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

    def test_investigation_flags_readings_without_a_known_meter_factor(self):
        previous = {"amount": 100, "units": 100, "days": 30}
        current = {
            "amount": 100, "units": 100, "days": 30,
            "previous_reading": 5000, "current_reading": 5100,
        }
        comparison = compare_bills(previous, current)
        meter = verify_meter_readings(5000, 5100, 100, None)

        findings = investigate(previous, current, comparison, meter)

        self.assertTrue(any(item["title"] == "Meter factor is unknown" for item in findings))

    def test_verified_tariff_energy_mismatch_is_reported(self):
        tariff = {
            "verified": True, "name": "Test tariff", "days_per_month": 30,
            "fixed_charge_per_kw_month": 0, "customer_charge_per_month": 0,
            "slabs": [{"upto_units": None, "rate_per_unit": 1}],
        }
        tariff_result = calculate_tariff(100, 30, 2, tariff)
        previous = {"amount": 100, "units": 100, "days": 30}
        current = {"amount": 200, "units": 100, "days": 30, "energy_charges": 150}
        comparison = compare_bills(previous, current)
        meter = verify_meter_readings(None, None, 100)

        findings = investigate(previous, current, comparison, meter, tariff_result)

        self.assertTrue(any(item["title"] == "Verified energy charge calculation mismatch"
                            for item in findings))

    def test_parser_extracts_meter_multiplier(self):
        pdf = report_pdf("Meter Factor: 2.5")
        self.assertEqual(parse_bill("bill.pdf", pdf)["meter_multiplier"], 2.5)

    def test_parser_extracts_month_and_period_as_text(self):
        pdf = report_pdf(
            "Billing Month: November 2026\nBilling Period: 01/11/2026 to 30/11/2026\nAdditional Charges: 25"
        )
        extracted = parse_bill("bill.pdf", pdf)
        self.assertEqual(extracted["billing_month"], "November 2026")
        self.assertEqual(extracted["period_start"], "01/11/2026")
        self.assertEqual(extracted["period_end"], "30/11/2026")
        self.assertEqual(extracted["other_charges"], 25)

    def test_parser_uses_gemini_for_structured_pdf_extraction_when_configured(self):
        bill_values = {
            "billing_month": "November 2026",
            "period_start": "01/11/2026",
            "period_end": "30/11/2026",
            "days": "30",
            "previous_reading": "5000",
            "current_reading": "5230",
            "meter_multiplier": "",
            "units": "230",
            "amount": "2,100.00",
            "energy_charges": "",
            "fixed_charges": "",
            "customer_charges": "",
            "duty": "",
            "other_charges": "",
            "arrears": "",
            "adjustments": "",
        }
        response = BytesIO(json.dumps({
            "interaction": {
                "status": "completed",
                "steps": [{
                    "type": "model_output",
                    "content": [{
                        "type": "text",
                        "text": json.dumps(bill_values),
                    }],
                }],
            },
        }).encode("utf-8"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch(
            "modules.bill_parser.urlopen", return_value=response
        ) as urlopen_mock:
            extracted = parse_bill("bill.pdf", b"pdf bytes")

        request = urlopen_mock.call_args.args[0]
        request_body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.headers["X-goog-api-key"], "test-key")
        self.assertEqual(request_body["model"], "gemini-helium")
        self.assertFalse(request_body["store"])
        self.assertEqual(request_body["input"][1]["type"], "document")
        self.assertEqual(request_body["input"][1]["mime_type"], "application/pdf")
        self.assertEqual(extracted["billing_month"], "November 2026")
        self.assertEqual(extracted["units"], 230)
        self.assertEqual(extracted["amount"], 2100)
        self.assertTrue(extracted["text_available"])
        self.assertIsNone(extracted["extraction_error"])

    def test_parser_uses_local_extraction_when_gemini_key_is_missing(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}), patch(
            "modules.bill_parser._extract_text",
            return_value=("Bill Amount: 25.00", None),
        ) as local_extract:
            extracted = parse_bill("bill.pdf", b"pdf bytes")

        local_extract.assert_called_once_with("bill.pdf", b"pdf bytes")
        self.assertEqual(extracted["amount"], 25)

    def test_parser_reports_gemini_api_errors_without_silent_local_fallback(self):
        error = HTTPError(
            "https://generativelanguage.googleapis.com", 429, "quota", {}, None)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch(
            "modules.bill_parser.urlopen", side_effect=error
        ), patch("modules.bill_parser._extract_text") as local_extract:
            extracted = parse_bill("bill.pdf", b"pdf bytes")

        self.assertIn("HTTP 429", extracted["extraction_error"])
        self.assertFalse(extracted["text_available"])
        local_extract.assert_not_called()

    def test_parser_describes_gemini_503_as_temporary(self):
        error = HTTPError(
            "https://generativelanguage.googleapis.com", 503, "unavailable", {}, None)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch(
            "modules.bill_parser.urlopen", side_effect=error
        ):
            extracted = parse_bill("bill.pdf", b"pdf bytes")

        self.assertIn("temporarily unavailable (HTTP 503)", extracted["extraction_error"])
        self.assertIn("retry extraction", extracted["extraction_error"])

    def test_parser_reports_invalid_gemini_structured_response(self):
        response = BytesIO(json.dumps({"output_text": "not json"}).encode("utf-8"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch(
            "modules.bill_parser.urlopen", return_value=response
        ), patch("modules.bill_parser._extract_text") as local_extract:
            extracted = parse_bill("bill.pdf", b"pdf bytes")

        self.assertIn("invalid structured bill details", extracted["extraction_error"])
        self.assertFalse(extracted["text_available"])
        local_extract.assert_not_called()

    def test_parser_handles_common_bill_abbreviations(self):
        pdf = report_pdf(
            "Bill Month: NOV-2026\nBilling Cycle: 1-Nov-2026 to 30-Nov-2026\n"
            "Prev. Rdg: 5000\nPresent Reading: 5230\nMF: 1.0\nUnits: 230\n"
            "Net Bill Amount: 2100\nEnergy Charges: 1100"
        )
        extracted = parse_bill("electricity-bill.pdf", pdf)
        self.assertEqual(extracted["billing_month"], "NOV-2026")
        self.assertEqual(extracted["previous_reading"], 5000)
        self.assertEqual(extracted["current_reading"], 5230)
        self.assertEqual(extracted["meter_multiplier"], 1.0)
        self.assertEqual(extracted["units"], 230)
        self.assertEqual(extracted["amount"], 2100)
        self.assertEqual(extracted["energy_charges"], 1100)

    def test_parser_handles_reading_rows_and_ocr_misspelling(self):
        pdf = report_pdf(
            "Present 02/12/26 01 13166\nPrevlous 04/11/26 01 13119\n"
            "UnIts: 47 Days: 28\nB1ll Amount 263.00\n"
            "Energy Charges 91.65\nFixed Charges 22.20\nCustomer Charges 70.00\n"
            "Electricity Duty 2.82\nSurcharge 25.00\nPP TRUEUP Charges 51.00\n"
            "FSA/FCA Charges 0.00\nInterest on ED 0.03\nLoss/Gain 0.30\n"
            "Arrears as on 30-11-26 0.00\nArrears after 01-12-26 8.00\n"
            "Adjustment 0.00"
        )

        extracted = parse_bill("current-bill.pdf", pdf)

        self.assertEqual(extracted["current_reading"], 13166)
        self.assertEqual(extracted["previous_reading"], 13119)
        self.assertEqual(extracted["period_start"], "04/11/26")
        self.assertEqual(extracted["period_end"], "02/12/26")
        self.assertEqual(extracted["days"], 28)
        self.assertEqual(extracted["units"], 47)
        self.assertEqual(extracted["amount"], 263)
        self.assertEqual(extracted["other_charges"], 76.33)
        self.assertEqual(extracted["arrears"], 8)

    def test_parser_handles_ocr_reading_rows_and_excludes_fy_units(self):
        image_bytes = BytesIO()
        Image.new("RGB", (4, 4), "white").save(image_bytes, format="PNG")
        ocr_text = (
            "Present 05/11/26 6! 4583\nFrevious 04/10/26 @4 4339\n"
            "Units: 244 Days: 32\nFY-2022-23 Units 177 @50\nBill Amount 1534.00"
        )
        with patch("pytesseract.image_to_string", return_value=ocr_text):
            extracted = parse_bill("bill.png", image_bytes.getvalue())

        self.assertEqual(extracted["period_start"], "04/10/26")
        self.assertEqual(extracted["period_end"], "05/11/26")
        self.assertEqual(extracted["previous_reading"], 4339)
        self.assertEqual(extracted["current_reading"], 4583)
        self.assertEqual(extracted["units"], 244)

    def test_parser_handles_ocr_misspelled_units_without_using_tariff_units(self):
        pdf = report_pdf(
            "Present 04/11/26 01 27008\nPrevlous 04/10/26 01 26636\n"
            "Unlts: 372 Days: 31\nFY-2022-23 Units 146 @30\nBill Amount 2699.00"
        )

        extracted = parse_bill("bill.pdf", pdf)

        self.assertEqual(extracted["previous_reading"], 26636)
        self.assertEqual(extracted["current_reading"], 27008)
        self.assertEqual(extracted["units"], 372)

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

    def test_parser_reports_missing_tesseract_for_image_ocr(self):
        image_bytes = BytesIO()
        Image.new("RGB", (4, 4), "white").save(image_bytes, format="PNG")
        with patch(
            "pytesseract.image_to_string",
            side_effect=pytesseract.pytesseract.TesseractNotFoundError(),
        ):
            extracted = parse_bill("bill.png", image_bytes.getvalue())

        self.assertIn("Tesseract OCR is not installed", extracted["extraction_error"])

    def test_investigations_persist_and_can_be_revisited(self):
        snapshot = {
            "consumer": {"discom": "TGSPDCL", "service_number": "DEMO"},
            "previous": {"amount": 1200, "units": 200},
            "current": {"amount": 2100, "units": 230},
            "status": "INSUFFICIENT EVIDENCE",
            "potential_discrepancy": False,
            "is_demo": True,
        }
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "nested" / "investigations.sqlite3"
            saved = save_investigation(snapshot, database_path)

            self.assertEqual(get_investigation(saved["id"], database_path)["snapshot"], snapshot)
            self.assertEqual(list_investigations(database_path)[0]["id"], saved["id"])
            delete_all_investigations(database_path)
            self.assertEqual(list_investigations(database_path), [])


if __name__ == "__main__":
    unittest.main()
