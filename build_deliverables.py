"""Build the documentation, executed-notebook source and two one-page PDFs."""
from pathlib import Path
import csv
import json
import inspect
from html import escape
import pandas as pd
import nbformat as nbf
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import matplotlib
from pypdf import PdfReader
import analysis

ROOT = Path(__file__).resolve().parent
BLUE, INK, GREY = "#233B50", "#243445", "#607080"


def dictionary():
    # allowed_range describes valid values, not the empirical minimum/maximum.
    rows = [
        ("datetime", "Portal-labelled delivery timestamp; no timezone offset supplied", "datetime", "source hour", "2025-01-01 00:00 to 2025-12-31 23:00", "none allowed", "source dt"),
        ("date", "Calendar date of delivery hour", "date", "day", "2025-01-01 to 2025-12-31", "none allowed", "date(datetime)"),
        ("zone", "Trading zone", "category", "none", "North-South; West", "none allowed", "portal zone_id mapping"),
        ("market", "Selected centralized-trading product", "category", "none", "CT for EPO", "none allowed", "portal market_id=4"),
        ("hour", "Hour label retained from source", "integer", "hour", "0 to 23", "none allowed", "hour(datetime)"),
        ("month", "Calendar month", "integer", "month", "1 to 12", "none allowed", "month(datetime)"),
        ("week_start", "Monday starting the source calendar week", "date", "day", "2024-12-30 to 2025-12-29", "none allowed", "date minus day-of-week"),
        ("day_type", "Calendar weekday/weekend; not a public-holiday classification", "category", "none", "Weekday; Weekend", "none allowed", "Saturday/Sunday vs Monday-Friday"),
        ("time_band", "Prespecified clock-hour band", "category", "none", "Overnight (0-5); Evening (18-21); Other", "none allowed", "source hour; evening is not an observed-peak label"),
        ("demand_mwh", "Demand/quota submitted to this auction segment", "number", "MWh", ">0", "none allowed", "source demand; 1000 kWh equals 1 MWh"),
        ("supply_mwh", "Aggregate offered supply in the auction segment", "number", "MWh", ">=0", "none allowed", "source supply; 1000 kWh equals 1 MWh"),
        ("traded_mwh", "Concluded deal volume", "number", "MWh", "0 to min(demand_mwh,supply_mwh)", "none allowed", "source deal"),
        ("weighted_price_kzt_kwh", "Volume-weighted concluded-deal price", "number", "KZT/kWh", ">=0", "empty cell if source unavailable; none in snapshot", "source weighted-prices price"),
        ("uncovered_mwh", "Demand not covered by concluded deals in this segment", "number", "MWh", "0 to demand_mwh", "none allowed", "max(demand_mwh-traded_mwh,0)"),
        ("uncovered_share", "Primary target: uncovered volume divided by auction demand", "number", "fraction", "0 to 1", "none allowed (demand positive)", "uncovered_mwh/demand_mwh"),
        ("offered_supply_gap_mwh", "Arithmetic component from demand above aggregate offered supply", "number", "MWh", "0 to uncovered_mwh", "none allowed", "max(demand_mwh-supply_mwh,0)"),
        ("matching_gap_mwh", "Additional unmatched volume; not proof of algorithm failure", "number", "MWh", "0 to uncovered_mwh", "none allowed", "uncovered_mwh-offered_supply_gap_mwh"),
        ("unmatched_supply_mwh", "Offered supply not converted to concluded deals", "number", "MWh", "0 to supply_mwh", "none allowed", "max(supply_mwh-traded_mwh,0)"),
        ("supply_cover_ratio", "Offered supply divided by submitted demand", "number", "ratio", ">=0; may exceed 1", "none allowed", "supply_mwh/demand_mwh"),
        ("has_uncovered", "Whether uncovered demand exceeds rounding tolerance", "category", "none", "Yes; No", "none allowed", "uncovered_mwh > 0.000001 MWh"),
    ]
    result = [dict(file="data_clean.csv", column=r[0], meaning=r[1], type=r[2], unit=r[3], allowed_range=r[4], missing_value_code=r[5], origin=r[6]) for r in rows]
    lookup = {r[0]: r for r in rows}
    mapping = {"dt": "datetime", "zone": "zone", "market": "market", "demand": "demand_mwh", "supply": "supply_mwh", "deal": "traded_mwh", "price": "weighted_price_kzt_kwh"}
    for raw, clean in mapping.items():
        r = lookup[clean]
        unit = "thousand kWh" if raw in ["demand", "supply", "deal"] else r[3]
        result.append(dict(file="data_raw.csv", column=raw, meaning=r[1], type=r[2], unit=unit, allowed_range=r[4], missing_value_code=r[5], origin="Untransformed public API field or product/zone label"))
    extras = [
        ("zone_id", "Portal zone identifier", "integer", "none", "1=North-South; 2=West"),
        ("market_id", "Portal trading-product identifier", "integer", "none", "4=CT for EPO"),
        ("volume_unit", "Unit label from portal", "category", "none", "thousand kWh"),
        ("price_unit", "Unit label from portal", "category", "none", "KZT per kWh"),
        ("download_date", "Snapshot access date", "date", "day", "2026-12-13"),
        ("volume_source_file", "Original volume JSON path, linked to source_manifest.csv", "text", "none", "existing sources/raw/*.json path"),
        ("price_source_file", "Original price JSON path, linked to source_manifest.csv", "text", "none", "existing sources/raw/*.json path"),
    ]
    for col, meaning, typ, unit, bounds in extras:
        result.append(dict(file="data_raw.csv", column=col, meaning=meaning, type=typ, unit=unit, allowed_range=bounds, missing_value_code="none allowed", origin="Acquisition metadata"))
    pd.DataFrame(result).to_csv(ROOT / "data_dictionary.csv", index=False)


def add_process():
    # A static SVG diagram is also shown by the README's Mermaid representation.
    boxes = ["Purchase demand", "Generator offers", "Zonal hourly clearing", "Concluded contracts", "Delivery & balancing"]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="145" viewBox="0 0 1000 145">', '<rect width="1000" height="145" fill="white"/>']
    for i, label in enumerate(boxes):
        x = 10 + i*198
        fill, stroke = ("#fff0e7", "#B66A3C") if i == 2 else ("#eef3f6", "#336B87")
        svg.append(f'<rect x="{x}" y="25" width="178" height="60" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        svg.append(f'<text x="{x+89}" y="60" font-family="Arial,sans-serif" font-size="14" text-anchor="middle" fill="#243445">{escape(label)}</text>')
        if i < 4:
            svg.append(f'<path d="M{x+180},55 h15 m-5,-4 l5,4 -5,4" fill="none" stroke="#607080" stroke-width="2"/>')
    svg.append('<text x="495" y="115" text-anchor="middle" font-family="Arial,sans-serif" font-size="13" fill="#9a4b22">Bottleneck under study: demand not matched to eligible offers</text></svg>')
    (ROOT / "figures/process.svg").write_text("\n".join(svg))


def write_readme(tests, annual, quality, sources):
    a, b = tests.iloc[0], tests.iloc[1]
    results = "\n".join(f"| {r.hypothesis}: {r.group_a} minus {r.group_b} | {r.effect_pp:+.2f} pp | [{r.ci95_low_pp:.2f}, {r.ci95_high_pp:.2f}] pp | {r.holm_p:.4g} | {r.decision} |" for r in tests.itertuples())
    source_rows = "\n".join(f"| {s['id']} | [{s['title']}]({s['url']}) | {s['role']} |" for s in sources)
    readme = f'''# KOREM: where hourly electricity auctions leave demand unmatched

Nazarbay Elmira  
230203029  
Group: 03-P

DA Project 2, Task 2. Individual analytical case. Data period: 1 January-31 December 2025. Public-source snapshot: 13 December 2026.

## Business answer

KOREM's centralized electricity-auction data show **{annual.loc['West','uncovered_pct']:.1f}%** of West's submitted demand and **{annual.loc['North-South','uncovered_pct']:.1f}%** of North-South's demand not covered by concluded trades in 2025. These shares describe this auction segment, **not power outages or all national electricity consumption**.

The planned West evening-minus-overnight contrast is **{b.effect_pp:+.2f} percentage points** (Holm-adjusted p={b.holm_p:.4g}). The West-minus-North-South contrast is **{a.effect_pp:+.2f} points**, but H0 is not rejected after accounting for serial dependence (adjusted p={a.holm_p:.3f}). The ordinary paired t-test would overstate the evidence for this geographic difference.

Prioritize an exception review of **West evening hours** before auction clearing: reconcile demand and eligible offers, ask suppliers to confirm usable volume, and escalate unexplained matching gaps jointly with the single buyer and the system operator. Almost all uncovered volume coincides arithmetically with demand above aggregate offered supply ({annual.loc['West','offered_gap_share_of_uncovered_pct']:.3f}% in West). This directs the initial review to offer availability; it does not establish why the offers are insufficient.

This is a choice for a focused time-window pilot, not a claim that West has the greatest total loss. North-South accounts for {annual.loc['North-South','uncovered_mwh']/annual.uncovered_mwh.sum()*100:.1f}% of uncovered MWh in this segment and should remain on the volume-monitoring dashboard. The descriptive hour profile also peaks earlier, around 15:00 source time. That observation motivates an afternoon follow-up; it does not change the prespecified evening test.

## Problem, process and bottleneck

**Problem:** submitted purchase demand is not always converted into contracts in the CT-for-EPO segment. The 2025 snapshot contains {annual.uncovered_mwh.sum()/1000:,.1f} GWh of uncovered demand. Buyers must address this procurement gap through the wider market arrangements. The dataset does not observe their eventual sourcing, financial loss or physical delivery.

**Business question:** in 2025, did West have a higher uncovered-demand share than North-South, and did West evening hours warrant more attention than overnight hours? The formal alternatives are two-sided, so opposite differences are retained.

**Bottleneck:** the zone-specific, hourly matching of purchase demand to available eligible supply at auction clearing. This is an operational constraint in KOREM's B2B market process, not an allegation of software malfunction.

```mermaid
flowchart LR
  A[Buyer submits hourly demand] --> C[Zonal hourly auction clearing]
  B[Generators submit offers] --> C
  C --> D[Concluded contracts]
  C --> E[Uncovered demand: investigate]
  D --> F[Delivery and balancing]
  style C fill:#fff0e7,stroke:#B66A3C,stroke-width:3px
```

Four diagnostic branches guide the investigation:

1. **Available quantity:** generation availability and transfer access restrict the pool of supply in a zone. Public system evidence motivates examining geography first.
2. **Timing:** the demand profile and available offers do not align across hours. Pair B tests a prespecified evening/overnight comparison.
3. **Matchability:** prices, eligibility or network constraints prevent all aggregate offered volume from matching demand. These require bid-level reason codes to distinguish.
4. **Measurement:** provisional, missing or inconsistent records could create apparent gaps. Completeness and cross-endpoint reconciliation address this branch for this snapshot.

These are diagnostic categories. The physical and commercial mechanisms may interact and are not causally identified by the aggregate dataset.

## Evidence and scope

The primary evidence of the clearing gap is the operator's own hourly data (S1). S2 and S3 establish system scarcity and balancing pressure. S5 independently describes the separation of trading zones and constrained competition. S4 confirms the official provenance and coverage of the portal. Contextual sources do not prove the cause of any particular unmatched auction.

| ID | Public source | What it supports and its limits |
|---|---|---|
{source_rows}

All sources accessed 13 December 2026. Exact data URLs, download timestamps and SHA-256 checksums are in [source_manifest.csv](source_manifest.csv). None of these sources or this company case is taken from the brief's worked examples.

## Data and cleaning

- **{quality['clean_rows']:,} real zone-hour observations; {quality['clean_columns']} clean columns.** No synthetic records and no Kaggle data.
- Two zones, all 8,760 hours of 2025 per zone, `torgNameId=4` (CT for energy-producing organizations). Miner auctions, capacity auctions, other procurement channels and the balancing market are outside scope.
- `data_raw.csv` is a lossless tidy assembly of public volume and price endpoints with acquisition metadata. The original JSON response bytes remain in `sources/raw/`.
- Source volumes are in thousand kWh, numerically equivalent to MWh. Prices remain KZT/kWh.
- Parse dates/numbers, verify the unique zone-hour key, normalize field names and units, derive time bands and target metrics, and sort deterministically. No intentional dirt was added.
- Found zero duplicate rows, zero missing input values and no negative inputs or impossible deal bounds. No rows were removed and no values imputed. Valid extreme observations remain; Tukey flags are recorded in `results/quality_report.json`.
- Validate 14 source controls: annual totals, maximum daily differences and the independently returned uncovered-demand hour profiles. These are internal consistency checks across the same operator, not independent external verification.
- Every raw and clean column has a meaning, type, unit, range, missing-value code and origin in [data_dictionary.csv](data_dictionary.csv).

**Target:** `uncovered_share = (demand_mwh - traded_mwh) / demand_mwh`. Aggregate shares use sums of volumes, not the unweighted mean of hourly percentages. The two inferred contrasts use equally weighted complete-week shares. Full-year descriptive shares and mean weekly shares therefore need not be identical.

**Arithmetic diagnostic:** uncovered volume equals `max(demand - supply, 0)` plus the remaining unmatched volume. This separates a quantity shortfall in aggregate offers from an additional matching gap. It does not identify a physical cause or justify treating the residual as an operator error.

## Two planned H0/H1 pairs

The [analysis plan](analysis_plan.json) was written after source/schema feasibility checks and before the full-year comparative analysis. It is not an externally registered preregistration.

**Pair A: geographic constraint.** H0_A: the mean weekly uncovered-demand share is equal in West and North-South. H1_A: it differs. The prior expectation was West higher.

**Pair B: time mismatch in West.** H0_B: the mean weekly uncovered-demand share is equal in evening hours 18-21 and overnight hours 00-05. H1_B: it differs. The prior expectation was evening higher. These clock windows were fixed before testing; evening is not retrospectively relabelled as the empirical demand peak.

**Method:** create one paired difference per full Monday-Sunday week. There are {quality['inference_sample']['complete_weeks']} pairs, covering 6 January-28 December 2025. The 384 zone-hours in the two partial boundary weeks remain in descriptive results but are excluded from both tests. This avoids pretending that thousands of adjacent hours are independent.

The classroom comparison is an ordinary paired t-test (equivalently, a one-sample t-test on differences). Primary inference uses the same mean contrast with Newey-West HAC standard errors, Bartlett weights, four weekly lags, a small-sample correction and a t reference with 50 degrees of freedom. Holm adjustment controls the two-test family at 5%. The 95% intervals are marginal, not simultaneous. Lags 2 and 8 are reported for both tests as prespecified sensitivity checks.

| Comparison | Mean difference | 95% HAC interval | Holm-adjusted p | Decision at 5% |
|---|---:|---:|---:|---|
{results}

Full t statistics, conventional p-values, sample sizes and lag-one correlations are in [hypothesis_tests.csv](results/hypothesis_tests.csv). [Sensitivity results](results/sensitivity.csv) show the effect of alternative HAC lag choices. The annual data are a census of the selected portal segment; inferential statements refer to a repeatable weekly process and depend on time-series assumptions, not to uncertainty about the observed arithmetic totals.

![Monthly and hourly descriptive profiles](figures/monthly_hourly.png)

![Planned effects with uncertainty](figures/hypothesis_effects.png)

## Advice using the five constraint-management steps

1. **Identify:** use uncovered volume and share to locate zone-hour clearing exceptions. Validate their business status with KOREM, the single buyer and KEGOC.
2. **Exploit:** prioritize the supported West evening window, reconcile eligible offers and demand before gate closure, and collect supplier-availability confirmations and explicit reason codes for unfilled demand. This uses existing trading information.
3. **Subordinate:** align buyer submissions, offer updates and the exception-review schedule with the constrained zone-hour windows. Do not assume supply in another zone is physically transferable.
4. **Elevate:** if the gap is confirmed to be physical, evaluate additional available supply or network measures with the responsible operators. This dataset cannot quantify their capital return or claim a fix has worked.
5. **Repeat:** after improvement, monitor whether the next constraint is quantity, commercial matchability or another stage.

**Proposed pilot, not an implemented intervention:** run a four-week exception-review pilot and record eligible supply, rejected-bid reasons, clearing outcomes and alternative sourcing costs. Compare with a prespecified control/time window while accounting for demand and outages. Primary pilot KPI: uncovered MWh and share in the affected segment; guardrails: procurement price, rule compliance and downstream balancing cost. Collect a baseline first; no savings figure is invented.

## Bias, limitations and responsible interpretation

The dataset covers only the CT-for-EPO auction segment in 2025 and aggregates all participants within each zone-hour. It omits direct/priority purchases, miner auctions, subsequent balancing trades, bid-level constraints, plant outages and actual customer interruptions. The observed gap can therefore overstate unmet final electricity needs and cannot measure company losses. Aggregation can hide buyer- or supplier-specific constraints. The portal may revise historical records; saved JSON and hashes preserve this snapshot. Timestamps have no offset, so clock-hour comparisons use the portal's labels without a timezone conversion. One year and 51 correlated weekly pairs limit generalization, and HAC cannot remove all seasonal or structural confounding. A non-rejection is not proof of equality; a rejection is not proof of causation.

## Files and reproduction

| File | Purpose |
|---|---|
| [memo.pdf](memo.pdf) | One-page manager memo |
| [data_note.pdf](data_note.pdf) | One-page data provenance and limitations |
| [analysis.ipynb](analysis.ipynb) | Executed analysis with explanations, outputs and charts |
| [analysis.py](analysis.py) | Reproducible cleaning, validation, tests and figures |
| [data_raw.csv](data_raw.csv), [data_clean.csv](data_clean.csv) | Raw and clean datasets |
| [data_dictionary.csv](data_dictionary.csv) | Dictionary for every raw/clean column |
| [source_manifest.csv](source_manifest.csv), [sources/evidence.json](sources/evidence.json) | File provenance and case evidence |
| [analysis_plan.json](analysis_plan.json) | Fixed hypotheses and method choices |
| `results/`, `figures/`, `sources/raw/` | Detailed results, visualizations and original responses |

Use Python 3.12 or later. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python analysis.py
python build_deliverables.py
```

Alternatively open `analysis.ipynb` and run all cells using the environment above. The notebook reproduces the core analysis from the saved raw CSV and JSON files without network access. `download_data.py` is optional and refreshes the original snapshot from the public portal; it can change historical values. The report-building step recreates a notebook without cached outputs, so execute that notebook if rebuilding for submission.

Method references: [SciPy paired-difference t-test](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_1samp.html) and [statsmodels HAC covariance](https://www.statsmodels.org/stable/generated/statsmodels.regression.linear_model.RegressionResults.get_robustcov_results.html).
'''
    (ROOT / "README.md").write_text(readme, encoding="utf-8")


def make_notebook():
    nb = nbf.v4.new_notebook()
    md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
    nb.cells = [
        md("# KOREM: hourly auction clearing gaps in 2025\n\n**Nazarbay Elmira**  \n230203029  \nGroup: 03-P\n\n**DA Project 2, Task 2.** Read `README.md` for the process map, public case evidence and business recommendations. This notebook reproduces all transformations and both prespecified tests from the saved public-source snapshot. No synthetic data are used."),
        md("## 1. Question and plan\n\n**Problem:** submitted demand sometimes remains unmatched at zonal auction clearing. **Target:** uncovered volume / submitted demand. **Pair A:** H0: equal mean weekly shares in West and North-South; H1: different. **Pair B:** H0: equal mean weekly shares in West at 18-21 and 00-05; H1: different. Both alternatives are two-sided. The original expectations and all method choices are recorded in `analysis_plan.json`.\n\nThese are procurement outcomes in one auction segment, not outage data. The source has 17,520 zone-hours, but the inferential unit is a complete calendar week."),
        code("from pathlib import Path\nimport json, hashlib\nimport numpy as np\nimport pandas as pd\nfrom scipy import stats\nimport statsmodels.api as sm\nfrom statsmodels.stats.multitest import multipletests\nimport matplotlib.pyplot as plt\nfrom IPython.display import display, Image, Markdown\nROOT = Path.cwd()\nassert (ROOT / 'data_raw.csv').exists(), 'Run from the repository root'\nTOL = 1e-6\nCOLORS = {'North-South': '#336B87', 'West': '#B66A3C'}\n(ROOT / 'results').mkdir(exist_ok=True)\n(ROOT / 'figures').mkdir(exist_ok=True)\nplan = json.loads((ROOT / 'analysis_plan.json').read_text())\ndisplay(pd.DataFrame(plan['hypotheses'])[['id','null','alternative','comparison']])"),
        md("## 2. Raw data and provenance\n\nThe raw CSV joins original volume and price JSON on the source timestamp within each zone. Source numbers are unchanged. Every original response has a source URL, download timestamp and SHA-256 hash. Volumes labelled thousand kWh equal MWh numerically. API timestamps have no offset and are interpreted as source-labelled hours."),
        code("raw = pd.read_csv(ROOT / 'data_raw.csv')\nprint('Raw shape:', raw.shape)\ndisplay(raw.head())\ndisplay(pd.read_csv(ROOT / 'source_manifest.csv')[['file','url','records']])"),
        md("## 3. Cleaning and validity checks\n\nParse dates and numeric types, enforce unique keys and a complete hourly grid, validate bounds, and derive the documented target and time bands. No missing input values were found. No observations were imputed or removed. Valid extremes are retained rather than deleted automatically. The full dictionary is in `data_dictionary.csv`."),
        code(inspect.getsource(analysis.clean_data)),
        code("df, audit = clean_data()\nprint(json.dumps(audit, indent=2))\ndisplay(df.head())"),
        md("## 4. Reconcile with the source\n\nCheck downloaded-file hashes and compare recomputed annual, daily and hour-profile values with the portal's separate summary endpoints. These checks verify internal consistency, not external ground truth."),
        code(inspect.getsource(analysis.reconcile_sources)),
        code("reconciliation = reconcile_sources(df)\ndisplay(reconciliation)"),
        md("## 5. Descriptive results\n\nAlways aggregate shares as a ratio of summed volumes. The quantity/matching decomposition is arithmetic; its second component is not evidence of software failure. Full-year descriptive totals include boundary weeks."),
        code(inspect.getsource(analysis.summarize)),
        code("annual, monthly, hourly, bands = summarize(df)\ndisplay(annual.round(3))\ndisplay(bands.round(3))"),
        md("## 6. Two planned statistical tests\n\nUse paired full-week shares, excluding the two incomplete boundary weeks from inference only. First show ordinary paired t-tests. Primary decisions use an intercept-only regression on the paired differences with Newey-West HAC standard errors (4 lags, Bartlett weights, small-sample correction, t reference). Apply Holm correction across the two primary p-values, with alpha=0.05. Report 95% marginal intervals and lag-2/lag-8 sensitivity for both tests.\n\nThis one-year series is not a randomized sample. Inference concerns a repeatable weekly process under time-series assumptions; seasonal and structural confounding remain."),
        code(inspect.getsource(analysis.run_tests)),
        code("tests, sensitivity, pairs, sample_info = run_tests(df)\nprint(json.dumps(sample_info, indent=2))\ndisplay(tests.round(5))\ndisplay(sensitivity.round(5))\ndisplay(pairs.head())"),
        md("## 7. Visualize the observed patterns\n\nMonthly and clock-hour plots are descriptive, not additional hypothesis searches. Confidence intervals refer to mean paired weekly differences."),
        code(inspect.getsource(analysis.make_figures)),
        code("make_figures(annual, monthly, hourly, tests)\nfor filename in ['monthly_hourly.png','hypothesis_effects.png','gap_decomposition.png']:\n    display(Image(filename=str(ROOT / 'figures' / filename)))"),
        md("## 8. Interpretation and next decision\n\nFor each pair, retain the calculated decision even if it disagrees with the original expectation. A non-rejection does not prove equality and statistical significance does not prove a physical cause. Prioritize an exception review at the clearing stage, obtain supplier availability and bid-rejection reasons, and propose a future controlled pilot rather than claiming an intervention occurred. See `memo.pdf` for the manager-facing answer."),
        code("for row in tests.itertuples():\n    print(f'{row.hypothesis}: {row.group_a} minus {row.group_b}: {row.effect_pp:+.2f} pp; 95% HAC CI [{row.ci95_low_pp:.2f}, {row.ci95_high_pp:.2f}]; adjusted p={row.holm_p:.4g}; {row.decision}.')\naudit['inference_sample'] = sample_info\naudit['source_checks'] = len(reconciliation)\n(ROOT / 'results' / 'quality_report.json').write_text(json.dumps(audit, indent=2))"),
        md("## Bias and limitations\n\nOnly CT-for-EPO in 2025 is observed. Direct/priority purchases, miner auctions, balancing trades, individual bids, outages and customer interruptions are missing. Therefore a clearing gap can overstate unmet final demand and cannot quantify company losses. Zonal aggregation hides participant differences, historical records may be revised, clock labels lack an offset, and 51 correlated weeks provide limited evidence for other years. Original JSON snapshots and checksums preserve provenance. No personal data are included.")
    ]
    nb.metadata = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}, "language_info": {"name": "python", "version": "3.12"}}
    nbf.write(nb, ROOT / "analysis.ipynb")


def make_pdfs(tests, annual, quality, sources):
    font_dir = Path(matplotlib.get_data_path()) / "fonts/ttf"
    pdfmetrics.registerFont(TTFont("DejaVu", str(font_dir / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(font_dir / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold")
    styles = {
        "title": ParagraphStyle("title", fontName="DejaVu-Bold", fontSize=18, leading=22, textColor=colors.HexColor(BLUE), spaceAfter=8),
        "sub": ParagraphStyle("sub", fontName="DejaVu", fontSize=8, leading=11, textColor=colors.HexColor(GREY), spaceAfter=9),
        "body": ParagraphStyle("body", fontName="DejaVu", fontSize=9, leading=12.3, textColor=colors.HexColor(INK), spaceAfter=6),
        "small": ParagraphStyle("small", fontName="DejaVu", fontSize=7.5, leading=10, textColor=colors.HexColor(GREY), spaceAfter=4),
        "table": ParagraphStyle("table", fontName="DejaVu", fontSize=8, leading=10.4, textColor=colors.HexColor(INK)),
        "head": ParagraphStyle("head", fontName="DejaVu-Bold", fontSize=8, leading=10.4, textColor=colors.white),
    }
    def p(text, style="body"):
        return Paragraph(text, styles[style])
    def table(rows, widths, header=True):
        data = [[p(str(v), "head" if i == 0 and header else "table") for v in row] for i, row in enumerate(rows)]
        t = Table(data, colWidths=widths, hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0,0),(-1,0), colors.HexColor(BLUE)), ("VALIGN",(0,0),(-1,-1),"TOP"), ("LEFTPADDING",(0,0),(-1,-1),6), ("RIGHTPADDING",(0,0),(-1,-1),6), ("TOPPADDING",(0,0),(-1,-1),6), ("BOTTOMPADDING",(0,0),(-1,-1),6), ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F0F4F6")]), ("LINEBELOW",(0,-1),(-1,-1),0.5,colors.HexColor("#D7DFE6"))]))
        return t
    def footer(canvas, doc):
        canvas.setStrokeColor(colors.HexColor("#D7DFE6")); canvas.line(36, 29, A4[0]-36, 29)
        canvas.setFont("DejaVu",7); canvas.setFillColor(colors.HexColor(GREY))
        canvas.drawString(36,18,"DA Project 2 Task 2 | KOREM | Public data snapshot: 13 December 2026")
        canvas.drawRightString(A4[0]-36,18,str(doc.page))
    def build(name, story):
        doc=SimpleDocTemplate(str(ROOT/name), pagesize=A4, leftMargin=36, rightMargin=36, topMargin=31, bottomMargin=39)
        doc.build(story,onFirstPage=footer,onLaterPages=footer)
        count=len(PdfReader(ROOT/name).pages)
        assert count==1, f"{name}: expected one page, got {count}"
    a,b=tests.iloc[0],tests.iloc[1]
    result_rows=[["Pair / contrast", "Effect and 95% CI", "Adjusted p / decision"]]
    for r in tests.itertuples():
        label="A: West - North-South" if r.hypothesis=="A" else "B: West evening - overnight"
        result_rows.append([label, f"{r.effect_pp:+.2f} pp [{r.ci95_low_pp:.2f}, {r.ci95_high_pp:.2f}]", f"{r.holm_p:.4g}<br/>{r.decision}"])
    story=[p("Where electricity auctions<br/>leave demand unmatched", "title"), p("KOREM JSC | Manager memo | CT for EPO | January-December 2025", "sub"), p("<b>Nazarbay Elmira</b><br/>230203029<br/>Group: 03-P", "sub")]
    story += [
        p(f"<b>1. Problem.</b> In 2025, concluded deals covered {100-annual.loc['West','uncovered_pct']:.1f}% of submitted West demand and {100-annual.loc['North-South','uncovered_pct']:.1f}% in North-South. Uncovered volume totalled {annual.uncovered_mwh.sum()/1000:,.1f} GWh in this auction segment. These figures do not measure electricity outages. [S1]"),
        p("<b>2. Bottleneck.</b> Hourly demand must match eligible supply within its trading zone at auction clearing. Public evidence identifies separate western network access, system scarcity and balancing pressure. The observed gap establishes the point to investigate; aggregate data do not establish its physical cause. [S2, S3, S5]"),
        p("<b>3. H1 alternatives.</b> A: mean weekly uncovered shares differ between West and North-South. B: in West, mean weekly shares differ between evening (18-21) and overnight (00-05). Prior expectations were West and evening higher."),
        p("<b>4. H0 nulls.</b> A: equal mean weekly shares across the two zones. B: equal mean weekly shares across the two West time bands. Both comparisons and clock windows were fixed before full-year testing."),
        p("<b>5. Results.</b> 51 paired full weeks; HAC standard errors with four weekly lags; Holm correction across two tests at 5%. Intervals are marginal 95% intervals. Full-year descriptive shares differ from averages of weekly shares."),
        table(result_rows,[172,178,173]), Spacer(1,7),
        Image(str(ROOT/"figures/hypothesis_effects.png"),width=490,height=161),
        p("<b>6. Advice.</b> Pilot an offer-availability review in West evening hours, collecting supplier confirmations and rejection reasons. Over 99.99% of West's uncovered volume coincides with demand exceeding aggregate offers. Track uncovered MWh/share and procurement/balancing costs. Keep North-South on volume monitoring (84% of uncovered MWh); the descriptive afternoon peak warrants a separate follow-up. No pilot effect is claimed."),
        p("<b>Limits.</b> One auction segment and one year; no bid-level reasons, final sourcing, outages or counterfactual. Non-rejection does not prove equality; association does not prove causation.","small"),
        p('<b>Sources.</b> <link href="https://portal.korem.kz/" color="#336B87">S1 KOREM data</link>; <link href="https://www.kegoc.kz/ru/press-center/press-releases/165502/" color="#336B87">S2 KEGOC system review</link>; <link href="https://www.kegoc.kz/ru/press-center/press-releases/164829/" color="#336B87">S3 KEGOC balancing pressure</link>; <link href="https://www.gov.kz/org/zk/documents/details/886590?lang=ru" color="#336B87">S5 Competition Agency</link>. Exact file URLs and access dates: source_manifest.csv.','small')
    ]
    build("memo.pdf",story)
    note=[p("Data provenance and limits", "title"), p("KOREM JSC | Data note | 17,520 real zone-hour observations | 20 clean columns", "sub"), p("<b>Nazarbay Elmira</b><br/>230203029<br/>Group: 03-P", "sub")]
    note += [
        p("<b>Scope and acquisition.</b> Official KOREM portal, CT for EPO (market ID 4), North-South (zone 1) and West (zone 2), all 8,760 hours per zone in 2025. Downloaded 13 December 2026. Hourly volume and weighted-price endpoints are joined one-to-one by zone and source timestamp. No synthetic data or Kaggle data are used. [S1, S4]"),
        p("<b>Traceability.</b> data_raw.csv preserves source values plus provenance fields. Ten original JSON responses remain in sources/raw/. source_manifest.csv records the exact URL, timestamp, record count and SHA-256 for every response. download_data.py refreshes the snapshot; analysis.py and analysis.ipynb reproduce the saved analysis offline."),
        table([["Field group", "Meaning and units"], ["Observed measures", "Demand/quota, offered supply and concluded deals (MWh); volume-weighted deal price (KZT/kWh). Source thousand kWh equals MWh."], ["Time and categories", "Source timestamp, date, hour, month, week start, zone, market, weekday/weekend and fixed clock band."], ["Target and diagnostics", "Uncovered MWh and fraction, aggregate offered-supply gap, residual matching gap, unmatched supply, supply/demand ratio and a gap flag."]],[125,398]), Spacer(1,7),
        p("<b>Dictionary.</b> data_dictionary.csv defines every column in both CSV files: name, meaning, type, unit, allowed range, missing-value code and derivation. The primary target is (demand - traded volume) / demand. Aggregated shares divide summed uncovered MWh by summed demand."),
        p("<b>Cleaning.</b> Parse date/numeric types, enforce the zone-hour key, normalize names and units, derive documented fields and sort. Found zero duplicates, zero missing inputs, no negative inputs and no deals exceeding demand or supply. No rows removed or imputed. Valid extreme values remain, with outlier flags documented. Empty prices would remain missing; none occur in this snapshot."),
        p("<b>Verification.</b> Both full hourly grids are present. Recomputed annual totals, daily totals and uncovered-demand hour profiles agree with separate portal endpoints (14 checks). Hashes verify the saved raw responses. These are consistency checks from one publisher, not independent ground truth."),
        p("<b>Inference sample.</b> 51 complete paired weeks (6 January-28 December). The 384 zone-hours in partial boundary weeks remain in descriptive totals. Two planned comparisons use HAC uncertainty and Holm adjustment. Raw hours are not treated as independent observations."),
        p("<b>Bias and missing coverage.</b> This segment omits direct/priority purchases, miner auctions, balancing trades, individual bids, plant outages and customer interruptions. A clearing gap can overstate unmet final electricity needs. Zonal aggregation hides participant differences. Historical values can be revised; saved originals preserve this snapshot. Timestamps have no offset, so the analysis uses source clock labels. One year limits generalization and leaves seasonal/structural confounding."),
        p("<b>Use limits and privacy.</b> Use for screening procurement exceptions and planning data collection. Do not infer blackouts, individual company losses, causality, investment returns or a proven intervention effect. No person-level data, names, telephone numbers, IINs or addresses are present."),
        p('<b>Public references.</b> <link href="https://portal.korem.kz/" color="#336B87">S1 KOREM portal</link>; <link href="https://www.kegoc.kz/ru/press-center/press-releases/165502/" color="#336B87">S2 system constraints</link>; <link href="https://www.kegoc.kz/ru/press-center/press-releases/164829/" color="#336B87">S3 balancing pressure</link>; <link href="https://www.korem.kz/ru/news/novosti/6177" color="#336B87">S4 portal provenance</link>; <link href="https://www.gov.kz/org/zk/documents/details/886590?lang=ru" color="#336B87">S5 zonal market context</link>. All accessed 13 December 2026. Capacity-market evidence in S5 is context, not the energy dataset.','small')
    ]
    build("data_note.pdf",note)


def main():
    tests=pd.read_csv(ROOT/"results/hypothesis_tests.csv")
    annual=pd.read_csv(ROOT/"results/annual_summary.csv",index_col="zone")
    quality=json.loads((ROOT/"results/quality_report.json").read_text())
    sources=json.loads((ROOT/"sources/evidence.json").read_text())
    dictionary(); add_process(); write_readme(tests,annual,quality,sources); make_notebook(); make_pdfs(tests,annual,quality,sources)
    print("Built dictionary, process diagram, README, notebook source and two one-page PDFs.")


if __name__=="__main__":
    main()
