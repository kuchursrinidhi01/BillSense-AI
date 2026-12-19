from typing import Any, Dict, List, Optional


def investigate(previous: Dict[str, Any], current: Dict[str, Any], comparison: Dict[str, Any],
                meter: Dict[str, Any], tariff_result: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []

    def add(category: str, title: str, explanation: str, evidence: List[str],
            missing: List[str], action: str) -> None:
        findings.append({"category": category, "title": title, "explanation": explanation,
                         "evidence": evidence, "missing_information": missing, "next_action": action})

    prev_units, units = previous.get("units"), current.get("units")
    if prev_units is not None and units is not None:
        if prev_units > 0 and units > prev_units * 1.2:
            add("A", "Consumption rose by more than 20%", "BillSense AI uses a 20% screening threshold to surface a change for review; it is not a tariff rule or evidence of an error. The change may reflect usage, period length or a reading change.",
                ["Previous: {} units; current: {} units.".format(prev_units, units)],
                ["Daily readings, occupancy and appliance changes."],
                "Compare daily consumption and check for recent changes in household use.")
        elif units < prev_units:
            add("B", "Consumption decreased", "The current bill reports fewer units than the previous bill. This is not itself an error, but readings and period dates can help explain it.",
                ["Previous: {} units; current: {} units.".format(prev_units, units)],
                ["Actual meter readings and billing-period dates."],
                "Check both meter readings and confirm the billing periods.")
    amount_change = comparison.get("amount_change_pct")
    unit_change = comparison.get("unit_change_pct")
    if amount_change is not None and unit_change is not None and amount_change > unit_change:
        add("A", "Amount rose faster than units", "The bill amount increased more than consumption. Tariff slabs, fixed charges, arrears or adjustments could contribute; the available inputs do not identify which one applied.",
            ["Amount change: {:.1f}%; unit change: {:.1f}%.".format(amount_change, unit_change)],
            ["Itemized current and previous charges; applicable verified tariff."],
            "Compare itemized charge lines and ask the DISCOM to explain any new or changed charge.")

    prev_days, days = previous.get("days"), current.get("days")
    if prev_days is not None and days is not None and prev_days != days:
        add("A", "Billing periods differ", "The bills cover different numbers of days, so total units and amounts are not directly like-for-like.",
            ["Previous period: {} days; current period: {} days.".format(prev_days, days)],
            ["Exact start and end dates for both bills."],
            "Compare daily consumption and confirm the bill period dates.")
    difference = meter.get("difference")
    if difference is not None and abs(difference) > 1e-9:
        add("B", "Meter units differ from billed units", "The reading-derived units differ from the billed units. This requires verification, not a conclusion that the bill is wrong.",
            ["Reading-derived units: {:.2f}; billed units: {:.2f}; billed minus derived: {:.2f}.".format(
                meter["meter_units"], meter["billed_units"], difference)],
            ["Meter multiplier, reading type, adjustments and exact reading dates."],
            "Check the meter multiplier and whether readings were actual or estimated; request a reading/adjustment explanation if still unexplained.")
    elif (current.get("previous_reading") is not None
          and current.get("current_reading") is not None
          and meter.get("multiplier") is None):
        add("D", "Meter factor is unknown",
            "Both meter readings are available, but a meter factor was not supplied, so reading-derived units were not calculated.",
            ["Previous reading: {}; current reading: {}.".format(
                current["previous_reading"], current["current_reading"])],
            ["Meter factor shown on the bill or meter documentation."],
            "Check the bill for its meter factor before comparing reading-derived units with billed units.")

    extra = []
    for key, label in (("arrears", "arrears"), ("adjustments", "adjustments"),
                       ("other_charges", "other charges"), ("duty", "duty/taxes"),
                       ("fixed_charges", "fixed charges"), ("customer_charges", "customer charges")):
        value = current.get(key)
        if value not in (None, 0, 0.0, ""):
            extra.append("{}: {}".format(label, value))
    if extra:
        add("A", "Additional bill components entered", "These amounts can affect the total independently of current-period energy use.",
            extra, ["Previous-period itemized charges and supporting adjustment details."],
            "Request a line-item explanation for any unfamiliar charge or adjustment.")

    if tariff_result is None:
        add("D", "Tariff calculation unavailable", "No verified tariff configuration was used, so an official-rate comparison cannot be made.",
            ["Tariff rates were not available as verified inputs."],
            ["Applicable TGERC tariff order, category, effective date and billing-period details."],
            "Check the applicable TGERC order or contact the DISCOM; do not treat an illustrative estimate as an official bill.")
    elif tariff_result:
        actual_energy = current.get("energy_charges")
        if actual_energy is not None:
            energy_difference = actual_energy - tariff_result["energy_charges"]
            if abs(energy_difference) > 0.01:
                add("C", "Verified energy charge calculation mismatch",
                    "The entered energy charge differs from the calculation using the selected verified tariff configuration. Confirm the bill's tariff group, meter values and charge-line definitions before requesting correction.",
                    ["Entered energy charge: ₹{:.2f}; configured calculation: ₹{:.2f}; entered minus calculated: ₹{:.2f}.".format(
                        actual_energy, tariff_result["energy_charges"], energy_difference)],
                    ["Confirm that the bill's energy-charge line excludes other components and that the selected tariff applies."],
                    "Ask the DISCOM to explain the energy-charge difference with the applicable tariff order and bill calculation.")
        add("C", "Configured tariff calculation available", "A tariff component estimate was calculated from the configured rates. It excludes any charges not included in that configuration.",
            ["Configured components total: ₹{:.2f}.".format(tariff_result["known_total"])],
            ["Actual bill itemization and excluded duties, taxes, arrears or adjustments."],
            "Compare the component breakdown with the bill and verify the tariff order and effective date.")

    required = [
        (previous, "amount"), (previous, "units"), (previous, "days"),
        (current, "amount"), (current, "units"), (current, "days"),
        (current, "previous_reading"), (current, "current_reading"),
    ]
    missing = [field for record, field in required if record.get(field) in (None, "")]
    if missing:
        add("D", "Bill details are incomplete",
            "Some core comparison details were not supplied, so conclusions are limited.",
            ["Missing fields: {}.".format(", ".join(missing))],
            ["Complete the missing bill amounts, units, days and/or readings."],
            "Use the printed bills and meter display to fill the missing details before relying on this comparison.")

    if not findings:
        add("D", "Insufficient evidence", "The entered details do not indicate a specific issue, and limited bill data cannot establish whether a bill is correct.",
            ["No material difference was identified from the fields provided."],
            ["Complete itemized bills, bill dates and actual meter readings."],
            "Keep both bills and meter photos, then review again if you notice a mismatch.")
    return findings


def evidence_completeness(previous: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    required = [
        ("previous amount", previous.get("amount")),
        ("current amount", current.get("amount")),
        ("previous units", previous.get("units")),
        ("current units", current.get("units")),
        ("previous billing days", previous.get("days")),
        ("current billing days", current.get("days")),
        ("previous meter reading", current.get("previous_reading")),
        ("current meter reading", current.get("current_reading")),
        ("bill dates", current.get("bill_date")),
        ("itemized charges", current.get("energy_charges")),
    ]
    available = [label for label, value in required if value not in (None, "")]
    missing = [label for label, value in required if value in (None, "")]
    return {"available": len(available), "total": len(required),
            "percentage": round(len(available) / len(required) * 100),
            "available_items": available, "missing_items": missing}
