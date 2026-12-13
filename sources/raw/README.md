# KOREM: where hourly electricity auctions leave demand unmatched

Nazarbay Elmira  
230203029  
Group: 03-P

DA Project 2, Task 2. Individual analytical case. Data period: 1 January-31 December 2025. Public-source snapshot: 13 December 2026.

## Business answer

KOREM's centralized electricity-auction data show **12.1%** of West's submitted demand and **8.4%** of North-South's demand not covered by concluded trades in 2025. These shares describe this auction segment, **not power outages or all national electricity consumption**.

The planned West evening-minus-overnight contrast is **+5.34 percentage points** (Holm-adjusted p=0.0001239). The West-minus-North-South contrast is **+2.85 points**, but H0 is not rejected after accounting for serial dependence (adjusted p=0.235). The ordinary paired t-test would overstate the evidence for this geographic difference.

Prioritize an exception review of **West evening hours** before auction clearing: reconcile demand and eligible offers, ask suppliers to confirm usable volume, and escalate unexplained matching gaps jointly with the single buyer and the system operator. Almost all uncovered volume coincides arithmetically with demand above aggregate offered supply (99.993% in West). This directs the initial review to offer availability; it does not establish why the offers are insufficient.

This is a choice for a focused time-window pilot, not a claim that West has the greatest total loss. North-South accounts for 84.0% of uncovered MWh in this segment and should remain on the volume-monitoring dashboard. The descriptive hour profile also peaks earlier, around 15:00 source time. That observation motivates an afternoon follow-up; it does not change the prespecified evening test.

## Problem, process and bottleneck

**Problem:** submitted purchase demand is not always converted into contracts in the CT-for-EPO segment. The 2025 snapshot contains 3,147.9 GWh of uncovered demand. Buyers must address this procurement gap through the wider market arrangements. The dataset does not observe their eventual sourcing, financial loss or physical delivery.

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
| S1 | [KOREM information portal](https://portal.korem.kz/) | Primary data: hourly demand, supply and deals for CT for EPO, 2025. Uncovered demand is validated against the portal endpoint. |
| S2 | [KEGOC: 2024 results and 2025 priorities](https://www.kegoc.kz/ru/press-center/press-releases/165502/) | System-operator context: demand/generation gap, import support and planned West interconnection. Does not measure auction gaps. |
| S3 | [KEGOC: operating results for nine months of 2024](https://www.kegoc.kz/ru/press-center/press-releases/164829/) | System-operator context: outages/repairs and balancing imports create operational and cost pressure. Does not establish KOREM-specific causality. |
| S4 | [KOREM: launch of the public analytical portal, 3 August 2026](https://www.korem.kz/ru/news/novosti/6177) | Confirms the official source, hourly data and historical centralized-trading coverage from July 2023. |
| S5 | [Competition Agency: electricity capacity market review, June 2025](https://www.gov.kz/org/zk/documents/details/886590?lang=ru) | Institutional context on zonal market boundaries, transfer constraints and concentration. Capacity market evidence, not the energy-auction dataset. |

All sources accessed 13 December 2026. Exact data URLs, download timestamps and SHA-256 checksums are in [source_manifest.csv](source_manifest.csv). None of these sources or this company case is taken from the brief's worked examples.

## Data and cleaning

- **17,520 real zone-hour observations; 20 clean columns.** No synthetic records and no Kaggle data.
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

**Method:** create one paired difference per full Monday-Sunday week. There are 51 pairs, covering 6 January-28 December 2025. The 384 zone-hours in the two partial boundary weeks remain in descriptive results but are excluded from both tests. This avoids pretending that thousands of adjacent hours are independent.

The classroom comparison is an ordinary paired t-test (equivalently, a one-sample t-test on differences). Primary inference uses the same mean contrast with Newey-West HAC standard errors, Bartlett weights, four weekly lags, a small-sample correction and a t reference with 50 degrees of freedom. Holm adjustment controls the two-test family at 5%. The 95% intervals are marginal, not simultaneous. Lags 2 and 8 are reported for both tests as prespecified sensitivity checks.

| Comparison | Mean difference | 95% HAC interval | Holm-adjusted p | Decision at 5% |
|---|---:|---:|---:|---|
| A: West minus North-South | +2.85 pp | [-1.91, 7.61] pp | 0.2346 | H0 not rejected |
| B: West evening 18-21 minus West overnight 00-05 | +5.34 pp | [2.89, 7.80] pp | 0.0001239 | H0 rejected |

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
