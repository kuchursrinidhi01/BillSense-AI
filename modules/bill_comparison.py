from typing import Any, Dict, Optional


def _number(value: Any, label: str, allow_none: bool = True) -> Optional[float]:
    if value is None or value == "":
        if allow_none:
            return None
        raise ValueError("{} is required.".format(label))
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError("{} must be a number.".format(label))
    if result < 0:
        raise ValueError("{} cannot be negative.".format(label))
    return result


def compare_bills(previous: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """Compare two consumer-entered bill records without treating an increase as an error."""
    prev_amount = _number(previous.get("amount"), "Previous amount")
    curr_amount = _number(current.get("amount"), "Current amount")
    prev_units = _number(previous.get("units"), "Previous units")
    curr_units = _number(current.get("units"), "Current units")
    prev_days = _number(previous.get("days"), "Previous billing days")
    curr_days = _number(current.get("days"), "Current billing days")
    prev_reading = _number(previous.get("previous_reading"), "Previous meter reading")
    curr_reading = _number(current.get("current_reading"), "Current meter reading")

    amount_difference = curr_amount - prev_amount if curr_amount is not None and prev_amount is not None else None
    unit_difference = curr_units - prev_units if curr_units is not None and prev_units is not None else None
    amount_change_pct = (
        (amount_difference / prev_amount) * 100
        if amount_difference is not None and prev_amount not in (None, 0)
        else None
    )
    unit_change_pct = (
        (unit_difference / prev_units) * 100
        if unit_difference is not None and prev_units not in (None, 0)
        else None
    )
    meter_units = None
    if prev_reading is not None and curr_reading is not None:
        if curr_reading < prev_reading:
            raise ValueError("Current meter reading cannot be less than the previous reading.")
        meter_units = curr_reading - prev_reading
    return {
        "amount_difference": amount_difference,
        "unit_difference": unit_difference,
        "amount_change_pct": amount_change_pct,
        "unit_change_pct": unit_change_pct,
        "previous_daily_units": prev_units / prev_days if prev_units is not None and prev_days not in (None, 0) else None,
        "current_daily_units": curr_units / curr_days if curr_units is not None and curr_days not in (None, 0) else None,
        "previous_cost_per_unit": prev_amount / prev_units if prev_amount is not None and prev_units not in (None, 0) else None,
        "current_cost_per_unit": curr_amount / curr_units if curr_amount is not None and curr_units not in (None, 0) else None,
        "meter_derived_units": meter_units,
    }
