"""Generate a SIMULATED monthly dataset, Jan 2000 - Oct 2026, for the 30 Karnataka districts.

Everything here is synthetic. It is built from a documented process model (rainfall climatology and
drought/flood years -> reservoir inflow -> groundwater -> water supply vs population demand; crop area and
yield -> harvest -> procurement -> cereal stock vs demand), so the series behave like real ones and the
machine-learning pipeline has real structure to learn. See data/sample/DATASET_CARD.md.

Run from the project root:  python scripts/generate_sample_data.py     (fixed seed: identical output every run)
"""
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 2026
OUT = Path("data/sample")
SIM = pd.date_range("1990-01-01", "2026-10-01", freq="MS")  # 1990-99 is warm-up and is dropped from the output
rng = np.random.default_rng(SEED)
YEARS = list(range(1989, 2027))

# district: (region, basin, population 2011, urban share, mean annual rain mm, surface-water share, cropped area ha)
D = {
    "Bagalkote": ("north", "krishna", 1890826, .27, 580, .55, 650000),
    "Ballari": ("north", "krishna", 2452595, .37, 600, .50, 600000),
    "Belagavi": ("north", "krishna", 4779661, .25, 1000, .60, 850000),
    "Bengaluru Rural": ("south", "cauvery", 990923, .35, 850, .35, 80000),
    "Bengaluru Urban": ("south", "cauvery", 9621551, .90, 900, .70, 25000),
    "Bidar": ("north", "krishna", 1703300, .25, 900, .55, 450000),
    "Chamarajanagara": ("south", "cauvery", 1020791, .19, 700, .45, 230000),
    "Chikkaballapura": ("south", "own", 1255104, .25, 750, .30, 200000),
    "Chikkamagaluru": ("ghat", "own", 1137753, .25, 1900, .55, 200000),
    "Chitradurga": ("north", "krishna", 1659456, .23, 600, .40, 420000),
    "Dakshina Kannada": ("coast", "own", 2089649, .47, 3800, .55, 140000),
    "Davanagere": ("north", "krishna", 1946905, .33, 650, .50, 400000),
    "Dharwad": ("north", "krishna", 1846993, .50, 800, .55, 330000),
    "Gadag": ("north", "krishna", 1064570, .37, 600, .50, 370000),
    "Hassan": ("ghat", "cauvery", 1776221, .25, 1050, .55, 330000),
    "Haveri": ("north", "krishna", 1597668, .20, 750, .50, 400000),
    "Kalaburagi": ("north", "krishna", 2566326, .31, 750, .50, 750000),
    "Kodagu": ("ghat", "own", 554519, .14, 2700, .60, 110000),
    "Kolar": ("south", "own", 1536401, .38, 750, .25, 200000),
    "Koppal": ("north", "krishna", 1391292, .20, 600, .50, 380000),
    "Mandya": ("south", "cauvery", 1808680, .20, 700, .70, 260000),
    "Mysuru": ("south", "cauvery", 2994744, .41, 800, .60, 300000),
    "Raichur": ("north", "krishna", 1924773, .25, 600, .60, 650000),
    "Ramanagara": ("south", "cauvery", 1082636, .28, 850, .40, 170000),
    "Shivamogga": ("ghat", "own", 1755512, .35, 1800, .60, 320000),
    "Tumakuru": ("south", "own", 2678980, .22, 700, .35, 500000),
    "Udupi": ("coast", "own", 1177361, .28, 4100, .50, 120000),
    "Uttara Kannada": ("coast", "own", 1436847, .31, 2900, .50, 160000),
    "Vijayapura": ("north", "krishna", 2177331, .22, 600, .50, 700000),
    "Yadgir": ("north", "krishna", 1172985, .19, 700, .55, 380000),
}

# Share of annual rain by month (Jan..Dec). Normalised in code.
SHAPE = {
    "coast": [0, 0, .005, .02, .05, .28, .32, .20, .08, .035, .01, 0],
    "ghat": [.002, .002, .008, .03, .07, .25, .34, .20, .07, .04, .01, .002],
    "south": [.005, .01, .025, .07, .12, .09, .09, .11, .17, .19, .09, .03],
    "north": [.003, .005, .01, .03, .07, .14, .13, .14, .25, .15, .05, .012],
}
AMP = {"coast": .6, "ghat": .8, "south": 1.1, "north": 1.3}  # how strongly a region follows state-wide drought/flood years
# Stylised state-wide monsoon departure by year (+ wetter, - drier). Pattern follows well-known Karnataka drought
# (2002-03, 2012, 2015-17, 2023) and flood (2009, 2018-19, 2022) years; the values themselves are invented.
YEAR_DEV = {1997: 0, 1998: 0, 1999: 0, 2000: 0, 2001: -.05, 2002: -.25, 2003: -.15, 2004: -.05, 2005: .05, 2006: .10,
            2007: .10, 2008: 0, 2009: -.05, 2010: .10, 2011: 0, 2012: -.25, 2013: .10, 2014: -.05, 2015: -.15,
            2016: -.30, 2017: -.10, 2018: .15, 2019: .20, 2020: .10, 2021: .05, 2022: .20, 2023: -.20, 2024: .05,
            2025: .05, 2026: -.05}
# Years when central-pool grain replenishment ran tight (share of normal inflow lost, scaled by district exposure).
STRESS = {2002: .35, 2003: .25, 2009: .30, 2012: .25, 2014: .15, 2015: .20, 2016: .30, 2017: .15, 2023: .25}
SEAS_DEMAND = [.97, .98, 1.05, 1.12, 1.14, .98, .95, .95, .98, 1.0, .98, .97]

# Crop mix (share of cropped area), base yield t/ha, rainfall response, harvest-month shares.
MIX = {
    "coast": dict(rice=.70, ragi=.01, jowar=0, maize=.02, wheat=0, tur=.02),
    "ghat": dict(rice=.38, ragi=.12, jowar=.03, maize=.25, wheat=0, tur=.03),
    "south": dict(rice=.18, ragi=.38, jowar=.04, maize=.16, wheat=0, tur=.06),
    "north": dict(rice=.12, ragi=0, jowar=.28, maize=.14, wheat=.08, tur=.18),
}
YIELD = {"rice": {"coast": 3.3, "ghat": 3.4, "south": 3.8, "north": 4.0}, "ragi": 1.9, "jowar": 1.2,
         "maize": {"coast": 3.5, "ghat": 4.0, "south": 4.0, "north": 4.5}, "wheat": 1.1, "tur": .7}
RESP = {"rice": .20, "ragi": .45, "jowar": .50, "maize": .35, "wheat": .15, "tur": .40}
HARVEST = {  # month -> share of that crop's annual output; Oct-Dec belong to year Y, Jan-Apr to year Y+1
    "rice": {10: .18, 11: .32, 12: .20, 1: .05, 2: .05, 3: .10, 4: .10},
    "ragi": {11: .35, 12: .45, 1: .10, 2: .10},
    "jowar": {10: .20, 11: .20, 2: .25, 3: .35},
    "maize": {10: .25, 11: .30, 12: .15, 3: .15, 4: .15},
    "wheat": {2: .30, 3: .50, 4: .20},
    "tur": {12: .40, 1: .40, 2: .20},
}
CEREALS = ["rice", "ragi", "jowar", "maize", "wheat"]


def rain_series(annual, shape, amp, noise_sd=.07):
    sh = np.array(SHAPE[shape], float)
    sh /= sh.sum()
    yf = {y: max(.3, 1 + amp * YEAR_DEV.get(y, 0) + rng.normal(0, noise_sd)) for y in YEARS}
    out = []
    for d in SIM:
        s = sh[d.month - 1]
        mean = annual * s * yf[d.year]
        k = 8 if s > .1 else (4 if s > .03 else 1.5)
        out.append(rng.gamma(k, mean / k) if mean > 0 else 0.0)
    return np.array(out)


CAUVERY = rain_series(2700, "ghat", .8)
KRISHNA = rain_series(2200, "ghat", .9)
months = np.array([d.month for d in SIM])
years = np.array([d.year for d in SIM])
tdec = years + (months - .5) / 12
days = np.array([d.days_in_month for d in SIM])

rain_rows, res_rows, gw_rows, wsd_rows, crop_rows, stock_rows, prof_rows = [], [], [], [], [], [], []
keep = SIM >= "2000-01-01"

for name, (region, basin, pop11, urb, rann, ssh, area) in D.items():
    # ---------- rainfall ----------
    rain = rain_series(rann, region, AMP[region])
    catch = rain if basin == "own" else (.35 * rain + .65 * (CAUVERY if basin == "cauvery" else KRISHNA))

    # ---------- population and water demand ----------
    g = .025 if name == "Bengaluru Urban" else .006 + .016 * urb
    pop = pop11 * (1 + g) ** (tdec - 2011.5)
    lpcd = urb * 135 + (1 - urb) * 55  # urban / rural supply norms (assumption, see card)
    Dref = pop11 * lpcd * 30 / 1e6  # ML per month in 2011
    dem = pop * lpcd * (1 + .004 * (tdec - 2011.5)) * days / 1e6 * np.array(SEAS_DEMAND)[months - 1]

    # ---------- reservoir (storage in ML) ----------
    capm = 11 if basin in ("cauvery", "krishna") else {"coast": 5, "ghat": 8, "south": 3.5, "north": 5}[region]
    C = capm * Dref
    a = .93
    R_ref = .7 * np.mean(np.sort(catch)[-len(catch) // 4:])
    k_in = (1 - a) * C * .9 / R_ref
    S = np.zeros(len(SIM)); S[0] = .6 * C
    for t in range(1, len(SIM)):
        S[t] = np.clip(a * S[t - 1] + k_in * catch[t - 1] + rng.normal(0, .01 * C), 0, C)
    fill = S / C

    # ---------- groundwater (depth below ground level, m; larger = deeper = worse) ----------
    gmin, gmax, g0 = {"coast": (1.5, 10, 4), "ghat": (2, 12, 5), "south": (5, 40, 15), "north": (4, 35, 12)}[region]
    if name == "Bengaluru Urban":
        gmin, gmax, g0 = 10, 70, 30
    span = gmax - gmin
    dr = .012 * span
    seas_draft = np.where(np.isin(months, [6, 7, 8, 9]), .7, np.where(np.isin(months, [2, 3, 4, 5]), 1.3, 1.0))
    excess_annual = np.mean([np.maximum(rain[years == y] - 30, 0).sum() / 100 for y in range(1990, 2026)])
    rho = 12 * dr / (excess_annual * .65)
    trend = .0005 * span * (2 if urb > .6 else 1) / 12
    dep = np.zeros(len(SIM)); dep[0] = g0
    for t in range(1, len(SIM)):
        rech = rho * max(rain[t] - 30, 0) / 100 * ((dep[t - 1] - gmin) / span + .15)
        draft = dr * seas_draft[t] * (pop[t] / pop11) ** .1
        dep[t] = np.clip(dep[t - 1] + draft - rech + trend + rng.normal(0, .015 * span), gmin, gmax)

    # ---------- water supply (ML per month) ----------
    H = rng.uniform(1.15, 1.50)  # design headroom over 2011 demand
    design = H * Dref * (1 + .95 * (pop / pop11 - 1)) * (1 + .004 * (tdec - 2011.5))
    gf = np.clip(fill / .40, 0, 1)
    d_ok, d_dry = gmin + .3 * span, gmin + .9 * span
    hf = np.clip(1 - (dep - d_ok) / (d_dry - d_ok), .15, 1)
    supply = (ssh * design * gf + (1 - ssh) * design * hf) * rng.normal(1, .03, len(SIM))

    # ---------- crops (annual) ----------
    kh = np.array([rain[(years == y) & np.isin(months, [6, 7, 8, 9])].sum() for y in YEARS])
    kdev = kh / kh[[y >= 1990 for y in YEARS]].mean() - 1
    prod = {c: {} for c in HARVEST}
    for c in HARVEST:
        share = MIX[region][c] * rng.uniform(.85, 1.15)
        yb = YIELD[c][region] if isinstance(YIELD[c], dict) else YIELD[c]
        yb *= rng.lognormal(0, .08)
        for i, y in enumerate(YEARS):
            af = np.clip(1 + .5 * RESP[c] * kdev[i], .6, 1.3)
            yf = np.clip(1 + RESP[c] * kdev[i], .45, 1.4) * (1 + .012 * (y - 2000)) * rng.normal(1, .04)
            ar = area * share * af * (1 + .004 * (y - 2000))
            prod[c][y] = (ar, yb * yf, ar * yb * yf)
            if y >= 2000 and share > 0:
                crop_rows.append([y, name, c, "pulse" if c == "tur" else "cereal", round(ar), round(ar * yb * yf), round(yb * yf, 2)])
    prod_m = np.zeros(len(SIM))
    for t, d in enumerate(SIM):
        for c in CEREALS:
            f = HARVEST[c].get(d.month)
            if f:
                py = d.year if d.month >= 10 else d.year - 1
                prod_m[t] += prod[c][py][2] * f

    # ---------- cereal stock (tonnes) ----------
    cpc = urb * 9.3 + (1 - urb) * 11.2  # kg per person per month
    fdem = pop * cpc * (1 - .004 * (tdec - 2011.5)) / 1000
    proc_frac, target, vuln = rng.uniform(.12, .30), rng.uniform(1.3, 1.8), rng.uniform(.3, 1.0)
    stock = np.zeros(len(SIM)); proc = prod_m * proc_frac; inflow = np.zeros(len(SIM))
    # max central-pool inflow per month (share of demand): grain-importing districts get a higher allocation limit
    cmax = min(1.4, max(rng.uniform(.6, 1.0), 1.1 - proc.mean() / fdem.mean()))
    st = 1.5 * fdem[0]
    for t in range(len(SIM)):
        eff = 1 - STRESS.get(years[t], 0) * vuln * (1 if months[t] >= 5 else .7)
        if rng.random() < .03:
            eff *= rng.uniform(.2, .6)
        desired = fdem[t] * (1 + .35 * (target - st / fdem[t]))
        inflow[t] = min(max(0, desired - proc[t]) * eff, cmax * fdem[t])
        avail = (1 - .008) * st + proc[t] + inflow[t]
        st = avail - min(fdem[t] * rng.normal(1, .02), avail)
        st = min(st, 1.6 * target * fdem[t])  # surplus above depot capacity is evacuated to the central pool
        stock[t] = st

    # ---------- collect ----------
    for t in np.where(keep)[0]:
        ds = SIM[t].date()
        rain_rows.append([ds, name, round(rain[t], 1), "synthetic"])
        res_rows.append([ds, name, round(S[t], 1), round(C, 1), round(100 * fill[t], 1), "synthetic"])
        gw_rows.append([ds, name, round(dep[t], 2), "synthetic"])
        wsd_rows.append([ds, name, round(pop[t]), round(supply[t], 1), round(dem[t], 1), "synthetic"])
        stock_rows.append([ds, name, "cereals", round(stock[t], 1), round(fdem[t], 1), round(prod_m[t], 1),
                           round(proc[t], 1), round(inflow[t], 1), "synthetic"])
    prof_rows.append([name, region, basin, pop11, urb, rann, ssh, area, round(C, 1), round(g, 4)])

# ---------- write files ----------
OUT.mkdir(parents=True, exist_ok=True)
cols = {
    "rainfall_monthly.csv": (rain_rows, ["date", "district", "rainfall_mm", "data_origin"]),
    "reservoir_monthly.csv": (res_rows, ["date", "district", "reservoir_storage_ml", "reservoir_capacity_ml", "reservoir_fill_pct", "data_origin"]),
    "groundwater_monthly.csv": (gw_rows, ["date", "district", "groundwater_level_m_bgl", "data_origin"]),
    "water_supply_demand_monthly.csv": (wsd_rows, ["date", "district", "population", "water_supply_ml", "water_demand_ml", "data_origin"]),
    "agriculture_production_annual.csv": ([r for r in crop_rows], ["year", "district", "crop", "crop_type", "area_ha", "production_t", "yield_t_per_ha"]),
    "food_stock_monthly.csv": (stock_rows, ["date", "district", "commodity", "stock_t", "demand_t", "cereal_production_t", "local_procurement_t", "central_inflow_t", "data_origin"]),
    "district_profile.csv": (prof_rows, ["district", "region", "basin", "population_2011", "urban_share", "assumed_mean_annual_rain_mm", "surface_water_share", "cropped_area_ha", "reservoir_capacity_ml", "population_growth_rate"]),
}
frames = {}
for fn, (rows, c) in cols.items():
    frames[fn] = pd.DataFrame(rows, columns=c)
    frames[fn].to_csv(OUT / fn, index=False)

rain_df, res_df, gw_df = frames["rainfall_monthly.csv"], frames["reservoir_monthly.csv"], frames["groundwater_monthly.csv"]
wsd, stk = frames["water_supply_demand_monthly.csv"], frames["food_stock_monthly.csv"]
key = ["date", "district"]
w = wsd.merge(rain_df[key + ["rainfall_mm"]], on=key).merge(res_df[key + ["reservoir_fill_pct"]], on=key).merge(gw_df[key + ["groundwater_level_m_bgl"]], on=key)
water = pd.DataFrame({"date": w["date"], "location": w["district"], "resource_type": "water", "category": "water supply", "unit": "ML",
                      "available_quantity": w["water_supply_ml"], "required_quantity": w["water_demand_ml"], "rainfall_mm": w["rainfall_mm"],
                      "reservoir_pct": w["reservoir_fill_pct"], "groundwater_level_m": w["groundwater_level_m_bgl"], "production_t": np.nan})
f = stk.merge(rain_df[key + ["rainfall_mm"]], on=key)
food = pd.DataFrame({"date": f["date"], "location": f["district"], "resource_type": "food", "category": "cereals", "unit": "tonnes",
                     "available_quantity": f["stock_t"], "required_quantity": f["demand_t"], "rainfall_mm": f["rainfall_mm"],
                     "reservoir_pct": np.nan, "groundwater_level_m": np.nan, "production_t": f["cereal_production_t"]})
hist = pd.concat([water, food]).sort_values(["date", "location", "resource_type"]).reset_index(drop=True)
hist["source"] = "SAMPLE"
hist.to_csv(OUT / "demo_history.csv", index=False)
hist[hist["date"] == hist["date"].max()].drop(columns=["rainfall_mm", "reservoir_pct", "groundwater_level_m", "production_t"]).to_csv(OUT / "demo_data_simulated.csv", index=False)
print(f"{hist['location'].nunique()} districts, {len(hist)} rows, {hist['date'].min()} to {hist['date'].max()}")
