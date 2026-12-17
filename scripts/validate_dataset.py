"""Check the dataset and write data/sample/validation_report.md (+ dataset_overview.png if matplotlib is installed).
Run after generate_sample_data.py and build_db.py:   python scripts/validate_dataset.py
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
S = Path("data/sample")
rd = lambda f: pd.read_csv(S / f, parse_dates=["date"]) if f != "agriculture_production_annual.csv" and f != "district_profile.csv" else pd.read_csv(S / f)
hist, rain, res, gw = rd("demo_history.csv"), rd("rainfall_monthly.csv"), rd("reservoir_monthly.csv"), rd("groundwater_monthly.csv")
stock, ag, prof, wsd = rd("food_stock_monthly.csv"), rd("agriculture_production_annual.csv"), rd("district_profile.csv"), rd("water_supply_demand_monthly.csv")
for df, c in ((rain, "date"), (res, "date"), (gw, "date")):
    df["year"], df["month"] = df[c].dt.year, df[c].dt.month
checks = []


def check(name, ok, detail):
    checks.append((name, "PASS" if ok else "CHECK", detail))


n_d, n_m = hist["location"].nunique(), hist["date"].nunique()
check("Coverage", n_d == 30 and n_m == 322, f"{n_d} districts x {n_m} months ({hist['date'].min():%Y-%m} to {hist['date'].max():%Y-%m}), {len(hist):,} rows")
check("No duplicates", not hist.duplicated(["date", "location", "resource_type"]).any(), "one row per date, district and resource")
core = ["available_quantity", "required_quantity"]
check("No missing core values", hist[core].notna().all().all(), "available and required quantities complete")
check("No negative values", (hist[core] >= 0).all().all() and (rain["rainfall_mm"] >= 0).all(), "quantities and rainfall are non-negative")

ann = rain.groupby(["district", "year"])["rainfall_mm"].sum().groupby("district").mean()
ratio = (ann / prof.set_index("district")["assumed_mean_annual_rain_mm"])
check("Rainfall climatology", ratio.between(.85, 1.15).all(), f"district mean annual rain is {ratio.min():.2f}-{ratio.max():.2f} x the assumed mean")
jjas = rain[rain.month.between(6, 9)].groupby("district")["rainfall_mm"].sum() / rain.groupby("district")["rainfall_mm"].sum()
coast = prof[prof.region == "coast"].district
check("Monsoon seasonality", (jjas[coast] > .7).all(), f"Jun-Sep share of rain: coast {jjas[coast].mean():.0%}, others {jjas.drop(coast).mean():.0%}")
sy = rain.groupby(["year", "district"])["rainfall_mm"].sum().groupby("year").mean()
dry, wet = [2002, 2012, 2016, 2023], [2018, 2019, 2022]
check("Drought / flood years", all(sy[y] < sy.mean() for y in dry) and all(sy[y] > sy.mean() for y in wet),
      f"state mean {sy.mean():.0f} mm; drought years {', '.join(f'{y}: {sy[y]:.0f}' for y in dry)}; flood years {', '.join(f'{y}: {sy[y]:.0f}' for y in wet)}")
fm = res.groupby("month")["reservoir_fill_pct"].mean()
check("Reservoir seasonal cycle", fm.idxmin() in (4, 5, 6) and fm.idxmax() in (8, 9, 10, 11), f"lowest in month {fm.idxmin()} ({fm.min():.0f}%), highest in month {fm.idxmax()} ({fm.max():.0f}%)")
lag = [res[res.district == d].set_index("date")["reservoir_fill_pct"].corr(rain[rain.district == d].set_index("date")["rainfall_mm"].shift(1)) for d in prof.district]
check("Reservoir responds to rain", np.nanmean(lag) > .15, f"mean correlation of fill % with previous-month rain: {np.nanmean(lag):.2f}")
gm = gw.groupby("month")["groundwater_level_m_bgl"].mean()
check("Groundwater seasonal cycle", gm[[4, 5, 6]].mean() > gm[[10, 11, 12]].mean(), f"deepest pre-monsoon ({gm[[4, 5, 6]].mean():.1f} m), shallowest post-monsoon ({gm[[10, 11, 12]].mean():.1f} m)")
kr = rain[rain.month.between(6, 9)].groupby(["district", "year"])["rainfall_mm"].sum().rename("kharif").reset_index()
cp = ag[ag.crop.isin(["rice", "ragi", "jowar", "maize", "wheat"])].groupby(["district", "year"])["production_t"].sum().reset_index().merge(kr, on=["district", "year"])
cp["pr"] = cp.groupby("district")["production_t"].transform(lambda s: s / s.mean())
cp["kr"] = cp.groupby("district")["kharif"].transform(lambda s: s / s.mean())
cc = cp["pr"].corr(cp["kr"])
check("Crop output follows monsoon", cc > .3, f"correlation of district cereal output with Jun-Sep rain (both relative to district mean): {cc:.2f}")

h = hist.sort_values(["location", "resource_type", "date"]).copy()
gq = h.groupby(["location", "resource_type"])
h["lab"] = (gq["available_quantity"].shift(-1) < gq["required_quantity"].shift(-1)).where(gq["available_quantity"].shift(-1).notna())
h["year"] = h["date"].dt.year
rate = h.dropna(subset=["lab"]).groupby("resource_type")["lab"].mean()
check("Shortage class balance", rate.between(.1, .45).all(), "share of district-months with a shortage next month: " + ", ".join(f"{k} {v:.0%}" for k, v in rate.items()))

lines = ["# Dataset validation report", "", "All data is SYNTHETIC (see DATASET_CARD.md). These checks show the series behave like real ones; they do not prove real-world accuracy.", "",
         "| Check | Result | Detail |", "|---|---|---|"] + [f"| {n} | {r} | {d} |" for n, r, d in checks]
try:
    from modules.prediction import train_for_resource
    lines += ["", "## Machine-learning evaluation (the same pipeline the app uses)", "",
              "Shortage = available < required next month. Features use only information known in the current month. "
              "Split by time: train 2000-2020, validation = last 15% of training period (used to tune tree depth and pick the model), test 2020-2026 (used once).", ""]
    for t in ("water", "food"):
        r = train_for_resource(t)
        lines += [f"### {t.title()} (train {r['n_train']:,} rows, test {r['n_test']:,} rows, {r['test_shortage_rate']:.0%} of test rows are shortages; tree depth {r['tree_depth']}; selected: {r['best']})", "",
                  "| Model | Accuracy | Precision | Recall | F1 | AUC | TP | FP | FN | TN |", "|---|---|---|---|---|---|---|---|---|---|"]
        for n, m in r["metrics"].items():
            lines.append(f"| {n} | {m['accuracy']:.2f} | {m['precision']:.2f} | {m['recall']:.2f} | {m['f1']:.2f} | {('%.2f' % m['auc']) if 'auc' in m else '-'} | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} |")
        lines += ["", "Most important features (Decision Tree): " + ", ".join(f"{i['feature']} ({i['value']:.2f})" for i in r["importances"][:5]), ""]
    lines += ["Note: scores are high partly because the simulation has clear rules for the models to find. Treat them as proof that the pipeline is correct, not as real-world accuracy."]
except Exception as e:
    lines += ["", f"(ML evaluation skipped: {e}. Run python scripts/build_db.py first.)"]
(S / "validation_report.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(2, 3, figsize=(16, 8.5))
    ax[0, 0].bar(sy.index, sy.values, color=["#d64545" if y in dry else "#1e6f5c" if y in wet else "#9db8b2" for y in sy.index])
    ax[0, 0].set(title="State-mean annual rainfall (red = drought yrs, green = flood yrs)", ylabel="mm")
    for d in ["Dakshina Kannada", "Mysuru", "Raichur"]:
        ax[0, 1].plot(range(1, 13), rain[rain.district == d].groupby("month")["rainfall_mm"].mean(), marker="o", label=d)
    ax[0, 1].set(title="Average monthly rainfall by region", xlabel="month", ylabel="mm"); ax[0, 1].legend()
    for d in ["Mandya", "Raichur"]:
        z = res[res.district == d]; ax[0, 2].plot(z["date"], z["reservoir_fill_pct"], label=d)
    ax[0, 2].set(title="Reservoir fill %", ylabel="%"); ax[0, 2].legend()
    for d in ["Bengaluru Urban", "Tumakuru", "Kodagu"]:
        z = gw[gw.district == d]; ax[1, 0].plot(z["date"], z["groundwater_level_m_bgl"], label=d)
    ax[1, 0].set(title="Groundwater depth (m below ground, higher = worse)"); ax[1, 0].invert_yaxis(); ax[1, 0].legend()
    ax[1, 1].scatter(cp["kr"], cp["pr"], s=6, alpha=.4, color="#1e6f5c")
    ax[1, 1].set(title="Cereal output vs Jun-Sep rain (relative to district mean)", xlabel="rain", ylabel="output")
    for t, c in (("water", "#1f7a8c"), ("food", "#f0a03a")):
        ax[1, 2].plot(h[h.resource_type == t].dropna(subset=["lab"]).groupby("year")["lab"].mean(), label=t, color=c, marker="o")
    ax[1, 2].set(title="Share of districts short next month, by year", ylim=(0, 1)); ax[1, 2].legend()
    fig.tight_layout(); fig.savefig(S / "dataset_overview.png", dpi=110)
    print("figure saved")
except ImportError:
    print("matplotlib not installed: skipped the overview figure")
