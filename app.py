import hashlib
import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd
import plotly.express as px
import streamlit as st
from PIL import Image, UnidentifiedImageError

from modules.appliance_estimator import estimate_appliances
from modules.bill_comparison import compare_bills
from modules.bill_parser import parse_bill
from modules.investigation_engine import evidence_completeness, investigate
from modules.investigation_store import (
    DATABASE_PATH,
    delete_all_investigations,
    get_investigation,
    list_investigations,
    save_investigation,
)
from modules.meter_verification import verify_meter_readings
from modules.report_generator import build_report, report_pdf
from modules.tariff_engine import calculate_tariff, select_tariff


st.set_page_config(page_title="BillSense AI", page_icon="⚡", layout="wide")

NAVY = "#102A43"
GREEN = "#21A179"

st.markdown(
    """
    <style>
    :root { --navy: #102A43; --green: #269B77; --canvas: #F4F7F8; }
    .stApp { background: #F4F7F8; color: #102A43;
        font-family: Inter, Manrope, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    [data-testid="stSidebar"] { background: #102A43; border-right: 1px solid #23435c; }
    [data-testid="stSidebar"] * { color: #f7faf9 !important; }
    [data-testid="stSidebar"] .stButton > button[kind="secondary"] {
        background: #17364e !important; border: 1px solid #31536a !important;
        color: #f7faf9 !important;
    }
    [data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {
        background: #1c3d56 !important; border-color: #50758e !important;
    }
    [data-testid="stSidebar"] .stButton > button[kind="primary"] {
        background: #269B77 !important; border: 1px solid #269B77 !important;
        color: #ffffff !important; box-shadow: inset 3px 0 #b8f0d7 !important;
    }
    [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
        background: #218868 !important; border-color: #218868 !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label { padding: .38rem .48rem; border-radius: 8px; }
    [data-testid="stSidebar"] [role="radiogroup"] label:hover { background: #1c3d56; }
    h1, h2, h3 { color: #102A43; letter-spacing: -.025em; }
    .hero { padding: 1.8rem 2rem; border-radius: 20px; color: white;
        background: linear-gradient(115deg, #102A43 5%, #176B58 100%); margin-bottom: 1.3rem;
        box-shadow: 0 12px 30px rgba(16, 42, 67, .12); }
    .hero h1 { margin: 0 0 .35rem 0; color: white; font-size: 2rem; }
    .hero p { margin: 0; opacity: .92; font-size: 1.03rem; }
    .hero-tag { display: inline-block; font-size: .73rem; letter-spacing: .08em; text-transform: uppercase;
        color: #c9f3df; margin-bottom: .65rem; }
    .note { border-left: 4px solid #269B77; padding: .85rem 1rem; background: #e9f5f0;
        border-radius: 7px; margin: .6rem 0 1rem 0; }
    .page-intro { color: #52677b; margin-top: -.5rem; margin-bottom: 1.2rem; }
    .section-label { color: #269B77; font-size: .72rem; text-transform: uppercase;
        letter-spacing: .1em; font-weight: 700; }
    .report-card { background: #fff; border: 1px solid #e3eaee; border-radius: 15px;
        padding: 1rem 1.1rem; margin: .45rem 0; box-shadow: 0 4px 14px rgba(16,42,67,.04); }
    .report-card h4 { margin: 0 0 .35rem; color: #102A43; }
    .finding-amber { border-left: 5px solid #F2B84B; }
    .finding-red { border-left: 5px solid #C2413B; }
    .finding-green { border-left: 5px solid #269B77; }
    .muted { color: #60758a; font-size: .9rem; }
    div[data-testid="stMetric"] { background: white; border: 1px solid #e1e9ed;
        padding: 1rem; border-radius: 14px; box-shadow: 0 4px 14px rgba(16,42,67,.035);
        transition: transform .18s ease, box-shadow .18s ease; }
    div[data-testid="stMetric"]:hover { transform: translateY(-2px); box-shadow: 0 8px 18px rgba(16,42,67,.08); }
    [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] *,
    div[data-testid="stMetricValue"], div[data-testid="stMetricValue"] * {
        color: #102A43 !important;
    }
    [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {
        color: #60758a !important; opacity: 1 !important;
    }
    div[data-testid="stMetricDelta"] { color: #60758a !important; }
    div[data-testid="stAlert"] { background: #fff; border: 1px solid #e0e8ec; }
    div[data-testid="stAlert"] p, div[data-testid="stAlert"] [data-testid="stMarkdownContainer"] {
        color: #435a6e !important;
    }
    [data-testid="stSidebar"] input[type="radio"] { accent-color: #269B77; }
    .stButton > button[kind="primary"] { background: #269B77; border-color: #269B77; }
    .stButton > button { border-radius: 9px; transition: transform .15s ease, box-shadow .15s ease; }
    .stButton > button:hover { transform: translateY(-1px); box-shadow: 0 5px 12px rgba(16,42,67,.12); }
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after { transition-duration: .01ms !important; scroll-behavior: auto !important; }
    }
    @media (max-width: 760px) {
        .hero { padding: 1.2rem; }
        .hero h1 { font-size: 1.6rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

TARIFF_PATH = Path(__file__).parent / "data" / "tariff_config.json"
try:
    TARIFF_CONFIG = json.loads(TARIFF_PATH.read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError) as error:
    st.error("Could not load tariff configuration: {}".format(error))
    TARIFF_CONFIG = {"verified": False, "tariffs": []}


def init_state() -> None:
    defaults = {
        "page": "Home Dashboard",
        "investigations": list_investigations(),
        "previous": {"amount": None, "units": None, "days": None, "previous_reading": None,
                     "current_reading": None, "energy_charges": None, "fixed_charges": None,
                     "customer_charges": None, "duty": None, "arrears": None, "adjustments": None,
                     "other_charges": None, "billing_month": None, "period_start": None,
                     "period_end": None},
        "current": {"amount": None, "units": None, "days": None, "previous_reading": None,
                    "current_reading": None, "energy_charges": None, "fixed_charges": None,
                    "customer_charges": None, "duty": None, "arrears": None, "adjustments": None,
                    "other_charges": None, "bill_date": None, "billing_month": None,
                    "period_start": None, "period_end": None},
        "consumer": {"discom": "TGSPDCL", "category": "Domestic", "service_number": "",
                     "sanctioned_load": None, "gruha_jyothi": "Unknown"},
        "meter_multiplier": None,
        "appliances": [
            {"name": "Ceiling fan", "watts": 60, "quantity": 2, "hours_per_day": 8, "days": 30},
            {"name": "LED lights", "watts": 9, "quantity": 5, "hours_per_day": 5, "days": 30},
            {"name": "Refrigerator", "watts": 150, "quantity": 1, "hours_per_day": 10, "days": 30},
        ],
        "history": [],
        "analyzed": False,
        "is_demo": False,
        "entry_method": "Manual Entry",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if st.session_state.investigations and not st.session_state.analyzed:
        latest = st.session_state.investigations[0]
        snapshot = latest["snapshot"]
        st.session_state.previous = snapshot["previous"]
        st.session_state.current = snapshot["current"]
        st.session_state.consumer = snapshot["consumer"]
        st.session_state.meter_multiplier = snapshot["meter_multiplier"]
        st.session_state.is_demo = snapshot.get("is_demo", False)
        st.session_state.appliances = snapshot.get("appliances", st.session_state.appliances)
        st.session_state.appliance_estimates = snapshot.get("appliance_estimates", [])
        st.session_state.analyzed = True
        st.session_state.selected_report_id = latest["id"]
        st.session_state.report_selector = latest["id"]


def sync_demo_form_defaults() -> None:
    previous = st.session_state.previous
    current = st.session_state.current
    for bill_kind, record in (("previous", previous), ("current", current)):
        for field in (
            "billing_month", "period_start", "period_end", "days", "previous_reading",
            "current_reading", "units", "amount", "energy_charges", "fixed_charges",
            "customer_charges", "duty", "other_charges", "arrears", "adjustments",
        ):
            st.session_state["manual_{}_{}".format(bill_kind, field)] = record.get(field)


def load_demo() -> None:
    st.session_state.previous = {
        "amount": 1200.0, "units": 200.0, "days": 30.0, "previous_reading": 4800.0,
        "current_reading": 5000.0, "energy_charges": 900.0, "fixed_charges": 100.0,
        "customer_charges": 20.0, "duty": 50.0, "arrears": 0.0, "adjustments": 0.0,
        "other_charges": 130.0, "billing_month": "2026-10",
        "period_start": "2026-10-01", "period_end": "2026-10-30",
    }
    st.session_state.current = {
        "amount": 2100.0, "units": 230.0, "days": 30.0, "previous_reading": 5000.0,
        "current_reading": 5230.0, "energy_charges": 1100.0, "fixed_charges": 100.0,
        "customer_charges": 20.0, "duty": 65.0, "arrears": 400.0, "adjustments": 200.0,
        "other_charges": 215.0, "bill_date": "2026-12-01",
        "billing_month": "2026-11", "period_start": "2026-11-01", "period_end": "2026-11-30",
    }
    st.session_state.consumer = {
        "discom": "TGSPDCL", "category": "Domestic", "service_number": "DEMO-TS-001234",
        "sanctioned_load": 3.0, "gruha_jyothi": "Unknown",
    }
    st.session_state.meter_multiplier = 1.0
    st.session_state.analyzed = True
    st.session_state.is_demo = True
    st.session_state.entry_method = "DEMO DATA"
    st.session_state.appliances = [
        {"name": "Ceiling fan", "watts": 60, "quantity": 2, "hours_per_day": 8, "days": 30},
        {"name": "LED lights", "watts": 9, "quantity": 5, "hours_per_day": 5, "days": 30},
        {"name": "Refrigerator", "watts": 150, "quantity": 1, "hours_per_day": 10, "days": 30},
    ]
    st.session_state.appliance_estimates = estimate_appliances(st.session_state.appliances)
    st.session_state.pop("tariff_comparison", None)
    st.session_state.pop("tariff_comparison_context", None)
    sync_demo_form_defaults()
    record_investigation()


def record_investigation() -> None:
    comparison, meter, tariff_result, findings, completeness = calculation_bundle()
    has_discrepancy = any(item["title"] == "Meter units differ from billed units" for item in findings)
    energy_difference = None
    actual_energy = st.session_state.current.get("energy_charges")
    if tariff_result and actual_energy is not None:
        energy_difference = actual_energy - tariff_result["energy_charges"]
    if energy_difference is not None and abs(energy_difference) > 0.01:
        status = "CALCULATION MISMATCH"
    elif has_discrepancy or any(item["category"] in ("A", "B") for item in findings):
        status = "NEEDS INVESTIGATION"
    elif completeness["percentage"] < 100 or tariff_result is None:
        status = "INSUFFICIENT EVIDENCE"
    else:
        status = "VERIFIED"
    snapshot = {
        "consumer": dict(st.session_state.consumer),
        "previous": dict(st.session_state.previous),
        "current": dict(st.session_state.current),
        "meter_multiplier": st.session_state.meter_multiplier,
        "is_demo": st.session_state.is_demo,
        "entry_method": st.session_state.entry_method,
        "status": status,
        "potential_discrepancy": has_discrepancy,
        "comparison": comparison,
        "meter": meter,
        "tariff_result": tariff_result,
        "findings": findings,
        "completeness": completeness,
        "appliance_estimates": st.session_state.get("appliance_estimates", []),
        "appliances": st.session_state.appliances,
        "evidence": {
            "previous_bill": st.session_state.entry_method == "Photo / OCR Extraction",
            "current_bill": st.session_state.entry_method == "Photo / OCR Extraction",
            "meter_photo": False,
            "previous_reading_evidence": False,
            "additional_document": False,
            "historical_bills": bool(st.session_state.history),
        },
    }
    record = save_investigation(snapshot)
    st.session_state.investigations.insert(0, record)
    st.session_state.selected_report_id = record["id"]
    st.session_state.report_selector = record["id"]


def navigate_to(page_name: str) -> None:
    st.session_state.page = page_name


def add_appliance() -> None:
    st.session_state.appliances.append(
        {"name": "New appliance", "watts": 0, "quantity": 1, "hours_per_day": 0, "days": 30})


def remove_appliance() -> None:
    if st.session_state.appliances:
        st.session_state.appliances.pop()


def page_header(title: str, subtitle: str, eyebrow: str = "BILLSENSE AI") -> None:
    st.markdown(
        '<div class="hero"><span class="hero-tag">{}</span><h1>{}</h1><p>{}</p></div>'.format(
            eyebrow, title, subtitle),
        unsafe_allow_html=True,
    )


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ValueError("Enter a valid number or leave the field blank.")
    if result < 0:
        raise ValueError("Values cannot be negative.")
    return result


def parse_bill_date(value: str, label: str):
    if not value:
        return None
    for date_format in (
        "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y",
        "%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y",
        "%d-%b-%y", "%d-%B-%y", "%d %b %y", "%d %B %y",
    ):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    raise ValueError("{} must use YYYY-MM-DD or DD/MM/YYYY format.".format(label))


def parse_billing_month(value: str, period_end: Optional[str], label: str) -> str:
    if value.strip():
        for date_format in (
            "%Y-%m", "%Y/%m", "%b %Y", "%B %Y", "%b-%Y", "%B-%Y",
            "%m/%Y", "%m-%Y",
        ):
            try:
                return datetime.strptime(value.strip(), date_format).strftime("%Y-%m")
            except ValueError:
                continue
        raise ValueError("{} must use YYYY-MM, MMM YYYY or Month YYYY format.".format(label))
    if period_end:
        parsed_end = parse_bill_date(period_end, "{} billing period end".format(label))
        return parsed_end.strftime("%Y-%m")
    raise ValueError("{} is required.".format(label))


def render_bill_fields(bill_kind: str, initial: Dict[str, Any], prefix: str,
                       include_meter_factor: bool = False) -> Dict[str, Any]:
    st.subheader("{} Bill Details".format(bill_kind.title()))
    result: Dict[str, Any] = {}
    result["billing_month"] = st.text_input(
        "Billing Month",
        value=initial.get("billing_month") or "",
        key="{}_{}_billing_month".format(prefix, bill_kind),
        placeholder="YYYY-MM or November 2026",
    )
    period_start, period_end, period_days = st.columns(3)
    result["period_start"] = period_start.text_input(
        "Billing Period — start",
        value=initial.get("period_start") or "",
        key="{}_{}_period_start".format(prefix, bill_kind),
        placeholder="YYYY-MM-DD",
    )
    result["period_end"] = period_end.text_input(
        "Billing Period — end",
        value=initial.get("period_end") or "",
        key="{}_{}_period_end".format(prefix, bill_kind),
        placeholder="YYYY-MM-DD",
    )
    result["days"] = period_days.number_input(
        "Billing Period — days (if dates unavailable)",
        min_value=1.0,
        value=initial.get("days"),
        step=1.0,
        key="{}_{}_days".format(prefix, bill_kind),
    )
    if include_meter_factor:
        result["meter_multiplier"] = st.number_input(
            "Meter Factor (if shown on bill)",
            min_value=0.0,
            value=initial.get("meter_multiplier"),
            step=0.1,
            key="{}_{}_meter_multiplier".format(prefix, bill_kind),
        )
    field_specs = (
        ("Previous Meter Reading", "previous_reading"),
        ("Current Meter Reading", "current_reading"),
        ("Units Consumed", "units"),
        ("Total Bill Amount (₹)", "amount"),
        ("Energy Charges (₹)", "energy_charges"),
        ("Fixed Charges (₹)", "fixed_charges"),
        ("Customer Charges (₹)", "customer_charges"),
        ("Electricity Duty (₹)", "duty"),
        ("Additional Charges (₹)", "other_charges"),
        ("Arrears (₹)", "arrears"),
        ("Adjustments (₹)", "adjustments"),
    )
    for offset in range(0, len(field_specs), 3):
        columns = st.columns(3)
        for column, (label, field) in zip(columns, field_specs[offset:offset + 3]):
            result[field] = column.number_input(
                label,
                min_value=0.0,
                value=initial.get(field),
                step=1.0,
                key="{}_{}_{}".format(prefix, bill_kind, field),
            )
    return result


def validate_bill_entry(entry: Dict[str, Any], label: str) -> Dict[str, Any]:
    normalized = dict(entry)
    start = parse_bill_date(str(entry.get("period_start") or "").strip(),
                            "{} billing period start".format(label))
    end = parse_bill_date(str(entry.get("period_end") or "").strip(),
                          "{} billing period end".format(label))
    supplied_days = safe_float(entry.get("days"))
    if (start is None) != (end is None) and supplied_days is None:
        raise ValueError("{} billing period must include both dates or use the day-count field.".format(label))
    if start is not None and end is not None and end < start:
        raise ValueError("{} billing period end cannot be earlier than its start.".format(label))
    month = parse_billing_month(
        str(entry.get("billing_month") or ""),
        end.isoformat() if end is not None else None,
        label,
    )
    for field, name in (("amount", "total bill amount"), ("units", "units consumed")):
        value = safe_float(entry.get(field))
        if value is None:
            raise ValueError("{} {} is required.".format(label, name))
        normalized[field] = value
    for field in (
        "previous_reading", "current_reading", "energy_charges", "fixed_charges",
        "customer_charges", "duty", "other_charges", "arrears", "adjustments",
    ):
        normalized[field] = safe_float(entry.get(field))
    if (normalized["previous_reading"] is not None
            and normalized["current_reading"] is not None
            and normalized["current_reading"] < normalized["previous_reading"]):
        raise ValueError("{} current meter reading cannot be less than the previous reading.".format(label))
    if supplied_days is not None and supplied_days.is_integer():
        normalized["days"] = int(supplied_days)
    elif start is not None and end is not None:
        normalized["days"] = (end - start).days + 1
    else:
        raise ValueError("{} billing period needs two dates or a whole-number day count.".format(label))
    normalized["billing_month"] = month
    normalized["period_start"] = start.isoformat() if start else None
    normalized["period_end"] = end.isoformat() if end else None
    return normalized


def confirm_bill_entries(previous_entry: Dict[str, Any], current_entry: Dict[str, Any],
                         entry_method: str, meter_factor: Optional[float] = None) -> bool:
    try:
        previous_record = validate_bill_entry(previous_entry, "Previous bill")
        current_record = validate_bill_entry(current_entry, "Current bill")
        factor = safe_float(meter_factor)
        if factor == 0:
            raise ValueError("Meter factor must be greater than zero.")
    except ValueError as error:
        st.error(str(error))
        return False

    current_record["bill_date"] = current_record["period_end"]
    st.session_state.previous = previous_record
    st.session_state.current = current_record
    st.session_state.meter_multiplier = factor
    st.session_state.entry_method = entry_method
    st.session_state.is_demo = False
    try:
        calculation_bundle()
        st.session_state.analyzed = True
        record_investigation()
    except ValueError as error:
        st.session_state.analyzed = False
        st.error(str(error))
        return False
    st.success("Bill details confirmed and saved to the shared investigation.")
    return True


def calculation_bundle():
    comparison = compare_bills(st.session_state.previous, st.session_state.current)
    meter = verify_meter_readings(
        st.session_state.current.get("previous_reading"),
        st.session_state.current.get("current_reading"),
        st.session_state.current.get("units"),
        st.session_state.meter_multiplier,
    )
    tariff_result = None
    tariff = select_tariff(
        TARIFF_CONFIG.get("tariffs", []),
        st.session_state.current.get("bill_date"),
        st.session_state.consumer.get("discom"),
        st.session_state.consumer.get("category", "Domestic"),
    )
    if tariff and st.session_state.current.get("units") is not None:
        tariff_result = calculate_tariff(
            st.session_state.current["units"],
            int(st.session_state.current.get("days") or 30),
            float(st.session_state.consumer.get("sanctioned_load") or 0),
            tariff,
        )
    findings = investigate(st.session_state.previous, st.session_state.current, comparison, meter, tariff_result)
    completeness = evidence_completeness(st.session_state.previous, st.session_state.current)
    return comparison, meter, tariff_result, findings, completeness


def extract_uploaded_bill(uploaded, bill_kind: str) -> Optional[Dict[str, Any]]:
    if uploaded is None:
        return None
    extracted = parse_bill(uploaded.name, uploaded.getvalue())
    useful_fields = {
        key: value for key, value in extracted.items()
        if key not in ("text_available", "text_preview", "extraction_error") and value is not None
    }
    billing_month_derived = (
        not useful_fields.get("billing_month") and useful_fields.get("period_end")
    )
    if billing_month_derived:
        useful_fields["billing_month"] = parse_billing_month(
            "", str(useful_fields["period_end"]), "Billing Month")
    st.session_state["billing_month_derived_{}".format(bill_kind)] = bool(
        billing_month_derived)
    recognized_values = {
        "previous_reading", "current_reading", "units", "amount", "energy_charges",
        "fixed_charges", "customer_charges", "duty", "other_charges", "arrears",
        "adjustments",
    }
    status = "completed" if (
        extracted.get("text_available")
        and recognized_values.intersection(useful_fields)
    ) else "failed"
    st.session_state["extracted_{}".format(bill_kind)] = useful_fields
    st.session_state["extraction_status_{}".format(bill_kind)] = status
    st.session_state["extraction_preview_{}".format(bill_kind)] = extracted.get("text_preview", "")
    st.session_state["extraction_error_{}".format(bill_kind)] = extracted.get("extraction_error")
    return extracted


def render_results():
    try:
        comparison, meter, tariff_result, findings, completeness = calculation_bundle()
    except ValueError as error:
        st.error(str(error))
        return
    current = st.session_state.current
    previous = st.session_state.previous
    cols = st.columns(4)
    metrics = [
        ("Bill amount change", comparison["amount_difference"], "₹"),
        ("Unit change", comparison["unit_difference"], ""),
        ("Amount change", comparison["amount_change_pct"], "%"),
        ("Unit change", comparison["unit_change_pct"], "%"),
    ]
    for col, (label, value, suffix) in zip(cols, metrics):
        text = "—" if value is None else "{:.1f}{}".format(value, suffix)
        col.metric(label, text)
    detail_cols = st.columns(4)
    detail_metrics = [
        ("Current daily use", comparison["current_daily_units"], " units/day"),
        ("Current average cost", comparison["current_cost_per_unit"], " ₹/unit"),
        ("Meter-derived units", meter["meter_units"], " units"),
        ("Evidence available", completeness["percentage"], "%"),
    ]
    for col, (label, value, suffix) in zip(detail_cols, detail_metrics):
        text = "—" if value is None else "{:.1f}{}".format(value, suffix)
        col.metric(label, text)

    chart_data = pd.DataFrame([
        {"Bill": "Previous", "Units": previous.get("units") or 0, "Amount (₹)": previous.get("amount") or 0},
        {"Bill": "Current", "Units": current.get("units") or 0, "Amount (₹)": current.get("amount") or 0},
    ])
    left, right = st.columns(2)
    left.plotly_chart(px.bar(chart_data, x="Bill", y="Units", color="Bill",
                             color_discrete_sequence=[GREEN, NAVY], title="Consumption comparison"),
                      width="stretch")
    right.plotly_chart(px.bar(chart_data, x="Bill", y="Amount (₹)", color="Bill",
                              color_discrete_sequence=[GREEN, NAVY], title="Bill amount comparison"),
                       width="stretch")
    if meter["difference"] is not None:
        st.info("Meter cross-check: {:.2f} reading-derived units vs {:.2f} billed units; difference {:.2f} units. This needs verification and is not, by itself, proof of a billing error.".format(
            meter["meter_units"], meter["billed_units"], meter["difference"]))
    st.subheader("Investigation findings")
    for finding in findings:
        prefix = {"A": "Potential explanation", "B": "Verify this", "C": "Calculation", "D": "Information needed"}.get(finding["category"], "")
        with st.expander("{} · {}".format(prefix, finding["title"]), expanded=True):
            st.write(finding["explanation"])
            st.markdown("**Evidence:** " + "; ".join(finding["evidence"]))
            st.markdown("**Missing:** " + "; ".join(finding["missing_information"]))
            st.markdown("**Suggested next step:** " + finding["next_action"])
    report = build_report(st.session_state.consumer, previous, current, comparison, meter,
                          findings, completeness, tariff_result,
                          st.session_state.get("appliance_estimates"))
    st.session_state.report_text = report
    st.subheader("Investigation report & complaint draft")
    st.caption("Completeness tracks the availability of relevant information, not the likelihood that a bill is incorrect.")
    st.progress(completeness["percentage"] / 100, text="Evidence completeness: {}%".format(completeness["percentage"]))
    with st.expander("Preview report and complaint letter"):
        st.text(report)
    d1, d2 = st.columns(2)
    d1.download_button("Download report (.txt)", report, file_name="billsense_investigation.txt",
                       mime="text/plain", width="stretch")
    try:
        pdf = report_pdf(report)
        d2.download_button("Download report (.pdf)", pdf, file_name="billsense_investigation.pdf",
                           mime="application/pdf", width="stretch")
    except ImportError:
        d2.warning("PDF export requires reportlab. The text report is available.")


def render_ocr_upload(bill_kind: str) -> bool:
    title = "Previous Bill" if bill_kind == "previous" else "Current Bill"
    upload_key = "{}_bill_upload".format(bill_kind)
    uploaded = st.file_uploader(
        "Upload {}".format(title),
        type=["pdf", "jpg", "jpeg", "png"],
        key=upload_key,
    )
    signature_key = "ocr_signature_{}".format(bill_kind)
    if uploaded is None:
        st.info("Awaiting Bill Upload")
        for key in (signature_key, "extracted_{}".format(bill_kind),
                    "extraction_status_{}".format(bill_kind),
                    "extraction_preview_{}".format(bill_kind),
                    "extraction_error_{}".format(bill_kind),
                    "billing_month_derived_{}".format(bill_kind)):
            st.session_state.pop(key, None)
        return False

    content = uploaded.getvalue()
    signature = hashlib.sha256(
        b"bill-parser-v9|" + uploaded.name.encode("utf-8") + content
    ).hexdigest()
    st.success("Bill Uploaded Successfully · {}".format(uploaded.name))
    if uploaded.name.lower().endswith((".jpg", ".jpeg", ".png")):
        try:
            st.image(Image.open(io.BytesIO(content)), caption=title, width="stretch")
        except (OSError, UnidentifiedImageError):
            st.warning("Image preview is unavailable because the selected file could not be decoded.")
    else:
        st.caption("PDF selected · {:.1f} KB".format(len(content) / 1024))

    if st.session_state.get(signature_key) != signature:
        for field in (
            "billing_month", "period_start", "period_end", "days", "meter_multiplier",
            "previous_reading", "current_reading", "units", "amount", "energy_charges",
            "fixed_charges", "customer_charges", "duty", "other_charges", "arrears",
            "adjustments",
            "extraction_error",
        ):
            st.session_state.pop("ocr_{}_{}".format(bill_kind, field), None)
        with st.spinner("Extracting Bill Information"):
            extract_uploaded_bill(uploaded, bill_kind)
        st.session_state[signature_key] = signature

    status = st.session_state.get("extraction_status_{}".format(bill_kind))
    preview = st.session_state.get("extraction_preview_{}".format(bill_kind), "")
    if uploaded.name.lower().endswith(".pdf"):
        with st.expander("PDF bill preview", expanded=bool(preview)):
            st.caption(uploaded.name)
            st.text(preview or "No readable text preview is available for this PDF.")
    if status == "completed":
        st.success("Extraction Completed")
        extracted = st.session_state.get("extracted_{}".format(bill_kind), {})
        labels = {
            "billing_month": "Billing Month",
            "period_start": "Period start",
            "period_end": "Period end",
            "days": "Billing days",
            "previous_reading": "Previous reading",
            "current_reading": "Current reading",
            "meter_multiplier": "Meter factor",
            "units": "Units",
            "amount": "Bill amount",
            "energy_charges": "Energy charges",
            "fixed_charges": "Fixed charges",
            "customer_charges": "Customer charges",
            "duty": "Electricity duty",
            "other_charges": "Additional charges",
            "arrears": "Arrears",
            "adjustments": "Adjustments",
        }
        recognized = [
            "{}: {}".format(labels[field], extracted[field])
            for field in labels if extracted.get(field) is not None
        ]
        st.caption("Recognized: " + (" · ".join(recognized) if recognized else "No bill values recognized."))
        st.info("OCR may misread digits. Review every extracted value against the bill before confirming.")
        if st.session_state.get("billing_month_derived_{}".format(bill_kind)):
            st.caption("Billing month was inferred from the period end; please verify it.")
        return True

    error_message = st.session_state.get("extraction_error_{}".format(bill_kind))
    if error_message:
        st.error("Extraction Failed. " + error_message)
    else:
        st.error("Extraction Failed. No supported bill details could be read from this file.")
    st.caption("Try another clear photo/PDF, retry extraction, or switch to Manual Entry.")
    if st.button("Retry extraction", key="retry_ocr_{}".format(bill_kind)):
        st.session_state.pop(signature_key, None)
        st.rerun()
    return False


def render_bill_entry_page() -> None:
    page_header("Investigate My Bill",
                "Enter both bills manually or upload them separately for OCR extraction.",
                "PRIMARY WORKFLOW")
    previous_mode = st.session_state.get("bill_entry_mode")
    if previous_mode == "Manual entry":
        st.session_state.bill_entry_mode = "Manual Entry"
    elif previous_mode == "Photo / PDF extraction (OCR)":
        st.session_state.bill_entry_mode = "Photo / OCR Extraction"
    entry_mode = st.radio(
        "How would you like to provide your electricity bill?",
        ["Manual Entry", "Photo / OCR Extraction"],
        horizontal=True,
        key="bill_entry_mode",
    )
    if entry_mode == "Manual Entry":
        previous_values = render_bill_fields(
            "previous", st.session_state.previous, "manual")
        current_values = render_bill_fields(
            "current", st.session_state.current, "manual")
        if st.button("Submit Bill Details", type="primary"):
            confirm_bill_entries(previous_values, current_values, entry_mode)
        if (st.session_state.analyzed
                and st.session_state.entry_method == entry_mode):
            render_results()
        return

    previous_column, current_column = st.columns(2)
    with previous_column:
        previous_ready = render_ocr_upload("previous")
    with current_column:
        current_ready = render_ocr_upload("current")

    previous_values = None
    current_values = None
    if previous_ready:
        previous_values = render_bill_fields(
            "previous", st.session_state.get("extracted_previous", {}), "ocr",
            include_meter_factor=True)
    if current_ready:
        current_values = render_bill_fields(
            "current", st.session_state.get("extracted_current", {}), "ocr",
            include_meter_factor=True)
    if previous_ready and current_ready:
        if st.button("Confirm Extracted Details", type="primary"):
            current_factor = current_values.get("meter_multiplier")
            meter_factor = current_factor
            if meter_factor is None:
                meter_factor = previous_values.get("meter_multiplier")
            confirm_bill_entries(
                previous_values, current_values, entry_mode, meter_factor)
    elif previous_ready or current_ready:
        st.info("Upload and process both the previous and current bills to confirm the details.")
    if (st.session_state.analyzed
            and st.session_state.entry_method == entry_mode):
        render_results()


def render_dashboard() -> None:
    page_header("Welcome to BillSense AI",
                "Understand, verify and investigate your electricity bills.",
                "TELANGANA · DOMESTIC CONSUMERS")
    intro, action = st.columns([2.2, 1.3])
    intro.markdown("#### Your investigation workspace")
    intro.markdown('<p class="muted">Your records are saved locally on this device · No DISCOM account connection</p>',
                   unsafe_allow_html=True)
    action.button("Investigate New Bill", type="primary", width="stretch",
                  on_click=navigate_to, args=("Investigate My Bill",))

    investigations = st.session_state.investigations
    history = pd.DataFrame(st.session_state.history)
    monthly_average = None
    if not history.empty:
        latest_history = history.sort_values("Month").iloc[-1]["Units"]
        monthly_average = float(latest_history)
    elif investigations:
        latest = investigations[0]["snapshot"]["current"]
        units, days = latest.get("units"), latest.get("days")
        if units is not None and days:
            monthly_average = float(units) / float(days) * 30
    elif st.session_state.analyzed:
        units = st.session_state.current.get("units")
        days = st.session_state.current.get("days")
        if units is not None and days:
            monthly_average = float(units) / float(days) * 30
    needs_review = sum(
        item["status"] in ("NEEDS INVESTIGATION", "CALCULATION MISMATCH", "INSUFFICIENT EVIDENCE")
        for item in investigations
    )
    completed = sum(item["status"] == "VERIFIED" for item in investigations)

    cards = st.columns(4)
    cards[0].metric("Total Bills Analysed", len(investigations),
                    help="Total saved bill investigations on this device.")
    cards[1].metric("Current Month Consumption", "—" if monthly_average is None else "{:.0f} kWh".format(monthly_average),
                    help="Latest recorded monthly usage, or the current bill normalized to 30 days.")
    cards[2].metric("Investigations Requiring Attention", needs_review,
                    help="Investigations with a possible discrepancy, calculation mismatch or missing evidence.")
    cards[3].metric("Completed Investigations", completed,
                    help="Investigations with complete tracked evidence and an applicable verified tariff.")
    st.caption("Consumption is based on available records. A review status is not a determination that a bill is incorrect.")

    left, right = st.columns([1.5, 1])
    with left:
        st.subheader("Consumption trend")
        if not history.empty:
            trend = history.sort_values("Month")
            chart_title = "Entered monthly consumption"
            x_name = "Month"
        elif investigations:
            records = []
            for record in investigations:
                bill = record["snapshot"]["current"]
                units = bill.get("units")
                if units is not None:
                    period = bill.get("period_end") or bill.get("bill_date") or record["time"][:10]
                    records.append({"Period": period[:7], "Units": units})
            trend = pd.DataFrame(records).groupby("Period", as_index=False)["Units"].mean().sort_values("Period")
            chart_title = "Saved investigations by billing month"
            x_name = "Period"
        elif st.session_state.analyzed:
            trend = pd.DataFrame([
                {"Period": "Previous bill", "Units": st.session_state.previous.get("units")},
                {"Period": "Current bill", "Units": st.session_state.current.get("units")},
            ]).dropna()
            chart_title = "Previous vs current bill"
            x_name = "Period"
        else:
            trend = pd.DataFrame()
            chart_title = "Consumption trend"
            x_name = "Period"
        if not trend.empty:
            st.plotly_chart(px.line(trend, x=x_name, y="Units", markers=True, title=chart_title,
                                    color_discrete_sequence=[GREEN]),
                            width="stretch", config={"displayModeBar": False})
        else:
            st.info("Load the demo or add monthly records to see a consumption trend.")
    with right:
        st.subheader("Recent investigations")
        if investigations:
            for record in investigations[:5]:
                current = record["snapshot"]["current"]
                previous = record["snapshot"]["previous"]
                period = current.get("period_end") or current.get("bill_date") or "Billing date unavailable"
                if record.get("is_demo"):
                    period = "DEMO DATA · " + period
                st.markdown(
                    "**{}** · {}  \nPrevious ₹{} → current ₹{} · {} units · {}".format(
                        record["id"][:8], period,
                        "—" if previous.get("amount") is None else "{:,.0f}".format(previous["amount"]),
                        "—" if current.get("amount") is None else "{:,.0f}".format(current["amount"]),
                        "—" if current.get("units") is None else "{:,.0f}".format(current["units"]),
                        record["status"]),
                    )
                if st.button("View Report", key="dashboard_report_{}".format(record["id"])):
                    st.session_state.selected_report_id = record["id"]
                    st.session_state.report_selector = record["id"]
                    st.session_state.page = "Investigation Report"
        else:
            st.info("Your saved investigations will appear here.")
        st.markdown('<div class="note"><b>Designed for evidence, not accusations.</b><br>BillSense AI highlights what to verify and what information is still missing.</div>',
                    unsafe_allow_html=True)


def render_report_page() -> None:
    page_header("Investigation Report",
                "A documented, evidence-led view of what changed and what still needs checking.",
                "EVIDENCE SUMMARY")
    investigations = st.session_state.investigations
    if not investigations:
        st.info("Analyze a bill or load synthetic demo data to generate an investigation.")
        st.button("Load demo investigation", on_click=load_demo)
        return
    ids = [record["id"] for record in investigations]
    selected_id = st.session_state.get("selected_report_id")
    default_index = ids.index(selected_id) if selected_id in ids else 0
    record_id = st.selectbox(
        "Saved investigation",
        ids,
        index=default_index,
        format_func=lambda value: next(
            "{} · {} · ₹{}{}".format(
                item["time"][:16], item["discom"],
                "—" if item["amount"] is None else "{:,.0f}".format(item["amount"]),
                " · DEMO DATA" if item["is_demo"] else "")
            for item in investigations if item["id"] == value),
        key="report_selector",
    )
    st.session_state.selected_report_id = record_id
    selected = get_investigation(record_id)
    if selected is None:
        st.error("The selected saved investigation could not be found.")
        return
    snapshot = selected["snapshot"]
    comparison = snapshot["comparison"]
    meter = snapshot["meter"]
    tariff_result = snapshot["tariff_result"]
    findings = snapshot["findings"]
    completeness = snapshot["completeness"]
    current = snapshot["current"]
    previous = snapshot["previous"]
    consumer = snapshot["consumer"]
    report = build_report(consumer, previous, current, comparison, meter,
                          findings, completeness, tariff_result,
                          snapshot.get("appliance_estimates"))
    st.session_state.report_text = report
    if selected["is_demo"]:
        st.warning("DEMO DATA — synthetic values for illustration only; not a verified bill or tariff calculation.")
    headline, status = st.columns([3, 1])
    headline.markdown("### {} · {}".format(consumer.get("discom", "Telangana DISCOM"),
                                           consumer.get("service_number") or "Service number not supplied"))
    headline.caption("Investigation ID: {}".format(selected["id"]))
    status.metric("Evidence completeness", "{}%".format(completeness["percentage"]),
                  "{} / {} fields".format(completeness["available"], completeness["total"]))
    st.progress(completeness["percentage"] / 100)
    st.markdown("**Investigation status: {}**".format(selected["status"]))
    st.caption("Completeness measures available information; it is not the probability of an incorrect bill.")
    evidence = snapshot.get("evidence", {})
    evidence_rows = [
        {"Evidence": "Previous bill document", "Status": "Available" if evidence.get("previous_bill") else "Missing"},
        {"Evidence": "Current bill document", "Status": "Available" if evidence.get("current_bill") else "Missing"},
        {"Evidence": "Meter photograph", "Status": "Available" if evidence.get("meter_photo") else "Missing"},
        {"Evidence": "Previous reading evidence", "Status": "Available" if evidence.get("previous_reading_evidence") else "Missing"},
        {"Evidence": "Tariff information", "Status": "Verified" if tariff_result else "Unverified"},
        {"Evidence": "Historical bills", "Status": "Available" if evidence.get("historical_bills") else "Missing"},
    ]
    st.subheader("Evidence availability")
    st.dataframe(pd.DataFrame(evidence_rows), width="stretch", hide_index=True)

    summary = st.columns(4)
    summary[0].metric("Previous bill", "₹{:,.0f}".format(previous["amount"]) if previous.get("amount") is not None else "—",
                      "{} units".format(previous.get("units") if previous.get("units") is not None else "—"))
    summary[1].metric("Current bill", "₹{:,.0f}".format(current["amount"]) if current.get("amount") is not None else "—",
                      "{} units".format(current.get("units") if current.get("units") is not None else "—"))
    summary[2].metric("Amount change", "—" if comparison["amount_change_pct"] is None else "{:+.1f}%".format(comparison["amount_change_pct"]),
                      "₹ difference unavailable" if comparison["amount_difference"] is None else "₹{:,.2f}".format(comparison["amount_difference"]))
    summary[3].metric("Meter check", "—" if meter["difference"] is None else "{:+.1f} units".format(meter["difference"]),
                      "billed minus reading-derived")

    st.markdown('<p class="section-label">Investigation findings</p>', unsafe_allow_html=True)
    if not tariff_result:
        st.markdown('<div class="report-card finding-amber"><h4>Tariff verification status · Not verified</h4><span class="muted">No applicable verified TGERC tariff is configured for this bill. The investigation does not use assumed rates.</span></div>',
                    unsafe_allow_html=True)
    for finding in findings:
        if finding["title"] == "Tariff calculation unavailable":
            continue
        card_class = "finding-red" if finding["title"] == "Meter units differ from billed units" else (
            "finding-amber" if finding["category"] in ("A", "B", "D") else "finding-green")
        with st.container():
            st.markdown('<div class="report-card {}"><span class="section-label">{} · {}</span><h4>{}</h4><p>{}</p></div>'.format(
                card_class, finding["category"], finding["title"], finding["title"], finding["explanation"]),
                unsafe_allow_html=True)
            with st.expander("Evidence, missing information and next action"):
                st.markdown("**Evidence used**  \n" + "\n".join("- " + item for item in finding["evidence"]))
                st.markdown("**Still needed**  \n" + "\n".join("- " + item for item in finding["missing_information"]))
                st.markdown("**Suggested next step**  \n" + finding["next_action"])
    with st.expander("Full report and complaint draft"):
        st.text(report)
    download_col, _ = st.columns([1, 2])
    download_col.download_button("Download investigation report (.txt)", report,
                                 file_name="billsense_investigation.txt", mime="text/plain",
                                 type="primary", width="stretch")
    try:
        pdf = report_pdf(report)
        download_col.download_button("Download investigation report (.pdf)", pdf,
                                     file_name="billsense_investigation.pdf",
                                     mime="application/pdf", width="stretch")
    except ImportError:
        st.info("PDF export is unavailable; download the text report.")


def render_tariff_page() -> None:
    page_header("Tariff Verification",
                "Compare bill components only against an applicable, verified tariff version.",
                "TGERC RATE CHECK")
    consumer = st.session_state.consumer
    current = st.session_state.current
    field_cols = st.columns(4)
    field_cols[0].metric("Category", consumer.get("category") or "Domestic")
    field_cols[1].metric("DISCOM", consumer.get("discom") or "Not supplied")
    field_cols[2].metric("Sanctioned load", "—" if consumer.get("sanctioned_load") is None else "{} kW".format(consumer["sanctioned_load"]))
    field_cols[3].metric("Gruha Jyothi", consumer.get("gruha_jyothi") or "Unknown")
    st.caption("Gruha Jyothi eligibility is displayed for context; this prototype does not apply a subsidy.")
    if current.get("amount") is not None:
        st.metric("Actual bill amount", "₹{:,.2f}".format(current["amount"]),
                  "User-entered amount; not an official bill check")

    selected = select_tariff(TARIFF_CONFIG.get("tariffs", []), current.get("bill_date"),
                             consumer.get("discom"), consumer.get("category", "Domestic"))
    if not TARIFF_CONFIG.get("verified") or not selected:
        st.markdown('<div class="report-card finding-amber"><h4>No applicable verified tariff version</h4><span class="muted">Rates are intentionally not invented. Add an effective-dated tariff verified against the relevant TGERC order to the configuration file.</span></div>',
                    unsafe_allow_html=True)
        st.caption("Configuration: {}".format(TARIFF_PATH))
    else:
        st.markdown('<div class="report-card finding-green"><h4>Verified tariff version selected</h4><span class="muted">{} · Effective {} to {}</span></div>'.format(
            selected.get("name", "Configured tariff"), selected.get("effective_from", "not specified"),
            selected.get("effective_to", "not specified")), unsafe_allow_html=True)

    with st.form("tariff_check_form"):
        c1, c2, c3 = st.columns(3)
        category = c1.selectbox("Consumer category", ["Domestic"])
        load = c2.number_input("Sanctioned load (kW)", min_value=0.0,
                               value=consumer.get("sanctioned_load"), step=0.5)
        units = c3.number_input("Consumption units", min_value=0.0,
                                value=current.get("units"), step=1.0)
        d1, d2 = st.columns(2)
        days = d1.number_input("Billing period (days)", min_value=1, value=int(current.get("days") or 30))
        actual_amount = d2.number_input("Actual bill amount (₹)", min_value=0.0, value=current.get("amount"))
        calculate = st.form_submit_button("Calculate verified components", type="primary")
    if calculate:
        consumer.update({"category": category, "sanctioned_load": load})
        current["units"], current["days"], current["amount"] = units, float(days), actual_amount
        st.session_state.consumer = consumer
        st.session_state.current = current
        if selected:
            if load is None or units is None:
                st.error("Enter sanctioned load and consumption units before calculating.")
            else:
                try:
                    st.session_state.tariff_comparison = calculate_tariff(units, int(days), load, selected)
                    st.session_state.tariff_comparison_context = (
                        selected.get("name"), current.get("bill_date"), consumer.get("discom"),
                        category, float(load), float(units), int(days))
                except ValueError as error:
                    st.error(str(error))
    st.markdown("#### Bill line items")
    charge_keys = [("Energy charges", "energy_charges"), ("Fixed charges", "fixed_charges"),
                   ("Customer charges", "customer_charges"), ("Duty / taxes", "duty"),
                   ("Arrears", "arrears"), ("Adjustments", "adjustments"),
                   ("Other charges", "other_charges")]
    entered = [{"Component": name, "Bill amount (₹)": current.get(key)}
               for name, key in charge_keys if current.get(key) is not None]
    if entered:
        st.dataframe(pd.DataFrame(entered), width="stretch", hide_index=True)
    else:
        st.info("No itemized charge values entered. Add them on Investigate My Bill for a line-by-line comparison.")

    estimate = st.session_state.get("tariff_comparison")
    expected_context = (
        selected.get("name") if selected else None, current.get("bill_date"), consumer.get("discom"),
        consumer.get("category", "Domestic"), float(consumer.get("sanctioned_load") or 0),
        float(current.get("units") or 0), int(current.get("days") or 30))
    if st.session_state.get("tariff_comparison_context") != expected_context:
        estimate = None
    if selected and estimate:
        left, right = st.columns([1, 1.4])
        left.metric("Configured tariff components", "₹{:,.2f}".format(estimate["known_total"]))
        left.caption(estimate["notice"])
        components = pd.DataFrame([
            {"Component": "Calculated energy", "Amount (₹)": estimate["energy_charges"]},
            {"Component": "Calculated fixed", "Amount (₹)": estimate["fixed_charges"]},
            {"Component": "Calculated customer", "Amount (₹)": estimate["customer_charges"]},
        ])
        right.plotly_chart(px.bar(components, x="Component", y="Amount (₹)",
                                  title="Calculated tariff components",
                                  color_discrete_sequence=[GREEN]),
                           width="stretch", config={"displayModeBar": False})
        if current.get("amount") is not None:
            st.info("Compare the actual total with the configured component subtotal carefully. Duties, taxes, arrears and adjustments are excluded unless the verified tariff configuration covers them.")
        st.dataframe(pd.DataFrame(estimate["breakdown"]), width="stretch", hide_index=True)


def render_complaint_assistant() -> None:
    page_header("Complaint Assistant",
                "Prepare a clear, editable request for explanation using the evidence you have.",
                "DRAFT · NOT SUBMITTED")
    if not st.session_state.analyzed:
        st.info("Analyze a bill first, or load the synthetic demonstration.")
        st.button("Load demo investigation", on_click=load_demo)
        return
    try:
        comparison, meter, tariff_result, findings, _ = calculation_bundle()
    except ValueError as error:
        st.error(str(error))
        return
    evidence = "Previous bill: {} units, ₹{}; current bill: {} units, ₹{}.".format(
        st.session_state.previous.get("units", "not supplied"),
        st.session_state.previous.get("amount", "not supplied"),
        st.session_state.current.get("units", "not supplied"),
        st.session_state.current.get("amount", "not supplied"))
    evidence += " Bill amount change: {}; consumption change: {}.".format(
        "not calculable" if comparison["amount_change_pct"] is None else "{:+.1f}%".format(comparison["amount_change_pct"]),
        "not calculable" if comparison["unit_change_pct"] is None else "{:+.1f}%".format(comparison["unit_change_pct"]))
    if meter.get("difference") is not None:
        evidence += " Reading-derived units: {:.2f}; billed minus derived: {:.2f} units.".format(
            meter["meter_units"], meter["difference"])
    evidence += " Tariff verification: {}.".format(
        "configured verified components available" if tariff_result else "unavailable; no verified applicable tariff configured")
    evidence += " Findings: " + "; ".join(item["title"] for item in findings)
    evidence += " Missing information: " + "; ".join(
        sorted({item for finding in findings for item in finding["missing_information"]}))
    st.subheader("Investigation evidence")
    st.write(evidence)
    category_options = ["Unexpected bill increase", "Meter reading difference",
                        "Unclear additional charge", "Billing period question", "Other"]
    with st.form("complaint_inputs"):
        st.subheader("Complaint details")
        c1, c2 = st.columns(2)
        name = c1.text_input("Consumer name (optional)", value=st.session_state.get("complaint_name", ""))
        service = c2.text_input("USC / service number", value=st.session_state.consumer.get("service_number", ""))
        c3, c4, c5 = st.columns(3)
        contact = c3.text_input("Contact details (optional)", value=st.session_state.get("complaint_contact", ""))
        discom = c4.selectbox("DISCOM", ["TGSPDCL", "TGNPDCL"],
                              index=["TGSPDCL", "TGNPDCL"].index(st.session_state.consumer.get("discom", "TGSPDCL")))
        category = c5.selectbox("Complaint category", category_options)
        billing_month = st.text_input(
            "Billing month",
            value=st.session_state.current.get("period_end") or
                  st.session_state.current.get("bill_date") or "",
        )
        issue = st.text_area("Identified issue", value=st.session_state.get(
            "complaint_issue", findings[0]["explanation"] if findings else "Please review the bill details."))
        evidence_summary = st.text_area("Evidence summary", value=st.session_state.get("complaint_evidence", evidence))
        generate = st.form_submit_button("Generate complaint draft", type="primary")
    if generate:
        st.session_state.complaint_name = name
        st.session_state.complaint_contact = contact
        st.session_state.complaint_issue = issue
        st.session_state.complaint_evidence = evidence_summary
        st.session_state.complaint_draft = (
            "To: Customer Service Officer, {discom}\n"
            "Subject: {category} - bill verification request for {month}\n\n"
            "Dear Sir/Madam,\n\n"
            "I am {name} and request clarification regarding the electricity bill for service number {service}.\n\n"
            "Issue: {issue}\n\nEvidence available: {evidence}\n\n"
            "Please verify the meter readings, billing period and itemized charges as applicable, and explain any differences. "
            "I am requesting a review and am not asserting an error without verification. "
            "I can provide copies of the bills and meter photographs upon request.\n\n"
            "Sincerely,\n{name}\n{contact}\n\n"
            "This draft was prepared by BillSense AI and has not been submitted."
        ).format(discom=discom, category=category, name=name or "[Consumer name]",
                 month=billing_month or "[billing month]",
                 service=service or "[service number]", issue=issue, evidence=evidence_summary,
                 contact=contact)
    if "complaint_draft" in st.session_state:
        st.subheader("Editable complaint draft")
        st.text_area("Review and edit before sending", key="complaint_draft", height=280)
        st.download_button("Download complaint draft (.txt)", st.session_state.complaint_draft,
                           file_name="billsense_complaint_draft.txt", mime="text/plain",
                           type="primary", width="stretch")
    st.warning("This prototype prepares a complaint draft only. It does not submit complaints to the electricity department.")


init_state()
st.sidebar.markdown("## ⚡ BillSense AI")
st.sidebar.caption("EVIDENCE-BASED BILL INVESTIGATION")
pages = ["Home Dashboard", "Investigate My Bill", "Tariff Verification",
         "Consumption Analysis", "Appliance Energy Estimator",
         "Investigation Report", "Complaint Assistant",
         "Help & Support", "About BillSense AI", "Settings"]
page_labels = {
    "Home Dashboard": "Dashboard",
    "Investigate My Bill": "Investigate Bill",
    "Tariff Verification": "Tariff Verification",
    "Consumption Analysis": "Consumption Analysis",
    "Appliance Energy Estimator": "Appliance Estimator",
    "Investigation Report": "Investigation Report",
    "Complaint Assistant": "Complaint Assistant",
    "Help & Support": "Help & Support",
    "About BillSense AI": "About",
    "Settings": "Settings",
}
st.sidebar.markdown("### MAIN NAVIGATION")
main_pages = pages[:7]
support_pages = pages[7:]
for destination in main_pages:
    st.sidebar.button(
        page_labels[destination],
        key="nav_{}".format(destination),
        type="primary" if st.session_state.page == destination else "secondary",
        width="stretch",
        on_click=navigate_to,
        args=(destination,),
    )
st.sidebar.markdown("---")
st.sidebar.markdown("### SUPPORT")
for destination in support_pages:
    st.sidebar.button(
        page_labels[destination],
        key="nav_{}".format(destination),
        type="primary" if st.session_state.page == destination else "secondary",
        width="stretch",
        on_click=navigate_to,
        args=(destination,),
    )
page = st.session_state.page
st.sidebar.caption("Telangana · TGSPDCL / TGNPDCL")

if page == "Home Dashboard":
    render_dashboard()
    st.markdown('<div class="note"><b>Synthetic demo scenario</b> · Demo bills are illustrative only; no government billing data or verified tariff rates are used.</div>',
                unsafe_allow_html=True)
    st.button("Load Demo Data", on_click=load_demo)

elif page == "Investigate My Bill":
    render_bill_entry_page()

elif page == "Tariff Verification":
    render_tariff_page()

elif page == "Consumption Analysis":
    page_header("Consumption Analysis",
                "Compare daily usage as well as total units, then track monthly changes.",
                "USAGE TRENDS")
    try:
        comparison, _, _, findings, _ = calculation_bundle()
        compare_metrics = st.columns(4)
        compare_metrics[0].metric("Previous bill", "—" if st.session_state.previous.get("units") is None else "{:.0f} units".format(st.session_state.previous["units"]))
        compare_metrics[1].metric("Current bill", "—" if st.session_state.current.get("units") is None else "{:.0f} units".format(st.session_state.current["units"]))
        compare_metrics[2].metric("Daily average (current)", "—" if comparison["current_daily_units"] is None else "{:.1f} units/day".format(comparison["current_daily_units"]))
        compare_metrics[3].metric("Consumption change", "—" if comparison["unit_change_pct"] is None else "{:+.1f}%".format(comparison["unit_change_pct"]))
        comparison_data = pd.DataFrame([
            {"Bill": "Previous", "Units": st.session_state.previous.get("units")},
            {"Bill": "Current", "Units": st.session_state.current.get("units")},
        ]).dropna()
        if not comparison_data.empty:
            st.plotly_chart(px.bar(comparison_data, x="Bill", y="Units", color="Bill",
                                   title="Previous versus current consumption",
                                   color_discrete_sequence=[GREEN, NAVY]),
                            width="stretch", config={"displayModeBar": False})
        unusual = [item for item in findings if item["title"] in (
            "Consumption rose by more than 20%", "Billing periods differ")]
        for item in unusual:
            st.warning("{}: {}".format(item["title"], item["explanation"]))
    except ValueError as error:
        st.error(str(error))

    st.subheader("Monthly usage history")
    st.caption("Add dated bill records to build a consumption trend and simple forecast.")
    with st.form("history_form"):
        h1, h2 = st.columns(2)
        month = h1.text_input("Bill month (for example 2026-10)")
        units = h2.number_input("Consumption (units)", min_value=0.0, value=0.0, step=1.0)
        add_record = st.form_submit_button("Add monthly record")
    if add_record:
        if not month.strip():
            st.error("Enter a bill month.")
        else:
            try:
                datetime.strptime(month.strip(), "%Y-%m")
                st.session_state.history.append({"Month": month.strip(), "Units": units})
                st.success("Record added.")
            except ValueError:
                st.error("Use YYYY-MM format for the bill month.")
    if st.session_state.history:
        history = pd.DataFrame(st.session_state.history)
        st.dataframe(history, width="stretch", hide_index=True)
        st.plotly_chart(px.line(history, x="Month", y="Units", markers=True,
                                title="Recorded monthly consumption", color_discrete_sequence=[GREEN]),
                        width="stretch")
        avg = history["Units"].mean()
        st.metric("Average monthly consumption", "{:.1f} units".format(avg))
        if len(history) >= 3:
            forecast_units = float(history["Units"].tail(3).mean())
            st.metric("Next month estimate (3-month moving average)", "{:.1f} units".format(forecast_units))
            latest_month = datetime.strptime(str(history["Month"].iloc[-1]), "%Y-%m")
            next_month = (latest_month.replace(day=28) + pd.Timedelta(days=4)).replace(day=1)
            applicable = select_tariff(TARIFF_CONFIG.get("tariffs", []), next_month.strftime("%Y-%m-%d"),
                                       st.session_state.consumer.get("discom"),
                                       st.session_state.consumer.get("category", "Domestic"))
            if applicable and st.session_state.consumer.get("sanctioned_load") is not None:
                try:
                    forecast = calculate_tariff(forecast_units, 30,
                                                float(st.session_state.consumer["sanctioned_load"]),
                                                applicable)
                    st.metric("Estimated known tariff components", "₹{:.2f}".format(forecast["known_total"]))
                    st.caption("Estimate excludes any charge components not defined by the verified tariff configuration.")
                except ValueError as error:
                    st.warning("Bill estimate unavailable: {}".format(error))
            elif applicable:
                st.info("Enter sanctioned load to estimate fixed tariff components.")
        else:
            st.info("Add at least 3 records for a next-month moving-average estimate.")
        st.caption("A consumption estimate is not a prediction guarantee. A bill amount estimate is shown only when an applicable verified tariff is configured.")
    else:
        st.info("More records are required. Add at least 3 monthly records for a next-month estimate.")

elif page == "Appliance Energy Estimator":
    page_header("Appliance Energy Estimator",
                "Estimate how household devices contribute to monthly consumption.",
                "HOUSEHOLD USAGE")
    st.caption("Estimates only. Actual appliance consumption varies with operating conditions and efficiency.")
    count = len(st.session_state.appliances)
    for index in range(count):
        item = st.session_state.appliances[index]
        with st.expander("{} · Appliance {}".format(item.get("name") or "New appliance", index + 1), expanded=True):
            c1, c2, c3, c4, c5 = st.columns(5)
            item["name"] = c1.text_input("Name", value=item.get("name", ""), key="app_name_{}".format(index))
            item["watts"] = c2.number_input("Watts", min_value=0.0, value=float(item.get("watts", 0)), key="app_watts_{}".format(index))
            item["quantity"] = c3.number_input("Quantity", min_value=0.0, value=float(item.get("quantity", 1)), key="app_qty_{}".format(index))
            item["hours_per_day"] = c4.number_input("Hours/day", min_value=0.0, max_value=24.0, value=float(item.get("hours_per_day", 0)), key="app_hours_{}".format(index))
            item["days"] = c5.number_input("Days", min_value=0.0, max_value=31.0, value=float(item.get("days", 30)), key="app_days_{}".format(index))
    add_col, remove_col = st.columns(2)
    add_col.button("Add appliance", on_click=add_appliance)
    remove_col.button("Remove last appliance", disabled=not st.session_state.appliances,
                      on_click=remove_appliance)
    try:
        estimates = estimate_appliances(st.session_state.appliances)
        total = sum(row["units"] for row in estimates)
        st.metric("Total estimated monthly use", "{:.2f} units".format(total))
        if estimates:
            df = pd.DataFrame(estimates)
            st.dataframe(df[["name", "watts", "quantity", "hours_per_day", "days", "units", "share_pct"]].rename(
                columns={"name": "Appliance", "watts": "Watts", "quantity": "Quantity",
                         "hours_per_day": "Hours/day", "days": "Days", "units": "Estimated units", "share_pct": "Share (%)"}),
                width="stretch", hide_index=True)
            left, right = st.columns(2)
            left.plotly_chart(px.pie(df, names="name", values="units", title="Consumption contribution",
                                     color_discrete_sequence=px.colors.sequential.Greens), width="stretch")
            right.plotly_chart(px.bar(df, x="name", y="units", title="Estimated units by appliance",
                                      color_discrete_sequence=[GREEN]), width="stretch")
            st.session_state.appliance_estimates = estimates
    except (ValueError, TypeError) as error:
        st.error("Check appliance values: {}".format(error))

elif page == "Investigation Report":
    render_report_page()

elif page == "Complaint Assistant":
    render_complaint_assistant()

elif page == "Help & Support":
    page_header("Help & Support",
                "A simple guide to investigating a bill and understanding what the results mean.",
                "HOW TO USE BILLSENSE")
    st.subheader("Start an investigation")
    st.markdown(
        "1. Open **Investigate Bill** and upload your previous and current bills, or enter details manually.\n"
        "2. Review and correct every extracted value. OCR is best-effort and may be incomplete.\n"
        "3. Select **Submit Bill Details** or **Confirm Extracted Details** to compare amounts, units and meter readings.\n"
        "4. Review the saved results under **Investigation Report**, then prepare a complaint draft if needed."
    )
    st.info("A higher bill does not by itself prove a billing error. BillSense highlights evidence and questions to verify with your DISCOM.")
    st.subheader("Official bill enquiry portals")
    st.markdown(
        "- [TGSPDCL bill enquiry](https://webportal.tgsouthernpower.org/TGSPDCL/Billdesk/ukscOnlineBill.jsp)\n"
        "- [TGNPDCL bill enquiry](https://services.tgnpdcl.com/EBS/Consumer%20Management/OnlineBillCheck.jsp)"
    )
    st.warning("BillSense AI does not retrieve bills from these portals or submit complaints. Never share passwords or OTPs.")
    st.subheader("Understanding tariff checks")
    st.write("Tariff rates are not assumed. A numerical tariff comparison appears only when a verified effective-dated rate configuration is available.")

elif page == "About BillSense AI":
    page_header("About BillSense AI",
                "An evidence-based electricity bill investigation assistant for Telangana consumers.",
                "ABOUT")
    st.markdown(
        "BillSense AI brings bill comparisons, meter-reading checks, consumption trends, appliance estimates "
        "and complaint preparation into one connected workflow."
    )
    st.markdown('<div class="note"><b>Investigation support, not an official decision.</b><br>'
                'Calculations use the information supplied by the consumer. Only configured, verified tariff '
                'orders are used for tariff comparisons.</div>', unsafe_allow_html=True)
    st.caption("Supported DISCOMs: TGSPDCL and TGNPDCL · State: Telangana")

elif page == "Settings":
    page_header("Settings",
                "Review where your investigation history is stored and manage saved local records.",
                "LOCAL DATA")
    st.markdown("**Saved reports:** {}".format(len(st.session_state.investigations)))
    st.caption("Investigation details are stored in a local SQLite database on this device: {}".format(DATABASE_PATH))
    st.info("Uploaded bill files are processed in the current app session and are not saved to the database. Saved records include the consumer and bill details used to generate each report.")
    confirm_delete = st.checkbox("I understand this permanently deletes all saved investigation records.")
    if st.button("Delete all saved investigations", disabled=not confirm_delete):
        delete_all_investigations()
        st.session_state.investigations = []
        st.session_state.analyzed = False
        st.session_state.pop("selected_report_id", None)
        st.session_state.pop("report_selector", None)
        st.success("All saved investigations were deleted from this device.")

st.sidebar.markdown("---")
st.sidebar.caption("Information support only · Verify charges with your DISCOM")
