from typing import Dict, Optional


def verify_meter_readings(previous_reading: Optional[float], current_reading: Optional[float],
                          billed_units: Optional[float], multiplier: float = 1.0) -> Dict[str, Optional[float]]:
    if multiplier <= 0:
        raise ValueError("Meter multiplier must be greater than zero.")
    if previous_reading is None or current_reading is None or billed_units is None:
        return {"meter_units": None, "billed_units": billed_units, "difference": None}
    if min(previous_reading, current_reading, billed_units) < 0:
        raise ValueError("Meter readings and billed units cannot be negative.")
    if current_reading < previous_reading:
        raise ValueError("Current meter reading cannot be less than the previous reading.")
    meter_units = (current_reading - previous_reading) * multiplier
    return {"meter_units": meter_units, "billed_units": billed_units,
            "difference": billed_units - meter_units}
