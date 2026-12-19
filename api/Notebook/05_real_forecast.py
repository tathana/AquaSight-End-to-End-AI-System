"""
05 - Real Forecast Generation (replaces the mock simulator for secchi / chlorophyll_a / tsi)

Reuses the exact methodology already developed and evaluated in model/notebooks/
(02_train_arima.ipynb, 03_train_SVM_chlorophyll.ipynb), applied to the monthly
`api/data/prepared/*.csv` series that actually feeds the live forecast API — since
that is the granularity the dashboard serves (model/data_prepared is a finer-grained
training set; values at matching dates are identical, confirmed before writing this).

- secchi, tsi: per-station ARIMA, restricted grid search (p in 0-2, d from ADF test,
  q in 0-2), selected by AIC, final model refit on the full series, forecast(steps=12).
- chlorophyll_a: per-station SVR (RBF) on lag features (lag=3 for PN01/SK01/TP011,
  lag=6 otherwise; outlier-clipped 5th-95th percentile for those same 3 stations,
  matching 03_train_SVM_chlorophyll.ipynb), grid search C/gamma, final model refit
  on full data, then forecast recursively 12 steps ahead.
- turbidity, salinity, do, ph: no trained model exists for these in this project
  (see README) — left as the existing statistics-based simulation, unchanged.

Output: same file path/schema as before (api/outputs/forecasts/{station}_monthly_forecast.csv),
so forecast_service.py and the web dashboard need no changes to consume it.
"""
import os
import json
import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.stattools import adfuller
from sklearn.svm import SVR
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import ParameterGrid

warnings.filterwarnings("ignore")

PREP_DIR = "../data/prepared"
STATS_DIR = "../data/stats"
OUT_DIR = "../outputs/forecasts"
HORIZON = 12

OUTLIER_CLIP_STATIONS = {"PN01", "SK01", "TP011"}
SHORT_LAG_STATIONS = {"PN01", "SK01", "TP011"}

PHYSICAL_BOUNDS = {
    "secchi": (0, None), "chlorophyll_a": (0, None), "tsi": (30, 80),
    "turbidity": (0, None), "salinity": (0, None), "do": (0, None), "ph": (0, 14),
}
NOISE_FACTOR = {
    "secchi": 0.3, "chlorophyll_a": 0.3, "tsi": 0.25,
    "turbidity": 0.35, "salinity": 0.3, "do": 0.1, "ph": 0.2,
}
MOCK_PARAMETERS = ["turbidity", "salinity", "do", "ph"]


def clamp(value, low=None, high=None):
    if low is not None:
        value = max(value, low)
    if high is not None:
        value = min(value, high)
    return value


def mock_forecast_series(last_value, stats, param, horizon):
    mean, std, trend = stats["mean"], stats["std"], stats["trend"]
    low, high = PHYSICAL_BOUNDS.get(param, (None, None))
    noise_scale = NOISE_FACTOR.get(param, 0.3)
    values, current = [], last_value
    for _ in range(horizon):
        noise = np.random.normal(0, std * noise_scale)
        current = clamp(current + trend + noise, low, high)
        values.append(current)
    return values


def arima_grid_search(series, p_range, d_range, q_range):
    best_aic, best_order = np.inf, None
    for p in p_range:
        for d in d_range:
            for q in q_range:
                try:
                    fit = ARIMA(series, order=(p, d, q)).fit()
                    if fit.aic < best_aic:
                        best_aic, best_order = fit.aic, (p, d, q)
                except Exception:
                    continue
    return best_order, best_aic


def forecast_arima(series, horizon):
    pval = adfuller(series)[1]
    d_range = [0] if pval < 0.05 else [1]
    order, _ = arima_grid_search(series, [0, 1, 2], d_range, [0, 1, 2])
    model = ARIMA(series, order=order).fit()
    return model.forecast(steps=horizon).to_numpy(), order


def create_lag_features(series, lag):
    X, y = [], []
    for i in range(lag, len(series)):
        X.append(series[i - lag:i])
        y.append(series[i])
    return np.array(X), np.array(y)


def svm_grid_search(X_train, y_train, X_val, y_val):
    param_grid = {"C": [1, 10, 100], "gamma": ["scale", 0.1, 0.01], "kernel": ["rbf"]}
    best_rmse, best_params = np.inf, None
    for params in ParameterGrid(param_grid):
        model = SVR(**params)
        model.fit(X_train, y_train)
        rmse = np.sqrt(np.mean((model.predict(X_val) - y_val) ** 2))
        if rmse < best_rmse:
            best_rmse, best_params = rmse, params
    return best_params


def forecast_svm(station, chl_raw, horizon):
    chl = chl_raw.copy()
    if station in OUTLIER_CLIP_STATIONS:
        q_low, q_high = np.percentile(chl_raw, [5, 95])
        chl = np.clip(chl_raw, q_low, q_high)
    lag = 3 if station in SHORT_LAG_STATIONS else 6

    X, y = create_lag_features(chl, lag)
    split = int(len(X) * 0.8)
    X_train, X_val, y_train, y_val = X[:split], X[split:], y[:split], y[split:]

    scaler_X, scaler_y = StandardScaler(), StandardScaler()
    X_train_s = scaler_X.fit_transform(X_train)
    X_val_s = scaler_X.transform(X_val)
    y_train_s = scaler_y.fit_transform(y_train.reshape(-1, 1)).ravel()
    y_val_s = scaler_y.transform(y_val.reshape(-1, 1)).ravel()
    best_params = svm_grid_search(X_train_s, y_train_s, X_val_s, y_val_s)

    # Final model on full data
    scaler_X_full, scaler_y_full = StandardScaler(), StandardScaler()
    X_full_s = scaler_X_full.fit_transform(X)
    y_full_s = scaler_y_full.fit_transform(y.reshape(-1, 1)).ravel()
    model = SVR(**best_params)
    model.fit(X_full_s, y_full_s)

    # Recursive multi-step forecast
    window = list(chl[-lag:])
    preds = []
    for _ in range(horizon):
        x = scaler_X_full.transform(np.array(window[-lag:]).reshape(1, -1))
        pred_s = model.predict(x)[0]
        pred = scaler_y_full.inverse_transform([[pred_s]])[0][0]
        preds.append(pred)
        window.append(pred)
    return np.array(preds), best_params


def main():
    summary = []
    for file in sorted(os.listdir(PREP_DIR)):
        if not file.endswith("_prepared.csv"):
            continue
        station = file.replace("_prepared.csv", "")
        print(f"Processing {station} ...")

        df = pd.read_csv(os.path.join(PREP_DIR, file), parse_dates=["date"], index_col="date")
        with open(os.path.join(STATS_DIR, f"{station}_stats.json")) as f:
            stats_all = json.load(f)

        last_date = df.index.max()
        future_dates = pd.date_range(last_date + pd.offsets.MonthEnd(1), periods=HORIZON, freq="ME")
        forecast_df = pd.DataFrame(index=future_dates)

        secchi_fc, secchi_order = forecast_arima(df["secchi"].dropna(), HORIZON)
        tsi_fc, tsi_order = forecast_arima(df["tsi"].dropna(), HORIZON)
        chl_fc, chl_params = forecast_svm(station, df["chlorophyll_a"].dropna().to_numpy(), HORIZON)

        forecast_df["secchi"] = secchi_fc
        forecast_df["chlorophyll_a"] = chl_fc
        forecast_df["tsi"] = np.clip(tsi_fc, 30, 80)

        for param in MOCK_PARAMETERS:
            if param in df.columns and param in stats_all:
                last_value = df[param].dropna().iloc[-1]
                forecast_df[param] = mock_forecast_series(last_value, stats_all[param], param, HORIZON)

        out_csv = os.path.join(OUT_DIR, f"{station}_monthly_forecast.csv")
        forecast_df.to_csv(out_csv)
        summary.append([station, secchi_order, tsi_order, chl_params])
        print(f"  saved -> {out_csv}  (ARIMA secchi={secchi_order}, tsi={tsi_order}, SVM={chl_params})")

    print("\nDone. Summary:")
    for row in summary:
        print(row)


if __name__ == "__main__":
    main()
