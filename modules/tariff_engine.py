from datetime import date, datetime
import math
from typing import Any, Dict, List, Optional


def select_tariff(tariffs: List[Dict[str, Any]], bill_date: Optional[str],
                  discom: Optional[str] = None, category: str = "Domestic") -> Optional[Dict[str, Any]]:
    if not bill_date:
        return None
    parsed_date = None
    for date_format in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            parsed_date = date.fromisoformat(bill_date) if date_format == "%Y-%m-%d" else datetime.strptime(bill_date, date_format).date()
            break
        except ValueError:
            pass
    if parsed_date is None:
        return None
    for tariff in tariffs:
        if not tariff.get("verified") or tariff.get("category", "Domestic") != category:
            continue
        if tariff.get("discom") and discom and tariff["discom"] != discom:
            continue
        start = date.fromisoformat(tariff["effective_from"]) if tariff.get("effective_from") else date.min
        end = date.fromisoformat(tariff["effective_to"]) if tariff.get("effective_to") else date.max
        if start <= parsed_date <= end:
            return tariff
    return None


def calculate_tariff(units: float, billing_days: int, sanctioned_load_kw: float,
                     tariff: Dict[str, Any]) -> Dict[str, Any]:
    """Calculate progressive energy charges only from an explicitly verified tariff config."""
    if units < 0 or billing_days <= 0 or sanctioned_load_kw < 0:
        raise ValueError("Units/load must be non-negative and billing days must be positive.")
    if not tariff.get("verified"):
        raise ValueError("No verified tariff rates are configured. Add rates from the applicable TGERC order.")
    slabs: List[Dict[str, Any]] = tariff.get("slabs", [])
    if not slabs:
        raise ValueError("The verified tariff configuration has no consumption slabs.")
    fixed_rate = float(tariff.get("fixed_charge_per_kw_month", 0))
    customer_month = float(tariff.get("customer_charge_per_month", 0))
    days_per_month = float(tariff.get("days_per_month", 30))
    if not all(math.isfinite(value) and value >= 0 for value in (fixed_rate, customer_month)):
        raise ValueError("Fixed and customer charges must be finite, non-negative amounts.")
    if not math.isfinite(days_per_month) or days_per_month <= 0:
        raise ValueError("Configured days per month must be greater than zero.")
    remaining = units
    lower = 0.0
    previous_upper = 0.0
    breakdown = []
    energy_charges = 0.0
    for slab in slabs:
        upper = slab.get("upto_units")
        rate = float(slab["rate_per_unit"])
        if not math.isfinite(rate) or rate < 0:
            raise ValueError("Tariff rates cannot be negative.")
        if upper is not None:
            upper = float(upper)
            if not math.isfinite(upper) or upper <= previous_upper:
                raise ValueError("Tariff slab thresholds must be finite and strictly increasing.")
        span = remaining if upper is None else max(0.0, min(remaining, float(upper) - lower))
        charge = span * rate
        if span:
            breakdown.append({"from_units": lower, "to_units": None if upper is None else min(float(upper), lower + span),
                              "units": span, "rate": rate, "charge": charge})
        energy_charges += charge
        remaining -= span
        if upper is None or remaining <= 0:
            break
        lower = float(upper)
        previous_upper = lower
    if remaining > 0:
        raise ValueError("Tariff slabs do not cover the entered consumption.")

    months = billing_days / days_per_month
    fixed_charge = fixed_rate * sanctioned_load_kw * months
    customer_charge = customer_month * months
    return {
        "tariff_name": tariff.get("name", "Configured tariff"),
        "effective_from": tariff.get("effective_from"),
        "effective_to": tariff.get("effective_to"),
        "energy_charges": energy_charges,
        "fixed_charges": fixed_charge,
        "customer_charges": customer_charge,
        "known_total": energy_charges + fixed_charge + customer_charge,
        "breakdown": breakdown,
        "notice": "This is a calculation from configured tariff components only. Duties, taxes, arrears, adjustments and other unknown charges are excluded.",
    }
