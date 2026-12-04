from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.naive_bayes import GaussianNB
from sklearn.tree import DecisionTreeClassifier
from modules import database

FEATURES = ["available_quantity", "required_quantity", "balance", "coverage",
            "rainfall_mm", "rain_3m", "avail_change", "month"]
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
    data = feats.dropna(subset=FEATURES + ["label"])  # missing values are dropped, not zero-filled
    dates = sorted(data["date"].unique())
    cut = dates[int(len(dates) * 0.75)]
    train, test = data[data["date"] < cut], data[data["date"] >= cut]  # chronological split
    if train["label"].nunique() < 2 or test.empty:
        raise ValueError("Not enough shortage and non-shortage examples in the history to train.")
    models = {"Decision Tree": DecisionTreeClassifier(max_depth=4, min_samples_leaf=5,
                                                      class_weight="balanced", random_state=42),
              "Naive Bayes": GaussianNB()}
    ytr, yte = train["label"].astype(int), test["label"].astype(int)
    metrics = {}
    for name, m in models.items():
        m.fit(train[FEATURES], ytr)
        metrics[name] = _metrics(yte, m.predict(test[FEATURES]))
    metrics["Baseline (deficit now)"] = _metrics(yte, (test["balance"] < 0).astype(int))
    best = max(models, key=lambda n: metrics[n]["f1"])
    SAVED.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": models[best], "features": FEATURES}, SAVED / f"{resource_type}_model.joblib")

    latest = feats[feats["date"] == feats["date"].max()].dropna(subset=FEATURES)
    proba = models[best].predict_proba(latest[FEATURES])[:, 1]
    preds = [{"location": r.location, "category": r.category, "unit": r.unit,
              "data_date": str(r.date.date()), "available": float(r.available_quantity),
              "required": float(r.required_quantity), "probability": round(float(p), 3),
              "predicted_shortage": bool(p >= 0.5)}
             for r, p in zip(latest.itertuples(), proba)]
    database.save_predictions(resource_type, preds, best, HORIZON)
    imp = sorted(zip(FEATURES, models["Decision Tree"].feature_importances_), key=lambda x: -x[1])
    return {"resource_type": resource_type, "horizon": HORIZON, "best": best, "metrics": metrics,
            "sources": sorted(hist["source"].unique().tolist()),
            "train_range": [str(train["date"].min().date()), str(train["date"].max().date())],
            "test_range": [str(test["date"].min().date()), str(test["date"].max().date())],
            "n_train": int(len(train)), "n_test": int(len(test)),
            "test_shortage_rate": round(float(yte.mean()), 3),
            "importances": [{"feature": f, "value": round(float(v), 3)} for f, v in imp if v > 0],
            "predictions": preds}
