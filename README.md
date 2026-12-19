# BillSense AI

BillSense AI is a local Streamlit prototype for Telangana domestic electricity consumers. It compares user-entered bill details, cross-checks meter readings, estimates appliance consumption, explains evidence-based findings, and prepares (but does not submit) a complaint draft.

## Run on Windows

From this project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

The app opens at `http://localhost:8501`. The calculation/test modules can be checked with:

```powershell
python -m unittest discover -s tests -v
```

## Page-by-page structure

- **Dashboard** — overview cards, consumption trend, saved investigation history, report links and a primary investigation action.
- **Investigate Bill** — choose **Manual Entry** or **Photo / OCR Extraction**. Manual entry has no upload controls. OCR mode accepts separate previous and current bills, previews each upload, then shows editable extracted values only after a successful extraction.
- **Tariff Verification** — review category, load, eligibility, effective tariff status, entered bill components, and a calculated-versus-actual comparison only when applicable verified rates exist.
- **Consumption Analysis** — compare previous/current units and daily averages, review monthly records, and see an explicitly labeled three-record moving-average forecast.
- **Appliance Estimator** — add or remove appliances, edit wattage/quantity/hours/days, and view estimated units and contribution charts.
- **Investigation Report** — revisit any locally saved investigation; review prominent findings, meter cross-check, tariff status, evidence availability, next steps, and text/PDF downloads.
- **Complaint Assistant** — enter consumer and complaint details, generate an editable evidence-based draft, and download it. The app does not submit complaints.
- **Help & Support**, **About**, and **Settings** — consumer instructions, limitations and official enquiry links, plus local record management.

Investigation records are saved locally in `data/investigations.sqlite3` so reports can be revisited after restarting the app. Settings can permanently delete saved records. Uploaded documents are used in the active session only; the database stores bill details, analysis results and whether supporting files were supplied, not the uploaded files themselves. The database is excluded from version control.

## Bill extraction

PDF text extraction uses `pdfplumber`. Image OCR uses `pytesseract`, Pillow, and the local Tesseract OCR application. On Windows, install Tesseract separately; the app detects the standard per-user and machine install locations as well as `PATH`. Extraction is best effort; always review and correct extracted values. Scanned PDFs may need to be converted to an image and entered manually if no text layer is available. Manual entry remains available without OCR.

Gemini extraction is optional. When `GEMINI_API_KEY` is set in the environment before launching Streamlit, uploaded PDFs and images are sent to Google's Gemini API for structured extraction. Requests opt out of Interactions API storage (`store=false`); Google still processes the files to provide the extraction. The inline Gemini request limit is 20 MB per file. API failures are shown as extraction errors; they do not silently switch to local extraction. If the key is not set, the existing local PDF/OCR extraction is used. Do not put the API key in source control.

## Tariff configuration

No unverified or current tariff rates are included. `data/tariff_config.json` intentionally contains an empty tariff list. Add a tariff only after checking the applicable official Telangana Electricity Regulatory Commission (TGERC) order. Example structure:

```json
{
  "verified": false,
  "source": "TGERC order reference and URL",
  "tariffs": [
    {
      "name": "Domestic tariff version",
      "verified": false,
      "discom": "TGSPDCL",
      "category": "Domestic",
      "effective_from": "YYYY-MM-DD",
      "effective_to": "YYYY-MM-DD",
      "days_per_month": 30,
      "fixed_charge_per_kw_month": 0,
      "customer_charge_per_month": 0,
      "slabs": [
        {"upto_units": 50, "rate_per_unit": 0},
        {"upto_units": null, "rate_per_unit": 0}
      ]
    }
  ]
}
```

Replace every illustrative zero above with rates and slab limits checked against the referenced order, then explicitly set both `verified` fields to `true`. Restart Streamlit after editing this file. `upto_units` values are cumulative slab boundaries; the final slab should use `null` to cover remaining units. The engine prorates monthly fixed/customer charges by the entered billing days and selects the version whose effective dates cover the bill date. Subsidies are not assumed. Duties, taxes, arrears and adjustments remain separate unless the verified configuration explicitly covers them. A calculated component subtotal is not an official bill.

## Privacy and limitations

The app does not fetch consumer data from DISCOM portals, bypass CAPTCHA, or submit complaints. Demo values are synthetic. Uploaded files are processed in the app session and are not intentionally saved to disk. If Gemini is enabled, uploaded bill files are sent to Google for processing, with API-side interaction storage disabled; review Google's terms and privacy practices before enabling it. Bill and consumer fields in saved reports are stored in the local SQLite database on this device. This prototype provides investigation support, not a determination that a bill is incorrect.

## Hackathon demo sequence

1. Open **Dashboard** and click **Load Demo Data**.
2. Select **Investigate Bill**, review the synthetic ₹1,200/200-unit and ₹2,100/230-unit bills, then click **Start Bill Investigation**.
3. Show the amount-vs-units comparison and the reading cross-check (230 meter-derived units), including the entered arrears/adjustments.
4. Open **Investigation Report** to show findings, missing evidence, the completeness measure, and the complaint draft. Download the text or PDF report.
5. Open **Appliance Estimator** to adjust appliance use, then **Tariff Verification** to explain why an official tariff estimate is withheld until verified rates are configured.
