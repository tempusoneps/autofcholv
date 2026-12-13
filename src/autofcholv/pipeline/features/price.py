import numpy as np
import pandas as pd
from autofcholv.config.config import Config


EPS = 1e-8


def extract_features(df: pd.DataFrame, config: Config) -> pd.DataFrame:
    """
    Calculate price-derived features adapted from quant-ohlcv-feature.
    Feature definitions follow price.json.

    Args:
        df: DataFrame

    Returns:
        DataFrame with new features.
    """
    momentum_n = config.momentum_lookback

    typical_price = (df["High"] + df["Low"] + df["Close"]) / 3.0
    weighted_close = (df["High"] + df["Low"] + 2.0 * df["Close"]) / 4.0
    midpoint = (df["High"] + df["Low"]) / 2.0

    df["typical_price"] = typical_price
    df["weighted_close"] = weighted_close
    df["midpoint"] = midpoint
    df["close_vs_mid"] = df["Close"] - midpoint

    # 5-tier rolling median of weighted_close
    df["wc_median_micro"] = weighted_close.rolling(config.micro_lookback).median()
    df["wc_median_short"] = weighted_close.rolling(config.short_lookback).median()
    df["wc_median_medium"] = weighted_close.rolling(config.medium_lookback).median()
    df["wc_median_long"] = weighted_close.rolling(config.long_lookback).median()
    df["wc_median_macro"] = weighted_close.rolling(config.macro_lookback).median()

    typ_fast = typical_price.ewm(span=momentum_n, adjust=False).mean()
    typ_slow = typical_price.ewm(span=momentum_n * 3, adjust=False).mean()
    typ_diff = typ_fast - typ_slow
    typ_diff_mean = typ_diff.rolling(momentum_n, min_periods=1).mean()
    typ_diff_std = typ_diff.rolling(momentum_n, min_periods=2).std()
    df["typical_price_momentum"] = np.where(
        typ_diff_std.abs() > EPS,
        (typ_diff - typ_diff_mean) / typ_diff_std,
        np.nan,
    )

    wc_fast = weighted_close.ewm(span=momentum_n, adjust=False).mean()
    wc_slow = weighted_close.ewm(span=momentum_n * 2, adjust=False).mean()
    df["weighted_close_bias"] = wc_fast / (wc_slow + EPS) - 1.0

    rolling_volume = df["Volume"].rolling(momentum_n, min_periods=1).sum()
    rolling_turnover = (typical_price * df["Volume"]).rolling(momentum_n, min_periods=1).sum()
    rolling_vwap = rolling_turnover / rolling_volume.replace(0.0, np.nan)
    rolling_vwap_ma = rolling_vwap.rolling(momentum_n, min_periods=1).mean()

    df["rolling_vwap"] = rolling_vwap
    df["vwap_bias"] = rolling_vwap / (rolling_vwap_ma + EPS) - 1.0
    df["close_to_vwap"] = df["Close"] / (rolling_vwap + EPS) - 1.0

    rolling_vwap_min = rolling_vwap.rolling(momentum_n, min_periods=1).min()
    rolling_vwap_max = rolling_vwap.rolling(momentum_n, min_periods=1).max()
    df["vwap_range_position"] = (rolling_vwap - rolling_vwap_min) / (
        rolling_vwap_max - rolling_vwap_min + EPS
    )
    df["vwap_to_high"] = rolling_vwap / (df["High"] + EPS) - 1.0
    df["vwap_to_low"] = rolling_vwap / (df["Low"] + EPS) - 1.0
    df["close_ma_price"] = df["Close"].rolling(momentum_n, min_periods=1).mean()
    df["typical_to_vwap"] = typical_price / (rolling_vwap + EPS) - 1.0

    df = df.copy()

    rolling_volume = df["Volume"].rolling(momentum_n, min_periods=1).sum()
    rolling_turnover = ((df["High"] + df["Low"] + df["Close"]) / 3.0 * df["Volume"]).rolling(momentum_n, min_periods=1).sum()
    avg_price = rolling_turnover / rolling_volume.replace(0.0, np.nan)
    avg_price_min = avg_price.rolling(momentum_n, min_periods=1).min()
    avg_price_max = avg_price.rolling(momentum_n, min_periods=1).max()
    df["avgprice"] = (avg_price - avg_price_min) / (avg_price_max - avg_price_min + EPS)
    df["avgpricetohigh"] = avg_price / (df["High"] + EPS) - 1.0
    df["avgpricetolow"] = avg_price / (df["Low"] + EPS) - 1.0
    df["lowprice"] = df["Close"].rolling(momentum_n, min_periods=1).mean()
    df["typ"] = (df["Close"] + df["High"] + df["Low"]) / 3.0
    rolling_vwap = avg_price
    df["vwap_signal"] = df["typ"] / (rolling_vwap + EPS) - 1.0
    wc = (df["High"] + df["Low"] + 2.0 * df["Close"]) / 4.0
    df["wc"] = wc.ewm(span=momentum_n, adjust=False).mean() / (wc.ewm(span=momentum_n * 2, adjust=False).mean() + EPS) - 1.0


    vad = (df["Close"] - df["Open"]) / (df["High"] - df["Low"] + EPS) * df["Volume"]
    df["wvad"] = vad.rolling(momentum_n, min_periods=1).sum() / (vad.rolling(momentum_n, min_periods=1).max() - vad.rolling(momentum_n, min_periods=1).min() + EPS)

    vwap_proxy = rolling_turnover / (rolling_volume + EPS)
    vwap_ma = vwap_proxy.rolling(momentum_n, min_periods=1).mean()
    df["vwap_bias"] = vwap_proxy / (vwap_ma + EPS) - 1.0


    trade_date = pd.Series(df.index.normalize(), index=df.index)
    grouped = df.groupby(trade_date)
    open_range_high = grouped["High"].transform(lambda s: s.iloc[:2].max())
    open_range_low = grouped["Low"].transform(lambda s: s.iloc[:2].min())
    df["open_range_high_2"] = open_range_high
    df["open_range_low_2"] = open_range_low
    df["session_open"] = grouped["Open"].transform("first")

    session_high = grouped["High"].cummax()
    session_low = grouped["Low"].cummin()
    df["session_high_shift1"] = session_high.groupby(trade_date).shift(1)
    df["session_low_shift1"] = session_low.groupby(trade_date).shift(1)
    session_range = session_high - session_low
    shifted_range = (df["session_high_shift1"] - df["session_low_shift1"]).replace(0, np.nan)
    df["close_vs_session_range"] = (df["Close"] - df["session_low_shift1"]) / shifted_range
    df["session_range_pct"] = 100.0 * session_range / df["session_open"].replace(0, np.nan)
    df["session_body_pct"] = 100.0 * (df["Close"] - df["session_open"]) / df["session_open"].replace(0, np.nan)

    if "prev_day_high" in df.columns and "prev_day_low" in df.columns:
        prev_range = (df["prev_day_high"] - df["prev_day_low"]).replace(0, np.nan)
        df["session_body_rate"] = (df["Close"] - df["session_open"]) / prev_range
    if "prev_day_close" in df.columns:
        df["session_mom_y"] = (
            100.0 * (df["Close"] - df["prev_day_close"]) / df["prev_day_close"].replace(0, np.nan)
        )
        df["mom_y"] = (
            100.0 * (df["Close"] - df["prev_day_close"]) / df["prev_day_close"].replace(0, np.nan)
        )

    pv = df["Close"] * df["Volume"]
    pv2 = df["Close"].pow(2) * df["Volume"]
    cum_vol = grouped["Volume"].cumsum().replace(0, np.nan)
    session_vwap = pv.groupby(trade_date).cumsum() / cum_vol
    vwap_var = pv2.groupby(trade_date).cumsum() / cum_vol - session_vwap.pow(2)
    df["session_vwap"] = session_vwap
    df["session_vwap_std"] = vwap_var.clip(lower=0).pow(0.5)
    df["session_vwap_upper_1_5"] = df["session_vwap"] + 1.5 * df["session_vwap_std"]
    df["session_vwap_lower_1_5"] = df["session_vwap"] - 1.5 * df["session_vwap_std"]
    df["session_vwap_z"] = (df["Close"] - df["session_vwap"]) / df["session_vwap_std"].replace(0, np.nan)
    df["session_vwap_dev_pct"] = 100.0 * (df["Close"] - df["session_vwap"]) / df["Close"].replace(0, np.nan)

    # Intraday session range pct (strictly causal)
    session_high_curr = grouped["High"].cummax()
    session_low_curr = grouped["Low"].cummin()
    df["session_range_pct"] = (session_high_curr - session_low_curr) / (
        df["session_open"].abs() + EPS
    )

    # Opening gap vs previous trading day close
    if "prev_day_close" in df.columns:
        df["opening_gap_pct"] = (df["session_open"] - df["prev_day_close"]) / (
            df["prev_day_close"].abs() + EPS
        )
    else:
        df["opening_gap_pct"] = np.nan

    # Rolling 12-bar volume shelf and z-score (strictly causal)
    shelf_len = 12
    rolling_vol = df["Volume"].rolling(shelf_len, min_periods=1).sum().replace(0, np.nan)
    rolling_pv = pv.rolling(shelf_len, min_periods=1).sum()
    rolling_pv2 = pv2.rolling(shelf_len, min_periods=1).sum()
    volume_shelf = rolling_pv / rolling_vol
    shelf_var = (rolling_pv2 / rolling_vol) - volume_shelf.pow(2)
    shelf_std = shelf_var.clip(lower=0).pow(0.5)
    df["volume_shelf_12"] = volume_shelf
    df["volume_shelf_z_12"] = (df["Close"] - volume_shelf) / shelf_std.replace(0, np.nan)

    # Strictly causal intraday Morning Range (<= 11:00) and Acceptance
    time_int = (
        df["time_int"]
        if "time_int" in df.columns
        else (df.index.hour * 100 + df.index.minute)
    )
    is_morning_window = time_int <= 1100
    morning_high = (
        df["High"].where(is_morning_window).groupby(trade_date).cummax().groupby(trade_date).ffill()
    )
    morning_low = (
        df["Low"].where(is_morning_window).groupby(trade_date).cummin().groupby(trade_date).ffill()
    )
    morning_range = (morning_high - morning_low).replace(0, np.nan)
    morning_mid = (morning_high + morning_low) / 2.0
    above_morning_mid = (df["Close"] > morning_mid).astype(float)
    df["morning_high"] = morning_high
    df["morning_low"] = morning_low
    df["morning_is_ready"] = (time_int > 1100).astype(bool)
    df["morning_breakout_up"] = (df["Close"] - morning_high) / (morning_range + EPS)
    df["morning_breakout_down"] = (df["Close"] - morning_low) / (morning_range + EPS)
    df["morning_accept_above_mid"] = (
        above_morning_mid.groupby(trade_date)
        .transform(lambda s: s.rolling(4, min_periods=1).mean())
    )

    # Strictly causal intraday Lunch Range (11:00 - 12:55)
    is_lunch_window = (time_int >= 1100) & (time_int <= 1255)
    lunch_high = (
        df["High"].where(is_lunch_window).groupby(trade_date).cummax().groupby(trade_date).ffill()
    )
    lunch_low = (
        df["Low"].where(is_lunch_window).groupby(trade_date).cummin().groupby(trade_date).ffill()
    )
    lunch_range = (lunch_high - lunch_low).replace(0, np.nan)
    df["lunch_high"] = lunch_high
    df["lunch_low"] = lunch_low
    df["lunch_is_ready"] = (time_int > 1255).astype(bool)
    df["lunch_pos"] = (df["Close"] - lunch_low) / (lunch_range + EPS)
    df["lunch_breakout_up"] = (df["Close"] - lunch_high) / (lunch_range + EPS)
    df["lunch_breakout_down"] = (df["Close"] - lunch_low) / (lunch_range + EPS)

    # Intraday persistence relative to session_open (strictly causal)
    persist_window = max(1, int(config.micro_lookback))
    above_open = (df["Close"] > df["session_open"]).astype(float)
    below_open = (df["Close"] < df["session_open"]).astype(float)
    df["persist_above_open"] = (
        above_open.groupby(trade_date)
        .transform(lambda s: s.rolling(persist_window, min_periods=1).mean())
    )
    df["persist_below_open"] = (
        below_open.groupby(trade_date)
        .transform(lambda s: s.rolling(persist_window, min_periods=1).mean())
    )

    return df
