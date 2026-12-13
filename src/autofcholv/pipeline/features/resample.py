import numpy as np
import pandas as pd

from autofcholv.config.config import Config, ensure_config
from autofcholv.utils.indicators import EPS, get_atr


def get_1D_data(df: pd.DataFrame, config: Config | None = None) -> pd.DataFrame:
    config = ensure_config(config)
    tmp_data = df.copy()
    tmp_data["day_high"] = tmp_data["High"]
    tmp_data["day_low"] = tmp_data["Low"]
    tmp_data["day_close"] = tmp_data["Close"]
    tmp_data["day_open"] = tmp_data["Open"]
    tmp_data["day_volume"] = tmp_data["Volume"]
    daily_data = tmp_data.resample("D").agg(
        {
            "day_high": "max",
            "day_low": "min",
            "day_close": "last",
            "day_open": "first",
            "day_volume": "sum",
        }
    )
    daily_data.dropna(subset=["day_high"], inplace=True)
    daily_data["day_pivot"] = (
        daily_data["day_high"] + daily_data["day_low"] + daily_data["day_close"]
    ) / 3
    daily_data["prev_day_close"] = daily_data["day_close"].shift(1)
    daily_data["prev_day_open"] = daily_data["day_open"].shift(1)
    daily_data["prev_day_high"] = daily_data["day_high"].shift(1)
    daily_data["prev_day_low"] = daily_data["day_low"].shift(1)
    daily_data["prev_day_volume"] = daily_data["day_volume"].shift(1)
    daily_data["prev_day_pivot"] = daily_data["day_pivot"].shift(1)
    daily_data["prev_day_r1"] = (
        2.0 * daily_data["prev_day_pivot"] - daily_data["prev_day_low"]
    )
    daily_data["prev_day_s1"] = (
        2.0 * daily_data["prev_day_pivot"] - daily_data["prev_day_high"]
    )

    day_ema20 = daily_data["day_close"].ewm(span=20, adjust=False, min_periods=1).mean()
    day_bias = pd.Series(
        np.where(
            daily_data["day_close"] > day_ema20,
            1,
            np.where(daily_data["day_close"] < day_ema20, -1, 0),
        ),
        index=daily_data.index,
        dtype=float,
    )
    streak_groups = day_bias.ne(day_bias.shift(1)).cumsum()
    raw_streak = day_bias.groupby(streak_groups).cumcount() + 1
    day_bias_streak = pd.Series(
        np.where(day_bias == 0, 0.0, day_bias * raw_streak),
        index=daily_data.index,
        dtype=float,
    )

    daily_data["prev_day_ema20"] = day_ema20.shift(1)
    daily_data["prev_day_ema20_bias"] = day_bias.shift(1)
    daily_data["prev_day_close_vs_ema20_pct"] = (
        daily_data["prev_day_close"] - daily_data["prev_day_ema20"]
    ) / (daily_data["prev_day_ema20"].abs() + EPS)
    prev_day_ema20_lag1 = daily_data["prev_day_ema20"].shift(1)
    daily_data["prev_day_ema20_slope_pct"] = (
        daily_data["prev_day_ema20"] - prev_day_ema20_lag1
    ) / (prev_day_ema20_lag1.abs() + EPS)
    daily_data["prev_day_bias_streak"] = day_bias_streak.shift(1)

    return daily_data[
        [
            "prev_day_close",
            "prev_day_open",
            "prev_day_high",
            "prev_day_low",
            "prev_day_volume",
            "prev_day_pivot",
            "prev_day_r1",
            "prev_day_s1",
            "prev_day_ema20",
            "prev_day_ema20_bias",
            "prev_day_close_vs_ema20_pct",
            "prev_day_ema20_slope_pct",
            "prev_day_bias_streak",
        ]
    ]


def _get_htf_data(
    df: pd.DataFrame, freq: str, prefix: str, delta: pd.Timedelta, config: Config | None = None
) -> pd.DataFrame:
    config = ensure_config(config)
    tmp_data = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    htf = tmp_data.resample(freq).agg(
        {
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
            "Volume": "sum",
        }
    ).dropna(subset=["High"])

    if htf.empty:
        cols = [
            f"{prefix}_open",
            f"{prefix}_high",
            f"{prefix}_low",
            f"{prefix}_close",
            f"{prefix}_volume",
            f"{prefix}_pivot",
            f"{prefix}_r1",
            f"{prefix}_s1",
            f"{prefix}_return",
        ]
        return pd.DataFrame(columns=cols, index=df.index)

    htf["pivot"] = (htf["High"] + htf["Low"] + htf["Close"]) / 3.0
    htf["r1"] = 2.0 * htf["pivot"] - htf["Low"]
    htf["s1"] = 2.0 * htf["pivot"] - htf["High"]
    htf["return"] = (htf["Close"] - htf["Open"]) / htf["Open"].replace(0, np.nan)

    # Shift completion timestamp by delta so that bar starting at T completes at T + delta
    htf.index = htf.index + delta

    htf = htf.rename(
        columns={
            "Open": f"{prefix}_open",
            "High": f"{prefix}_high",
            "Low": f"{prefix}_low",
            "Close": f"{prefix}_close",
            "Volume": f"{prefix}_volume",
            "pivot": f"{prefix}_pivot",
            "r1": f"{prefix}_r1",
            "s1": f"{prefix}_s1",
            "return": f"{prefix}_return",
        }
    )

    cols = [
        f"{prefix}_open",
        f"{prefix}_high",
        f"{prefix}_low",
        f"{prefix}_close",
        f"{prefix}_volume",
        f"{prefix}_pivot",
        f"{prefix}_r1",
        f"{prefix}_s1",
        f"{prefix}_return",
    ]
    return htf[cols]


def extract_features(df: pd.DataFrame, config: Config) -> pd.DataFrame:
    daily_data = get_1D_data(df, config)
    data = df.copy()
    data = data.assign(time_d=pd.PeriodIndex(data.index, freq="1D").to_timestamp())

    merged_data = pd.merge(data, daily_data, left_on="time_d", right_index=True, how="left")
    merged_data = merged_data.drop(columns=["time_d"])
    merged_data.index = data.index

    atr_14 = get_atr(merged_data, 14)
    merged_data["close_vs_prev_day_ema20_atr"] = (
        merged_data["Close"] - merged_data["prev_day_ema20"]
    ) / (atr_14 + EPS)
    merged_data["close_vs_prev_day_close_atr"] = (
        merged_data["Close"] - merged_data["prev_day_close"]
    ) / (atr_14 + EPS)

    # Resample Higher Timeframe Features (15m, 30m, 1H)
    for freq, prefix, delta in [
        ("15min", "prev_15m", pd.Timedelta(minutes=15)),
        ("30min", "prev_30m", pd.Timedelta(minutes=30)),
        ("1h", "prev_1h", pd.Timedelta(hours=1)),
    ]:
        htf_df = _get_htf_data(df, freq, prefix, delta, config)
        if not htf_df.empty:
            merged_data = pd.merge_asof(
                merged_data,
                htf_df,
                left_index=True,
                right_index=True,
                direction="backward",
            )
        else:
            for col in htf_df.columns:
                merged_data[col] = np.nan

    return merged_data

