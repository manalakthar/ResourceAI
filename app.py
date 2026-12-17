import json
import pandas as pd
from flask import Flask, render_template, request, jsonify, redirect, url_for
from modules import database
from modules.resource_analysis import load_data, calculate_balance
from modules.redistribution import recommend_transfers
from modules.prediction import train_for_resource
from modules import data_upload

app = Flask(__name__)

COLS = ["location", "lat", "lng", "category", "unit", "available_quantity",
        "required_quantity", "balance", "coverage", "status", "risk", "date", "source"]


def records(df):
    return json.loads(df[COLS].to_json(orient="records"))


@app.route("/")
def dashboard():
    return render_template("dashboard.html")


@app.route("/api/dashboard")
def api_dashboard():
    rtype = request.args.get("type", "water")
    if rtype not in ("food", "water"):
        rtype = "water"
    df = calculate_balance(load_data())
    df = df[df["resource_type"] == rtype]
    transfers, unmet = recommend_transfers(df, rtype)
    return jsonify({
        "type": rtype,
        "locations": records(df),
        "transfers": transfers,
        "unmet": unmet,
        "sources": sorted(df["source"].unique().tolist()),
        "date": str(df["date"].max()) if len(df) else None,
    })


@app.route("/prediction")
def prediction():
    return render_template("prediction.html")


@app.route("/api/prediction")
def api_prediction():
    rtype = request.args.get("type", "water")
    if rtype not in ("food", "water"):
        rtype = "water"
    try:
        resp = jsonify(train_for_resource(rtype))
        resp.headers["Cache-Control"] = "no-store"
        return resp
    except Exception as e:  # show a readable message on the page instead of crashing
        return jsonify({"error": str(e)}), 400


@app.route("/resource-data")
def resource_data():
    rtype = request.args.get("type", "all")
    df = calculate_balance(load_data())
    if rtype in ("food", "water"):
        df = df[df["resource_type"] == rtype]
    rows = json.loads(df.drop(columns=["lat", "lng"]).to_json(orient="records"))
    return render_template(
        "resource_data.html",
        rows=rows,
        selected=rtype,
        db_backend=database.backend_label(),
        msg=request.args.get("msg"),
        err=request.args.get("err"),
    )


@app.route("/upload-data", methods=["POST"])
def upload_data():
    file = request.files.get("file")
    mode = request.form.get("mode", "replace")
    if not file or not file.filename:
        return redirect(url_for("resource_data", err="Please choose a CSV file to upload."))
    if not file.filename.lower().endswith(".csv"):
        return redirect(url_for("resource_data", err="Only .csv files are supported."))
    try:
        df = pd.read_csv(file)
        count = database.import_dataframe(df, mode=mode)
        return redirect(url_for("resource_data", msg=f"Uploaded {count} rows to {database.backend_label()} ({mode})."))
    except Exception as e:
        return redirect(url_for("resource_data", err=str(e)))


@app.route("/admin")
def admin():
    return render_template("admin.html", **data_upload.page_state())


@app.route("/admin/check", methods=["POST"])
def admin_check():
    state = data_upload.page_state()
    outcome = data_upload.check_upload(request.files.get("file"))
    state["errors"] = outcome["errors"]
    state["preview"] = outcome["preview"]
    return render_template("admin.html", **state)


@app.route("/admin/confirm", methods=["POST"])
def admin_confirm():
    outcome = data_upload.confirm_pending()
    state = data_upload.page_state()
    state["errors"] = outcome["errors"]
    state["success"] = outcome["message"]
    return render_template("admin.html", **state)


@app.route("/admin/cancel", methods=["POST"])
def admin_cancel():
    data_upload.cancel_pending()
    return render_template("admin.html", **data_upload.page_state())


@app.route("/admin/undo", methods=["POST"])
def admin_undo():
    outcome = data_upload.undo_last()
    state = data_upload.page_state()
    state["errors"] = outcome["errors"]
    state["success"] = outcome["message"]
    return render_template("admin.html", **state)


if __name__ == "__main__":
    app.run(debug=True)
