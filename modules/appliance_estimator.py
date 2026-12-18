from typing import Any, Dict, Iterable, List


def estimate_appliances(appliances: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    results = []
    for item in appliances:
        name = str(item.get("name", "")).strip() or "Appliance"
        watts = float(item.get("watts", 0))
        quantity = float(item.get("quantity", 0))
        hours = float(item.get("hours_per_day", 0))
        days = float(item.get("days", 0))
        if min(watts, quantity, hours, days) < 0:
            raise ValueError("Appliance values cannot be negative.")
        results.append({"name": name, "watts": watts, "quantity": quantity,
                        "hours_per_day": hours, "days": days,
                        "units": watts * quantity * hours * days / 1000.0})
    total = sum(row["units"] for row in results)
    for row in results:
        row["share_pct"] = row["units"] / total * 100 if total else 0
    return results
