"""Reproduce cleaning, validation, two planned tests and figures from the snapshot."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
TOL = 1e-6
COLORS = {"North-South": "#336B87", "West": "#B66A3C"}


def clean_data(root=ROOT):
    raw = pd.read_csv(root / "data_raw.csv")
    before = len(raw)
    raw = raw.drop_duplicates().copy()
    raw["dt"] = pd.to_datetime(raw["dt"], errors="raise")
    assert not raw.duplicated(["zone_id", "dt"]).any(), "Conflicting zone-hour records"
    for c in ["demand", "supply", "deal", "price"]:
        raw[c] = pd.to_numeric(raw[c], errors="raise")
    assert not raw[["demand", "supply", "deal"]].isna().any().any()
    assert (raw[["demand", "supply", "deal"]] >= 0).all().all()
    assert (raw["price"].dropna() >= 0).all()
    assert (raw["demand"] > 0).all(), "Undefined shares need explicit handling"
    assert (raw["deal"] <= raw["demand"] + TOL).all()
    assert (raw["deal"] <= raw["supply"] + TOL).all()
    assert set(raw["zone_id"]) == {1, 2} and set(raw["market_id"]) == {4}
    assert set(raw["volume_unit"]) == {"thousand kWh"}
    assert set(raw["price_unit"]) == {"KZT per kWh"}
    expected = pd.date_range("2025-01-01", "2025-12-31 23:00", freq="h")
    for _, g in raw.groupby("zone_id"):
        assert pd.DatetimeIndex(g["dt"].sort_values()).equals(expected)
    df = raw.rename(columns={"dt": "datetime", "demand": "demand_mwh", "supply": "supply_mwh", "deal": "traded_mwh", "price": "weighted_price_kzt_kwh"})
    df["date"] = df["datetime"].dt.normalize()
    df["hour"] = df["datetime"].dt.hour
    df["month"] = df["datetime"].dt.month
    df["week_start"] = df["date"] - pd.to_timedelta(df["datetime"].dt.day_of_week, unit="D")
    df["day_type"] = np.where(df["datetime"].dt.day_of_week >= 5, "Weekend", "Weekday")
    df["time_band"] = np.select([df["hour"].between(0, 5), df["hour"].between(18, 21)], ["Overnight", "Evening"], default="Other")
    df["uncovered_mwh"] = (df["demand_mwh"] - df["traded_mwh"]).clip(lower=0)
    df["uncovered_share"] = df["uncovered_mwh"] / df["demand_mwh"]
    df["offered_supply_gap_mwh"] = (df["demand_mwh"] - df["supply_mwh"]).clip(lower=0)
    df["matching_gap_mwh"] = (df["uncovered_mwh"] - df["offered_supply_gap_mwh"]).clip(lower=0)
    df["unmatched_supply_mwh"] = (df["supply_mwh"] - df["traded_mwh"]).clip(lower=0)
    df["supply_cover_ratio"] = df["supply_mwh"] / df["demand_mwh"]
    df["has_uncovered"] = np.where(df["uncovered_mwh"] > TOL, "Yes", "No")
    cols = ["datetime", "date", "zone", "market", "hour", "month", "week_start", "day_type", "time_band", "demand_mwh", "supply_mwh", "traded_mwh", "weighted_price_kzt_kwh", "uncovered_mwh", "uncovered_share", "offered_supply_gap_mwh", "matching_gap_mwh", "unmatched_supply_mwh", "supply_cover_ratio", "has_uncovered"]
    df = df[cols].sort_values(["datetime", "zone"]).reset_index(drop=True)
    assert len(df) >= 1000 and len(df.columns) >= 10
    assert not df.duplicated().any()
    assert df["uncovered_share"].between(0, 1).all()
    assert np.allclose(df["uncovered_mwh"], df["offered_supply_gap_mwh"] + df["matching_gap_mwh"], atol=TOL)
    # Large, valid values are retained. Tukey flags are diagnostic, not deletion rules.
    flagged = {}
    for zone, g in df.groupby("zone"):
        flagged[zone] = {}
        for c in ["demand_mwh", "supply_mwh", "traded_mwh", "weighted_price_kzt_kwh"]:
            q1, q3 = g[c].quantile([0.25, 0.75]); iqr = q3 - q1
            flagged[zone][c] = int(((g[c] < q1 - 1.5 * iqr) | (g[c] > q3 + 1.5 * iqr)).sum())
    audit = {"raw_rows": before, "exact_duplicates_removed": before - len(raw), "clean_rows": len(df), "clean_columns": len(df.columns), "missing_by_column": df.isna().sum().astype(int).to_dict(), "outlier_flags_retained": flagged, "grid": "8760 source hours in each of two zones; no missing zone-hours", "units": "1 thousand kWh = 1 MWh, so volumes keep the original numeric values", "personal_data": "No person-level records or identifiers are present"}
    df.to_csv(root / "data_clean.csv", index=False, float_format="%.12g", date_format="%Y-%m-%d %H:%M:%S")
    return df, audit


def reconcile_sources(df, root=ROOT):
    rows = []
    for _, m in pd.read_csv(root / "source_manifest.csv").iterrows():
        assert hashlib.sha256((root / m["file"]).read_bytes()).hexdigest() == m["sha256"]
    for zid, zone in [(1, "North-South"), (2, "West")]:
        g = df[df["zone"] == zone]
        control = json.loads((root / f"sources/raw/zone{zid}_annual_control_2025.json").read_text())
        for old, new in [("demand", "demand_mwh"), ("supply", "supply_mwh"), ("deal", "traded_mwh")]:
            calculated = float(g[new].sum()); expected = float(control[old])
            assert abs(calculated - expected) < 1e-5
            rows.append(dict(zone=zone, check=f"Annual {old}", calculated=calculated, source=expected, absolute_difference=abs(calculated - expected)))
        daily = pd.DataFrame(json.loads((root / f"sources/raw/zone{zid}_daily_control_2025.json").read_text()))
        daily["date"] = pd.to_datetime(daily["dt"])
        ours = g.groupby("date")[["demand_mwh", "supply_mwh", "traded_mwh"]].sum()
        joined = ours.join(daily.set_index("date")[["demand", "supply", "deal"]], how="outer", validate="one_to_one")
        assert len(joined) == 365 and not joined.isna().any().any()
        for old, new in [("demand", "demand_mwh"), ("supply", "supply_mwh"), ("deal", "traded_mwh")]:
            delta = float((joined[old] - joined[new]).abs().max())
            assert delta < TOL
            rows.append(dict(zone=zone, check=f"Maximum daily {old} difference", calculated=delta, source=0, absolute_difference=delta))
        profile = pd.DataFrame(json.loads((root / f"sources/raw/zone{zid}_hour_profile_control_2025.json").read_text()))
        profile["hour"] = profile["label"].str[:2].astype(int)
        j = g.groupby("hour")["uncovered_mwh"].sum().to_frame().join(profile.set_index("hour")[["uncoveredDemand"]])
        delta = float((j["uncovered_mwh"] - j["uncoveredDemand"]).abs().max())
        assert delta < TOL
        rows.append(dict(zone=zone, check="Uncovered metric vs portal hour-profile", calculated=delta, source=0, absolute_difference=delta))
    result = pd.DataFrame(rows)
    result.to_csv(root / "results/source_reconciliation.csv", index=False)
    return result


def run_tests(df, root=ROOT):
    counts = df.groupby(["week_start", "zone"]).size().unstack()
    complete = counts.index[counts.eq(168).all(axis=1)]
    test_df = df[df["week_start"].isin(complete)].copy()
    weekly = test_df.groupby(["week_start", "zone"])[["uncovered_mwh", "demand_mwh"]].sum()
    weekly["share"] = weekly["uncovered_mwh"] / weekly["demand_mwh"]
    zone_shares = weekly["share"].unstack().sort_index()
    west = test_df[(test_df["zone"] == "West") & test_df["time_band"].isin(["Evening", "Overnight"])]
    bands = west.groupby(["week_start", "time_band"])[["uncovered_mwh", "demand_mwh"]].sum()
    bands["share"] = bands["uncovered_mwh"] / bands["demand_mwh"]
    band_shares = bands["share"].unstack().sort_index()
    vectors = {
        "A": (zone_shares["West"], zone_shares["North-South"], "West", "North-South"),
        "B": (band_shares["Evening"], band_shares["Overnight"], "West evening 18-21", "West overnight 00-05"),
    }
    results, sensitivity = [], []
    pairs = pd.DataFrame(index=complete)
    for hid, (a, b, label_a, label_b) in vectors.items():
        diff = (a - b).to_numpy()
        conventional = stats.ttest_1samp(diff, 0, alternative="two-sided")
        fit = sm.OLS(diff, np.ones((len(diff), 1))).fit(cov_type="HAC", cov_kwds={"maxlags": 4, "use_correction": True}, use_t=True)
        ci = fit.conf_int(alpha=0.05)[0]
        result = dict(hypothesis=hid, group_a=label_a, group_b=label_b, pairs=len(diff), group_a_mean_pct=float(a.mean()*100), group_b_mean_pct=float(b.mean()*100), effect_pp=float(diff.mean()*100), ci95_low_pp=float(ci[0]*100), ci95_high_pp=float(ci[1]*100), hac_t=float(fit.tvalues[0]), hac_p=float(fit.pvalues[0]), paired_t=float(conventional.statistic), paired_t_p=float(conventional.pvalue), lag1_correlation=float(pd.Series(diff).autocorr(1)))
        results.append(result)
        pairs[f"{hid}_group_a_share"] = a
        pairs[f"{hid}_group_b_share"] = b
        pairs[f"{hid}_difference"] = a - b
        for lag in [2, 4, 8]:
            f = sm.OLS(diff, np.ones((len(diff), 1))).fit(cov_type="HAC", cov_kwds={"maxlags": lag, "use_correction": True}, use_t=True)
            c = f.conf_int()[0]
            sensitivity.append(dict(hypothesis=hid, hac_lags=lag, p=float(f.pvalues[0]), ci95_low_pp=float(c[0]*100), ci95_high_pp=float(c[1]*100)))
    result_df = pd.DataFrame(results)
    reject, adjusted, _, _ = multipletests(result_df["hac_p"], alpha=0.05, method="holm")
    result_df["holm_p"] = adjusted
    result_df["decision"] = np.where(reject, "H0 rejected", "H0 not rejected")
    sensitivity_df = pd.DataFrame(sensitivity)
    for lag in [2, 4, 8]:
        idx = sensitivity_df["hac_lags"] == lag
        reject_l, adj_l, _, _ = multipletests(sensitivity_df.loc[idx, "p"], method="holm")
        sensitivity_df.loc[idx, "holm_p"] = adj_l
        sensitivity_df.loc[idx, "decision"] = np.where(reject_l, "H0 rejected", "H0 not rejected")
    result_df.to_csv(root / "results/hypothesis_tests.csv", index=False)
    sensitivity_df.to_csv(root / "results/sensitivity.csv", index=False)
    pairs.to_csv(root / "results/weekly_pairs.csv", index_label="week_start")
    info = {"complete_weeks": len(complete), "first_week": str(complete.min().date()), "last_week": str(complete.max().date()), "test_zone_hours": len(test_df), "descriptive_only_zone_hours": len(df) - len(test_df), "excluded_week_starts": [str(t.date()) for t in counts.index.difference(complete)]}
    return result_df, sensitivity_df, pairs, info


def summarize(df, root=ROOT):
    sum_cols = ["demand_mwh", "supply_mwh", "traded_mwh", "uncovered_mwh", "offered_supply_gap_mwh", "matching_gap_mwh"]
    annual = df.groupby("zone")[sum_cols].sum()
    annual["uncovered_pct"] = annual["uncovered_mwh"] / annual["demand_mwh"] * 100
    annual["offered_gap_share_of_uncovered_pct"] = annual["offered_supply_gap_mwh"] / annual["uncovered_mwh"] * 100
    annual["hours_with_uncovered"] = df.groupby("zone")["has_uncovered"].apply(lambda x: int((x == "Yes").sum()))
    monthly = df.groupby(["month", "zone"])[sum_cols].sum().reset_index()
    monthly["uncovered_pct"] = monthly["uncovered_mwh"] / monthly["demand_mwh"] * 100
    hourly = df.groupby(["hour", "zone"])[["uncovered_mwh", "demand_mwh"]].sum().reset_index()
    hourly["uncovered_pct"] = hourly["uncovered_mwh"] / hourly["demand_mwh"] * 100
    bands = df[df.zone.eq("West")].groupby("time_band")[["uncovered_mwh", "demand_mwh"]].sum()
    bands["uncovered_pct"] = bands["uncovered_mwh"] / bands["demand_mwh"] * 100
    annual.to_csv(root / "results/annual_summary.csv")
    monthly.to_csv(root / "results/monthly_summary.csv", index=False)
    hourly.to_csv(root / "results/hourly_profile.csv", index=False)
    bands.to_csv(root / "results/west_time_bands.csv")
    return annual, monthly, hourly, bands


def make_figures(annual, monthly, hourly, tests, root=ROOT):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.labelcolor": "#263443", "text.color": "#263443", "axes.titleweight": "bold", "figure.facecolor": "white", "savefig.facecolor": "white"})
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 3.5), layout="constrained")
    for zone in ["North-South", "West"]:
        m = monthly[monthly.zone.eq(zone)]
        h = hourly[hourly.zone.eq(zone)]
        axes[0].plot(m.month, m.uncovered_pct, marker="o", ms=3, label=zone, color=COLORS[zone])
        axes[1].plot(h.hour, h.uncovered_pct, marker="o", ms=3, label=zone, color=COLORS[zone])
    axes[0].set(title="Uncovered demand by month", xlabel="2025 month", ylabel="Uncovered volume / demand (%)", xticks=range(1, 13))
    axes[1].set(title="Uncovered demand by source hour", xlabel="Portal-labelled hour", ylabel="Uncovered volume / demand (%)", xticks=range(0, 24, 3))
    for ax in axes:
        ax.set_ylim(bottom=0); ax.grid(axis="y", color="#E6E9ED"); ax.legend(frameon=False)
    fig.savefig(root / "figures/monthly_hourly.png", dpi=200); plt.close(fig)
    fig, ax = plt.subplots(figsize=(8.2, 2.7), layout="constrained")
    for i, row in tests.iterrows():
        ax.errorbar(row.effect_pp, i, xerr=[[row.effect_pp-row.ci95_low_pp], [row.ci95_high_pp-row.effect_pp]], fmt="o", capsize=5, color="#336B87", lw=2)
    ax.axvline(0, color="#9AA4AE", lw=1, linestyle="--")
    ax.set(yticks=[0, 1], yticklabels=["West minus North-South", "West evening minus overnight"], xlabel="Difference in weekly uncovered share (percentage points)", title="Planned comparisons with 95% HAC intervals", ylim=(-0.5, 1.5))
    ax.invert_yaxis(); ax.grid(axis="x", color="#E6E9ED")
    fig.savefig(root / "figures/hypothesis_effects.png", dpi=200); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7.8, 2.8), layout="constrained")
    labels = ["North-South", "West"]
    gap = annual.loc[labels, "offered_supply_gap_mwh"] / 1000
    residual = annual.loc[labels, "matching_gap_mwh"] / 1000
    ax.barh(labels, gap, label="Demand above aggregate offered supply", color="#B66A3C")
    ax.barh(labels, residual, left=gap, label="Additional unmatched volume", color="#336B87")
    ax.set(xlabel="Uncovered demand (GWh)", title="Arithmetic decomposition of auction clearing gaps")
    ax.legend(frameon=False, loc="upper right", fontsize=8); ax.grid(axis="x", color="#E6E9ED"); ax.set_axisbelow(True)
    fig.savefig(root / "figures/gap_decomposition.png", dpi=200); plt.close(fig)


def main():
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "figures").mkdir(exist_ok=True)
    df, audit = clean_data()
    checks = reconcile_sources(df)
    tests, sensitivity, pairs, info = run_tests(df)
    annual, monthly, hourly, bands = summarize(df)
    audit["inference_sample"] = info
    audit["source_checks"] = len(checks)
    (ROOT / "results/quality_report.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    make_figures(annual, monthly, hourly, tests)
    print(annual.to_string())
    print(tests.to_string(index=False))
    print("Validation:", json.dumps(info), "; all source controls match.")
    return df, tests


if __name__ == "__main__":
    main()
