from io import BytesIO
from typing import Any, Dict, List, Optional


def build_report(consumer: Dict[str, Any], previous: Dict[str, Any], current: Dict[str, Any],
                comparison: Dict[str, Any], meter: Dict[str, Any], findings: List[Dict[str, Any]],
                completeness: Dict[str, Any], tariff_result: Optional[Dict[str, Any]] = None,
                appliances: Optional[List[Dict[str, Any]]] = None) -> str:
    lines = [
        "BILLSENSE AI - BILL INVESTIGATION REPORT",
        "Prepared from user-provided information; not an official DISCOM assessment.",
        "",
        "CONSUMER / DISCOM",
        "State: Telangana",
        "DISCOM: {}".format(consumer.get("discom") or "Not supplied"),
        "Consumer category: {}".format(consumer.get("category") or "Domestic"),
        "USC/service number: {}".format(consumer.get("service_number") or "Not supplied"),
        "Sanctioned load (kW): {}".format(consumer.get("sanctioned_load") if consumer.get("sanctioned_load") is not None else "Not supplied"),
        "Gruha Jyothi eligibility: {}".format(consumer.get("gruha_jyothi") or "Unknown"),
        "",
        "BILL COMPARISON",
        "Previous billing month: {}".format(previous.get("billing_month") or "Not supplied"),
        "Current billing month: {}".format(current.get("billing_month") or "Not supplied"),
        "Previous bill: ₹{}; {} units; {} days".format(previous.get("amount", "—"), previous.get("units", "—"), previous.get("days", "—")),
        "Current bill: ₹{}; {} units; {} days".format(current.get("amount", "—"), current.get("units", "—"), current.get("days", "—")),
        "Previous billing period: {} to {}".format(previous.get("period_start") or "Not supplied", previous.get("period_end") or "Not supplied"),
        "Current billing period: {} to {}".format(current.get("period_start") or "Not supplied", current.get("period_end") or "Not supplied"),
        "Current bill date: {}".format(current.get("bill_date") or "Not supplied"),
    ]
    for label, key in (("Amount difference", "amount_difference"), ("Consumption difference", "unit_difference"),
                       ("Amount change (%)", "amount_change_pct"), ("Consumption change (%)", "unit_change_pct"),
                       ("Previous daily units", "previous_daily_units"), ("Current daily units", "current_daily_units"),
                       ("Previous average cost per unit", "previous_cost_per_unit"), ("Current average cost per unit", "current_cost_per_unit")):
        value = comparison.get(key)
        lines.append("{}: {}".format(label, "Not calculable" if value is None else "{:.2f}".format(value)))
    lines += ["", "METER CHECK",
              "Current bill readings: {} to {}".format(current.get("previous_reading", "Not supplied"), current.get("current_reading", "Not supplied")),
              "Meter factor: {}".format("Not supplied" if meter.get("multiplier") is None else meter["multiplier"]),
              "Meter-derived units: {}".format("Not available" if meter.get("meter_units") is None else "{:.2f}".format(meter["meter_units"])),
              "Billed minus meter-derived units: {}".format("Not available" if meter.get("difference") is None else "{:.2f}".format(meter["difference"]))]
    charge_lines = [("Energy charges", "energy_charges"), ("Fixed charges", "fixed_charges"),
                    ("Customer charges", "customer_charges"), ("Electricity duty / taxes", "duty"),
                    ("Arrears", "arrears"), ("Adjustments", "adjustments"), ("Other charges", "other_charges")]
    known_charges = [(label, current.get(key)) for label, key in charge_lines if current.get(key) not in (None, "")]
    if known_charges:
        lines += ["", "CURRENT BILL CHARGES ENTERED"]
        lines.extend("{}: ₹{}".format(label, value) for label, value in known_charges)
    if tariff_result:
        lines += ["", "CONFIGURED TARIFF COMPONENTS (NOT AN OFFICIAL BILL)",
                  "Energy charges: ₹{:.2f}".format(tariff_result["energy_charges"]),
                  "Fixed charges: ₹{:.2f}".format(tariff_result["fixed_charges"]),
                  "Customer charges: ₹{:.2f}".format(tariff_result["customer_charges"]),
                  "Known configured total: ₹{:.2f}".format(tariff_result["known_total"]),
                  tariff_result["notice"]]
    if appliances:
        lines += ["", "APPLIANCE ESTIMATES (ILLUSTRATIVE)"]
        lines.extend("{}: {:.2f} units".format(item["name"], item["units"]) for item in appliances)
        lines.append("Total estimated appliance use: {:.2f} units".format(sum(item["units"] for item in appliances)))
    lines += ["", "INVESTIGATION FINDINGS"]
    for index, finding in enumerate(findings, 1):
        lines += ["{}. [{}] {}".format(index, finding["category"], finding["title"]),
                  finding["explanation"], "Evidence: " + "; ".join(finding["evidence"]),
                  "Missing: " + "; ".join(finding["missing_information"]),
                  "Next step: " + finding["next_action"], ""]
    lines += ["EVIDENCE COMPLETENESS",
              "{} of {} relevant fields available ({}%). This measures information availability, not the likelihood of an incorrect bill.".format(
                  completeness["available"], completeness["total"], completeness["percentage"]),
              "Missing: " + (", ".join(completeness["missing_items"]) or "None of the tracked fields."),
              "",
              "CONCLUSION",
              "This review identifies questions and comparisons based only on the information supplied. It does not determine that the bill is incorrect. Verify relevant readings, periods and charge lines with the DISCOM.",
              "",
              "COMPLAINT DRAFT",
              "To: The Customer Service Officer, {}".format(consumer.get("discom") or "concerned Telangana DISCOM"),
              "Subject: Request for explanation and verification of electricity bill",
              "",
              "Dear Sir/Madam,",
              "I request a review of my electricity bill for the service number {}.".format(consumer.get("service_number") or "[service number]"),
              "The current bill records {} units and an amount of ₹{}. The previous bill records {} units and an amount of ₹{}.".format(
                  current.get("units", "[units]"), current.get("amount", "[amount]"),
                  previous.get("units", "[units]"), previous.get("amount", "[amount]")),
              "I would appreciate clarification on the following observations:",
              *["- {}: {}".format(finding["title"], finding["explanation"])
                for finding in findings if finding["category"] in ("A", "B", "C")],
              "Please clarify the relevant meter readings, billing period and itemized charges, and explain any difference identified in the attached evidence. I am not asserting an error without verification.",
              "",
              "I can provide copies of the bills and meter photographs upon request.",
              "Sincerely,",
              "[Consumer name and contact details]",
              "",
              "Draft only. BillSense AI does not submit complaints to any authority."]
    return "\n".join(lines)


def report_pdf(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.units import mm
    from xml.sax.saxutils import escape
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm)
    styles = getSampleStyleSheet()
    story = []
    for line in text.splitlines():
        pdf_line = line.replace("₹", "INR ").replace("—", "-").replace("–", "-").replace("·", "-")
        pdf_line = pdf_line.encode("latin-1", "replace").decode("latin-1")
        story.append(Paragraph(escape(pdf_line) if pdf_line else "&nbsp;", styles["BodyText"]))
        story.append(Spacer(1, 3))
    document.build(story)
    return buffer.getvalue()
