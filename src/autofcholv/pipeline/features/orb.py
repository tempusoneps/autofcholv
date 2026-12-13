import pandas as pd
from autofcholv.config.config import Config
from autofcholv.utils.indicators import EPS, get_atr


def extract_features(df: pd.DataFrame, config: Config) -> pd.DataFrame:
    """
    Calculate leak-free intraday Opening Range Breakout (ORB) features.
    """
    window = max(1, int(getattr(config, "orb_window", 2)))
    trade_date = df.index.normalize()
    bar_in_day = (
        df["bar_in_day"]
        if "bar_in_day" in df.columns
        else df.groupby(trade_date).cumcount()
    )

    is_orb_window = bar_in_day < window
    orb_high = (
        df["High"]
        .where(is_orb_window)
        .groupby(trade_date)
        .cummax()
        .groupby(trade_date)
        .ffill()
    )
    orb_low = (
        df["Low"]
        .where(is_orb_window)
        .groupby(trade_date)
        .cummin()
        .groupby(trade_date)
        .ffill()
    )

    atr_14 = get_atr(df, 14)
    orb_width = orb_high - orb_low
    orb_is_ready = bar_in_day >= window

    df["orb_high"] = orb_high
    df["orb_low"] = orb_low
    df["orb_is_ready"] = orb_is_ready.astype(bool)
    df["orb_width_atr"] = orb_width / (atr_14 + EPS)
    df["orb_dist_high_atr"] = (df["Close"] - orb_high) / (atr_14 + EPS)
    df["orb_dist_low_atr"] = (df["Close"] - orb_low) / (atr_14 + EPS)
    df["orb_pos"] = (df["Close"] - orb_low) / (orb_width + EPS)
    df["orb_dist_high_delta_1"] = (
        df["orb_dist_high_atr"].groupby(trade_date).diff().fillna(0.0)
    )
    df["orb_dist_low_delta_1"] = (
        df["orb_dist_low_atr"].groupby(trade_date).diff().fillna(0.0)
    )

    break_up = orb_is_ready & (df["Close"] > orb_high)
    break_down = orb_is_ready & (df["Close"] < orb_low)
    df["orb_break_up_count"] = break_up.astype(int).groupby(trade_date).cumsum()
    df["orb_break_down_count"] = break_down.astype(int).groupby(trade_date).cumsum()
    df["orb_is_first_break_up"] = (break_up & (df["orb_break_up_count"] == 1)).astype(bool)
    df["orb_is_first_break_down"] = (break_down & (df["orb_break_down_count"] == 1)).astype(bool)

    return df
