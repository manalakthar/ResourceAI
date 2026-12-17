from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, roc_auc_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.naive_bayes import GaussianNB
from sklearn.tree import DecisionTreeClassifier
from modules import database

FEATURES = ["available_quantity", "required_quantity", "balance", "coverage",
            "rainfall_mm", "rain_3m", "avail_change", "month"]
EXTRA = {"water": ["reservoir_pct", "groundwater_level_m", "gw_change", "rain_12m"],
         "food": ["production_t", "prod_12m", "rain_12m"]}
HORIZON = "next month"
SAVED = Path("models/saved")


def build_features(hist):
    """Features use only information known in the current month. Label = shortage NEXT month."""
    df = hist.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["location", "category", "date"])
    g = df.groupby(["location", "category"])
    df["balance"] = df["available_quantity"] - df["required_quantity"]
    df["coverage"] = df["available_quantity"] / df["required_quantity"].replace(0, np.nan)
    df["rain_3m"] = g["rainfall_mm"].transform(lambda s: s.rolling(3, min_periods=1).mean())
    df["avail_change"] = g["available_quantity"].diff()
    df["month"] = df["date"].dt.month
    for c in ("reservoir_pct", "groundwater_level_m", "production_t"):
        if c not in df.columns:
            df[c] = np.nan
    g = df.groupby(["location", "category"])
    df["gw_change"] = g["groundwater_level_m"].diff()
    df["rain_12m"] = g["rainfall_mm"].transform(lambda s: s.rolling(12, min_periods=12).sum())
    df["prod_12m"] = g["production_t"].transform(lambda s: s.rolling(12, min_periods=12).sum())
    nxt_a, nxt_r = g["available_quantity"].shift(-1), g["required_quantity"].shift(-1)
    df["label"] = (nxt_a < nxt_r).astype(float).where(nxt_a.notna())
    return df


def _metrics(y, pred):
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {"accuracy": accuracy_score(y, pred), "precision": precision_score(y, pred, zero_division=0),
            "recall": recall_score(y, pred, zero_division=0), "f1": f1_score(y, pred, zero_division=0),
            "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)}


def train_for_resource(resource_type):
    hist = database.get_history()
    hist = hist[hist["resource_type"] == resource_type]
    feats = build_features(hist)
    latest_all = feats[feats["date"] == feats["date"].max()]
    labeled = feats[feats["label"].notna()]
    cols = FEATURES + [
        c for c in EXTRA[resource_type]
        if labeled[c].notna().any() and latest_all[c].notna().any()
    ]
    data = feats.dropna(subset=cols + ["label"])  # missing values are dropped, not zero-filled
    dates = sorted(data["date"].unique())
    if len(dates) < 4:
        raise ValueError("Not enough historical months with complete features to train.")
    test_cut = dates[int(len(dates) * 0.75)]
    train_all, test = data[data["date"] < test_cut], data[data["date"] >= test_cut]  # chronological split
    tdates = sorted(train_all["date"].unique())
    if len(tdates) < 2:
        raise ValueError("Not enough training months to split train and validation sets.")
    val_cut = tdates[int(len(tdates) * 0.85)]
    fit, val = train_all[train_all["date"] < val_cut], train_all[train_all["date"] >= val_cut]
    if min(fit["label"].nunique(), train_all["label"].nunique(), test["label"].nunique()) < 2 or val.empty:
        raise ValueError("Not enough shortage and non-shortage examples in the history to train.")

    # Tune tree depth on a later validation slice of the training period (never on the test period).
    def dt(depth):
        return DecisionTreeClassifier(max_depth=depth, min_samples_leaf=20, class_weight="balanced", random_state=42)
    yfit, yval = fit["label"].astype(int), val["label"].astype(int)
    depth = max((3, 4, 5, 6, 8), key=lambda d: (f1_score(yval, dt(d).fit(fit[cols], yfit).predict(val[cols]), zero_division=0), -d))
    val_f1 = {"Decision Tree": f1_score(yval, dt(depth).fit(fit[cols], yfit).predict(val[cols]), zero_division=0),
              "Naive Bayes": f1_score(yval, GaussianNB().fit(fit[cols], yfit).predict(val[cols]), zero_division=0)}
    best = max(val_f1, key=val_f1.get)

    # Refit on the full training period, evaluate once on the untouched test period.
    models = {"Decision Tree": dt(depth), "Naive Bayes": GaussianNB()}
    ytr, yte = train_all["label"].astype(int), test["label"].astype(int)
    metrics = {}
    for name, m in models.items():
        m.fit(train_all[cols], ytr)
        pr = m.predict(test[cols])
        metrics[name] = _metrics(yte, pr)
        metrics[name]["auc"] = float(roc_auc_score(yte, m.predict_proba(test[cols])[:, 1]))
    metrics["Baseline (deficit now)"] = _metrics(yte, (test["balance"] < 0).astype(int))
    SAVED.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": models[best], "features": cols}, SAVED / f"{resource_type}_model.joblib")

    latest = feats[feats["date"] == feats["date"].max()].dropna(subset=cols)
    proba = models[best].predict_proba(latest[cols])[:, 1]
    preds = [{"location": r.location, "category": r.category, "unit": r.unit,
              "data_date": str(r.date.date()), "available": float(r.available_quantity),
              "required": float(r.required_quantity), "probability": float(p),
              "predicted_shortage": bool(p >= 0.5)}
             for r, p in zip(latest.itertuples(), proba)]
    database.save_predictions(resource_type, preds, best, HORIZON)
    imp = sorted(zip(cols, models["Decision Tree"].feature_importances_), key=lambda x: -x[1])
    return {"resource_type": resource_type, "horizon": HORIZON, "best": best, "metrics": metrics,
            "validation_f1": {k: round(v, 3) for k, v in val_f1.items()}, "tree_depth": depth, "features": cols,
            "sources": sorted(hist["source"].unique().tolist()),
            "train_range": [str(train_all["date"].min().date()), str(train_all["date"].max().date())],
            "test_range": [str(test["date"].min().date()), str(test["date"].max().date())],
            "n_train": int(len(train_all)), "n_test": int(len(test)),
            "test_shortage_rate": round(float(yte.mean()), 3),
            "importances": [{"feature": f, "value": round(float(v), 3)} for f, v in imp if v > 0],
            "predictions": preds}
