# Dataset validation report

All data is SYNTHETIC (see DATASET_CARD.md). These checks show the series behave like real ones; they do not prove real-world accuracy.

| Check | Result | Detail |
|---|---|---|
| Coverage | PASS | 30 districts x 322 months (2000-01 to 2026-10), 19,320 rows |
| No duplicates | PASS | one row per date, district and resource |
| No missing core values | PASS | available and required quantities complete |
| No negative values | PASS | quantities and rainfall are non-negative |
| Rainfall climatology | PASS | district mean annual rain is 0.92-1.05 x the assumed mean |
| Monsoon seasonality | PASS | Jun-Sep share of rain: coast 88%, others 62% |
| Drought / flood years | PASS | state mean 1163 mm; drought years 2002: 903, 2012: 889, 2016: 826, 2023: 953; flood years 2018: 1322, 2019: 1514, 2022: 1408 |
| Reservoir seasonal cycle | PASS | lowest in month 5 (36%), highest in month 10 (53%) |
| Reservoir responds to rain | PASS | mean correlation of fill % with previous-month rain: 0.44 |
| Groundwater seasonal cycle | PASS | deepest pre-monsoon (18.6 m), shallowest post-monsoon (16.9 m) |
| Crop output follows monsoon | PASS | correlation of district cereal output with Jun-Sep rain (both relative to district mean): 0.76 |
| Shortage class balance | PASS | share of district-months with a shortage next month: food 20%, water 31% |

## Machine-learning evaluation (the same pipeline the app uses)

Shortage = available < required next month. Features use only information known in the current month. Split by time: train 2000-2020, validation = last 15% of training period (used to tune tree depth and pick the model), test 2020-2026 (used once).

### Water (train 6,960 rows, test 2,340 rows, 24% of test rows are shortages; tree depth 8; selected: Decision Tree)

| Model | Accuracy | Precision | Recall | F1 | AUC | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|
| Decision Tree | 0.92 | 0.80 | 0.90 | 0.85 | 0.97 | 511 | 130 | 57 | 1642 |
| Naive Bayes | 0.62 | 0.38 | 0.92 | 0.54 | 0.85 | 520 | 836 | 48 | 936 |
| Baseline (deficit now) | 0.85 | 0.69 | 0.70 | 0.70 | - | 398 | 179 | 170 | 1593 |

Most important features (Decision Tree): coverage (0.71), month (0.12), rain_3m (0.07), groundwater_level_m (0.06), reservoir_pct (0.02)

### Food (train 6,960 rows, test 2,340 rows, 18% of test rows are shortages; tree depth 6; selected: Decision Tree)

| Model | Accuracy | Precision | Recall | F1 | AUC | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|
| Decision Tree | 0.96 | 0.84 | 0.94 | 0.89 | 0.98 | 384 | 72 | 25 | 1859 |
| Naive Bayes | 0.87 | 0.63 | 0.59 | 0.61 | 0.92 | 242 | 145 | 167 | 1786 |
| Baseline (deficit now) | 0.88 | 0.66 | 0.65 | 0.65 | - | 264 | 136 | 145 | 1795 |

Most important features (Decision Tree): coverage (0.76), balance (0.07), production_t (0.06), avail_change (0.05), month (0.03)

Note: scores are high partly because the simulation has clear rules for the models to find. Treat them as proof that the pipeline is correct, not as real-world accuracy.