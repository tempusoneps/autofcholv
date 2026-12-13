import pandas as pd
from autofcholv.config.config import Config


def extract_features(df: pd.DataFrame, _config: Config) -> pd.DataFrame:
    """
    Tính toán các features dựa trên cột Date hoặc index

    Args:
        df: DataFrame

    Returns:
        DataFrame gốc được bổ sung cột features mới.
    """
    df['hour'] = df.index.hour
    df['minute'] = df.index.minute
    df['day_of_month'] = df.index.day
    df['month'] = df.index.month
    df['year'] = df.index.year
    df['day_of_week'] = df.index.dayofweek
    df['time_int'] = df['hour'] * 100 + df['minute']
    df["session_progress"] = ((df.hour * 60 + df.minute) - 9 * 60) / (51 * 5)
    df["is_morning"] = (df["time_int"] < 1200)
    df["is_afternoon"] = (df["time_int"] > 1200)
    df["bar_in_day"] = df.groupby(df.index.normalize()).cumcount().astype(int)
    df["minutes_to_close"] = ((14 * 60 + 25) - (df["hour"] * 60 + df["minute"])).astype(int)

    return df
