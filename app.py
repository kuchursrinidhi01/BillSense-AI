import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd
import plotly.express as px
import streamlit as st

from modules.appliance_estimator import estimate_appliances
from modules.bill_comparison import compare_bills
from modules.bill_parser import parse_bill
from modules.investigation_engine import evidence_completeness, investigate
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
        "investigations": [],
        "previous": {"amount": None, "units": None, "days": None, "previous_reading": None,
                     "current_reading": None, "energy_charges": None, "fixed_charges": None,
                     "customer_charges": None, "duty": None, "arrears": None, "adjustments": None,
                     "other_charges": None},
        "current": {"amount": None, "units": None, "days": None, "previous_reading": None,
                    "current_reading": None, "energy_charges": None, "fixed_charges": None,
                    "customer_charges": None, "duty": None, "arrears": None, "adjustments": None,
                    "other_charges": None, "bill_date": None, "period_start": None, "period_end": None},
        "consumer": {"discom": "TGSPDCL", "category": "Domestic", "service_number": "",
                     "sanctioned_load": None, "gruha_jyothi": "Unknown"},
        "meter_multiplier": 1.0,
        "appliances": [
            {"name": "Ceiling fan", "watts": 60, "quantity": 2, "hours_per_day": 8, "days": 30},
            {"name": "LED lights", "watts": 9, "quantity": 5, "hours_per_day": 5, "days": 30},
            {"name": "Refrigerator", "watts": 150, "quantity": 1, "hours_per_day": 10, "days": 30},
        ],
        "history": [],
        "analyzed": False,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def sync_demo_form_defaults() -> None:
    previous = st.session_state.previous
    current = st.session_state.current
    consumer = st.session_state.consumer
    values = {
        "form_prev_amount": previous["amount"], "form_prev_units": previous["units"],
        "form_prev_days": previous["days"], "form_prev_reading": previous["previous_reading"],
        "form_prev_current_reading": previous["current_reading"],
        "form_curr_amount": current["amount"], "form_curr_units": current["units"],
        "form_curr_days": current["days"], "form_curr_prev_reading": current["previous_reading"],
        "form_curr_reading": current["current_reading"], "form_multiplier": st.session_state.meter_multiplier,
        "form_energy": current["energy_charges"], "form_fixed": current["fixed_charges"],
        "form_customer": current["customer_charges"], "form_duty": current["duty"],
        "form_arrears": current["arrears"], "form_adjustments": current["adjustments"],
        "form_other": current["other_charges"], "form_bill_date": current["bill_date"],
        "form_period_start": current["period_start"], "form_period_end": current["period_end"],
        "form_usc": consumer["service_number"],
    }
    for key, value in values.items():
        st.session_state[key] = value


def load_demo() -> None:
    st.session_state.previous = {
        "amount": 1200.0, "units": 200.0, "days": 30.0, "previous_reading": 4800.0,
        "current_reading": 5000.0, "energy_charges": 900.0, "fixed_charges": 100.0,
        "customer_charges": 20.0, "duty": 50.0, "arrears": 0.0, "adjustments": 0.0,
        "other_charges": 130.0,
    }
    st.session_state.current = {
        "amount": 2100.0, "units": 230.0, "days": 30.0, "previous_reading": 5000.0,
        "current_reading": 5230.0, "energy_charges": 1100.0, "fixed_charges": 100.0,
        "customer_charges": 20.0, "duty": 65.0, "arrears": 400.0, "adjustments": 200.0,
        "other_charges": 215.0, "bill_date": "2026-12-01",
        "period_start": "2026-11-01", "period_end": "2026-11-30",
    }
    st.session_state.consumer = {
        "discom": "TGSPDCL", "category": "Domestic", "service_number": "DEMO-TS-001234",
        "sanctioned_load": 3.0, "gruha_jyothi": "Unknown",
    }
    st.session_state.meter_multiplier = 1.0
    st.session_state.analyzed = True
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
    comparison, meter, _, findings, _ = calculation_bundle()
    has_discrepancy = any(item["title"] == "Meter units differ from billed units" for item in findings)
    needs_verification = any(item["category"] == "B" for item in findings)
    st.session_state.investigations.append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "discom": st.session_state.consumer.get("discom", "—"),
        "amount": st.session_state.current.get("amount"),
        "units": st.session_state.current.get("units"),
        "status": "Needs verification" if needs_verification else "Reviewed",
        "potential_discrepancy": has_discrepancy,
    })
    st.session_state.investigations = st.session_state.investigations[-10:]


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
        st.warning("Choose a bill file first.")
        return None
    extracted = parse_bill(uploaded.name, uploaded.getvalue())
    if not extracted.get("text_available"):
        st.warning("No text could be extracted. Scanned PDFs may need OCR software; manual entry is available.")
        return extracted

    record_key = "current" if bill_kind == "current" else "previous"
    record = st.session_state[record_key]
    current_keys = {
        "amount": "form_curr_amount", "units": "form_curr_units", "days": "form_curr_days",
        "previous_reading": "form_curr_prev_reading", "current_reading": "form_curr_reading",
        "energy_charges": "form_energy", "fixed_charges": "form_fixed",
        "customer_charges": "form_customer", "duty": "form_duty",
        "arrears": "form_arrears", "adjustments": "form_adjustments",
        "other_charges": "form_other", "bill_date": "form_bill_date",
        "period_start": "form_period_start", "period_end": "form_period_end",
    }
    previous_keys = {
        "amount": "form_prev_amount", "units": "form_prev_units", "days": "form_prev_days",
        "previous_reading": "form_prev_reading", "current_reading": "form_prev_current_reading",
    }
    form_keys = current_keys if bill_kind == "current" else previous_keys
    for key, value in extracted.items():
        if key in record and value is not None:
            record[key] = value
            widget_key = form_keys.get(key)
            if widget_key:
                st.session_state[widget_key] = value
    st.session_state[record_key] = record
    if bill_kind == "current" and extracted.get("service_number"):
        st.session_state.consumer["service_number"] = extracted["service_number"]
        st.session_state["form_usc"] = extracted["service_number"]
    st.session_state["extracted_{}".format(bill_kind)] = {
        key: value for key, value in extracted.items() if key != "text_available"
    }
    st.success("{} bill text extracted where recognizable. Review and correct the values below.".format(
        bill_kind.title()))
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


def render_dashboard() -> None:
    page_header("A clearer view of your electricity bills",
                "Compare charges, understand usage changes, and keep evidence together.",
                "TELANGANA · DOMESTIC CONSUMERS")
    intro, action = st.columns([2.2, 1.3])
    intro.markdown("#### Your investigation workspace")
    intro.markdown('<p class="muted">Private to this browser session · No DISCOM account connection</p>',
                   unsafe_allow_html=True)
    action.button("Investigate a Bill", type="primary", width="stretch",
                  on_click=navigate_to, args=("Investigate My Bill",))

    investigations = st.session_state.investigations
    history = pd.DataFrame(st.session_state.history)
    monthly_average = None
    if not history.empty:
        monthly_average = float(history["Units"].mean())
    elif st.session_state.analyzed:
        units = st.session_state.current.get("units")
        days = st.session_state.current.get("days")
        if units is not None and days:
            monthly_average = float(units) / float(days) * 30
    needs_review = sum(item["status"] == "Needs verification" for item in investigations)
    discrepancies = sum(bool(item["potential_discrepancy"]) for item in investigations)

    cards = st.columns(4)
    cards[0].metric("Investigated", len(investigations),
                    help="Total bills investigated in this session.")
    cards[1].metric("Avg kWh/month", "—" if monthly_average is None else "{:.0f} kWh".format(monthly_average),
                    help="Average monthly use from entered records or the current bill normalized to 30 days.")
    cards[2].metric("To verify", needs_review,
                    help="Investigations with a rule-based finding that needs verification.")
    cards[3].metric("Discrepancies", discrepancies,
                    help="Meter reading versus billed-unit differences; not a conclusion of billing error.")
    st.caption("Monthly average uses entered monthly records when available; otherwise it normalizes the current bill to 30 days. A discrepancy flag is a prompt to verify, not a finding of billing error.")

    left, right = st.columns([1.5, 1])
    with left:
        st.subheader("Consumption trend")
        if not history.empty:
            trend = history.sort_values("Month")
            chart_title = "Entered monthly consumption"
            x_name = "Month"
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
            recent = pd.DataFrame(investigations[-5:][::-1])
            recent["Bill amount"] = recent["amount"].apply(
                lambda value: "—" if value is None else "₹{:,.0f}".format(value))
            st.dataframe(recent[["time", "discom", "Bill amount", "status"]].rename(
                columns={"time": "Date", "discom": "DISCOM", "status": "Review status"}),
                width="stretch", hide_index=True)
        else:
            st.info("Your reviewed bills will appear here.")
        st.markdown('<div class="note"><b>Designed for evidence, not accusations.</b><br>BillSense AI highlights what to verify and what information is still missing.</div>',
                    unsafe_allow_html=True)


def render_report_page() -> None:
    page_header("Investigation Report",
                "A documented, evidence-led view of what changed and what still needs checking.",
                "EVIDENCE SUMMARY")
    if not st.session_state.analyzed:
        st.info("Analyze a bill or load synthetic demo data to generate an investigation.")
        st.button("Load demo investigation", on_click=load_demo)
        return
    try:
        comparison, meter, tariff_result, findings, completeness = calculation_bundle()
    except ValueError as error:
        st.error(str(error))
        return
    current = st.session_state.current
    previous = st.session_state.previous
    report = build_report(st.session_state.consumer, previous, current, comparison, meter,
                          findings, completeness, tariff_result,
                          st.session_state.get("appliance_estimates"))
    st.session_state.report_text = report
    headline, status = st.columns([3, 1])
    headline.markdown("### {} · {}".format(st.session_state.consumer.get("discom", "Telangana DISCOM"),
                                           st.session_state.consumer.get("service_number") or "Service number not supplied"))
    status.metric("Evidence completeness", "{}%".format(completeness["percentage"]),
                  "{} / {} fields".format(completeness["available"], completeness["total"]))
    st.progress(completeness["percentage"] / 100)
    st.caption("Completeness measures available information; it is not the probability of an incorrect bill.")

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
    if meter.get("difference") is not None:
        evidence += " Reading-derived units: {:.2f}; billed minus derived: {:.2f} units.".format(
            meter["meter_units"], meter["difference"])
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
            "To: Customer Service Officer, {discom}\\n"
            "Subject: {category} - request for bill verification\\n\\n"
            "Dear Sir/Madam,\\n\\n"
            "I am {name} and request clarification regarding the electricity bill for service number {service}.\\n\\n"
            "Issue: {issue}\\n\\nEvidence available: {evidence}\\n\\n"
            "Please verify the meter readings, billing period and itemized charges as applicable, and explain any differences. "
            "I am requesting a review and am not asserting an error without verification. "
            "I can provide copies of the bills and meter photographs upon request.\\n\\n"
            "Sincerely,\\n{name}\\n{contact}\\n\\n"
            "This draft was prepared by BillSense AI and has not been submitted."
        ).format(discom=discom, category=category, name=name or "[Consumer name]",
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
         "Investigation Report", "Complaint Assistant"]
page_labels = {
    "Home Dashboard": "Dashboard",
    "Investigate My Bill": "Investigate Bill",
    "Tariff Verification": "Tariff Verification",
    "Consumption Analysis": "Consumption Analysis",
    "Appliance Energy Estimator": "Appliance Estimator",
    "Investigation Report": "Investigation Report",
    "Complaint Assistant": "Complaint Assistant",
}
page_descriptions = {
    "Home Dashboard": "Overview and quick actions",
    "Investigate My Bill": "Upload and analyse electricity bills",
    "Tariff Verification": "Verify applicable charges",
    "Consumption Analysis": "Usage trends and comparisons",
    "Appliance Energy Estimator": "Estimate appliance consumption",
    "Investigation Report": "Evidence and findings",
    "Complaint Assistant": "Prepare a consumer complaint",
}
st.sidebar.markdown("### MAIN NAVIGATION")
page = st.sidebar.radio("Main navigation", pages, key="page",
                        format_func=lambda value: page_labels[value], label_visibility="collapsed")
st.sidebar.caption(page_descriptions[page])
st.sidebar.markdown("---")
st.sidebar.caption("Telangana · TGSPDCL / TGNPDCL")

if page == "Home Dashboard":
    render_dashboard()
    st.markdown('<div class="note"><b>Synthetic demo scenario</b> · Demo bills are illustrative only; no government billing data or verified tariff rates are used.</div>',
                unsafe_allow_html=True)
    st.button("Load Demo Data", on_click=load_demo)

elif page == "Investigate My Bill":
    page_header("Investigate My Bill",
                "Upload both bills or enter details manually. Review every extracted value before analysis.",
                "PRIMARY WORKFLOW")
    st.markdown('<div class="note">Government portal retrieval is not integrated. Retrieve your bill directly from your DISCOM portal and upload it here. Never share passwords or OTPs.</div>', unsafe_allow_html=True)
    a, b = st.columns(2)
    a.markdown("[Open TGSPDCL official bill portal](https://webportal.tgsouthernpower.org/TGSPDCL/Billdesk/ukscOnlineBill.jsp)")
    b.markdown("[Open TGNPDCL official bill portal](https://services.tgnpdcl.com/EBS/Consumer%20Management/OnlineBillCheck.jsp)")
    entry_mode = st.radio("Choose how to enter bill details",
                          ["Manual entry", "Photo / PDF extraction (OCR)"],
                          horizontal=True, key="bill_entry_mode")
    if entry_mode == "Manual entry":
        st.caption("Enter the bill values directly in the editable form below.")
    else:
        st.caption("Upload bill photos or PDFs, extract recognizable fields, then review and edit them before analysis.")
        st.subheader("Upload bill documents")
        upload_current, upload_previous = st.columns(2)
        current_file = upload_current.file_uploader(
            "Current bill (PDF or image)", type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "bmp"],
            key="current_bill_upload")
        previous_file = upload_previous.file_uploader(
            "Previous bill (PDF or image)", type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "bmp"],
            key="previous_bill_upload")
        extract_current, extract_previous = st.columns(2)
        if extract_current.button("Extract current bill", width="stretch"):
            extract_uploaded_bill(current_file, "current")
        if extract_previous.button("Extract previous bill", width="stretch"):
            extract_uploaded_bill(previous_file, "previous")
        preview_current = st.session_state.get("extracted_current")
        preview_previous = st.session_state.get("extracted_previous")
        if preview_current or preview_previous:
            with st.expander("Extracted bill information preview", expanded=True):
                preview_columns = st.columns(2)
                for column, title, preview in (
                    (preview_columns[0], "Current bill", preview_current),
                    (preview_columns[1], "Previous bill", preview_previous),
                ):
                    with column:
                        st.markdown("**{}**".format(title))
                        if preview:
                            st.dataframe(pd.DataFrame(
                                [{"Field": key.replace("_", " ").title(), "Extracted value": value}
                                 for key, value in preview.items()]),
                                width="stretch", hide_index=True)
                        else:
                            st.caption("No values extracted yet.")
    if st.button("Load Demo Data"):
        load_demo()
        st.success("Synthetic demo data loaded. Review and click Analyze Bill.")

    with st.form("bill_form"):
        st.subheader("Consumer details")
        x1, x2, x3 = st.columns(3)
        discom = x1.selectbox("DISCOM", ["TGSPDCL", "TGNPDCL"], index=["TGSPDCL", "TGNPDCL"].index(st.session_state.consumer["discom"]))
        category = x2.selectbox("Consumer category", ["Domestic"])
        usc = x3.text_input("USC / service number (optional)", value=st.session_state.consumer.get("service_number", ""), key="form_usc")
        x4, x5 = st.columns(2)
        load = x4.number_input("Sanctioned load (kW), if known", min_value=0.0, value=st.session_state.consumer.get("sanctioned_load"), step=0.5, format="%.2f")
        jyothi = x5.selectbox("Gruha Jyothi eligibility", ["Unknown", "Yes", "No"], index=["Unknown", "Yes", "No"].index(st.session_state.consumer.get("gruha_jyothi", "Unknown")))
        st.subheader("Previous bill")
        p1, p2, p3 = st.columns(3)
        prev_amount = p1.number_input("Amount (₹)", min_value=0.0, value=st.session_state.previous["amount"], key="form_prev_amount")
        prev_units = p2.number_input("Billed units", min_value=0.0, value=st.session_state.previous["units"], key="form_prev_units")
        prev_days = p3.number_input("Billing days", min_value=1.0, value=st.session_state.previous["days"], key="form_prev_days")
        p4, p5 = st.columns(2)
        prev_reading = p4.number_input("Previous bill: previous meter reading", min_value=0.0, value=st.session_state.previous["previous_reading"], key="form_prev_reading")
        prev_current_reading = p5.number_input("Previous bill: current meter reading", min_value=0.0, value=st.session_state.previous["current_reading"], key="form_prev_current_reading")
        st.subheader("Current bill")
        q1, q2, q3 = st.columns(3)
        curr_amount = q1.number_input("Amount (₹)", min_value=0.0, value=st.session_state.current["amount"], key="form_curr_amount")
        curr_units = q2.number_input("Billed units", min_value=0.0, value=st.session_state.current["units"], key="form_curr_units")
        curr_days = q3.number_input("Billing days", min_value=1.0, value=st.session_state.current["days"], key="form_curr_days")
        q4, q5, q6 = st.columns(3)
        curr_prev_reading = q4.number_input("Current bill: previous meter reading", min_value=0.0, value=st.session_state.current["previous_reading"], key="form_curr_prev_reading")
        curr_reading = q5.number_input("Current bill: current meter reading", min_value=0.0, value=st.session_state.current["current_reading"], key="form_curr_reading")
        multiplier = q6.number_input("Meter multiplier", min_value=0.01, value=float(st.session_state.meter_multiplier), step=0.1, key="form_multiplier")
        bill_date = st.text_input("Current bill date (optional; YYYY-MM-DD or as printed)",
                                  value=st.session_state.current.get("bill_date") or "", key="form_bill_date")
        d1, d2 = st.columns(2)
        period_start = d1.text_input("Billing period start (optional)",
                                     value=st.session_state.current.get("period_start") or "", key="form_period_start")
        period_end = d2.text_input("Billing period end (optional)",
                                   value=st.session_state.current.get("period_end") or "", key="form_period_end")
        st.caption("Optional itemized current bill amounts (leave blank when unknown)")
        r1, r2, r3, r4 = st.columns(4)
        energy = r1.number_input("Energy charges (₹)", min_value=0.0, value=st.session_state.current.get("energy_charges"), key="form_energy")
        fixed = r2.number_input("Fixed charges (₹)", min_value=0.0, value=st.session_state.current.get("fixed_charges"), key="form_fixed")
        customer_charges = r3.number_input("Customer charges (₹)", min_value=0.0, value=st.session_state.current.get("customer_charges"), key="form_customer")
        duty = r4.number_input("Electricity duty / taxes (₹)", min_value=0.0, value=st.session_state.current.get("duty"), key="form_duty")
        r5, r6, r7 = st.columns(3)
        arrears = r5.number_input("Arrears (₹)", min_value=0.0, value=st.session_state.current.get("arrears"), key="form_arrears")
        adjustments = r6.number_input("Adjustments (₹)", min_value=0.0, value=st.session_state.current.get("adjustments"), key="form_adjustments")
        other_charges = r7.number_input("Other charges (₹)", min_value=0.0, value=st.session_state.current.get("other_charges"), key="form_other")
        submitted = st.form_submit_button("Analyse Bill", type="primary")
    if submitted:
        st.session_state.consumer = {"discom": discom, "category": category, "service_number": usc,
                                     "sanctioned_load": load, "gruha_jyothi": jyothi}
        previous_record = st.session_state.previous
        previous_record.update({"amount": prev_amount, "units": prev_units, "days": prev_days,
                                "previous_reading": prev_reading, "current_reading": prev_current_reading})
        st.session_state.previous = previous_record
        current_record = st.session_state.current
        current_record.update({"amount": curr_amount, "units": curr_units, "days": curr_days,
                               "previous_reading": curr_prev_reading, "current_reading": curr_reading,
                               "energy_charges": energy, "fixed_charges": fixed,
                               "customer_charges": customer_charges, "duty": duty,
                               "arrears": arrears, "adjustments": adjustments,
                               "other_charges": other_charges, "bill_date": bill_date or None,
                               "period_start": period_start or None, "period_end": period_end or None})
        st.session_state.current = current_record
        st.session_state.meter_multiplier = multiplier
        st.session_state.analyzed = True
        try:
            record_investigation()
        except ValueError as error:
            st.error(str(error))
    if st.session_state.analyzed:
        render_results()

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

st.sidebar.markdown("---")
st.sidebar.caption("Information support only · Verify charges with your DISCOM")
