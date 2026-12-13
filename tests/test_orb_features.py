import numpy as np
import pandas as pd

from autofcholv.config.config import Config, _config_from_mapping
from autofcholv.pipeline.feature_engineering import get_feature_steps
from autofcholv.pipeline.features.candlestick import extract_features as extract_candlestick
from autofcholv.pipeline.features.close import extract_features as extract_close
from autofcholv.pipeline.features.orb import extract_features as extract_orb
from autofcholv.pipeline.features.price import extract_features as extract_price
from autofcholv.pipeline.features.resample import extract_features as extract_resample
from autofcholv.pipeline.features.time import extract_features as extract_time
from autofcholv.pipeline.features.trend import extract_features as extract_trend


def _make_multiday_intraday_df() -> pd.DataFrame:
    """Create a 2-day 5m synthetic intraday OHLCV dataset with known ORB levels."""
    day1 = pd.date_range("2026-01-05 09:00:00", periods=6, freq="5min")
    day2 = pd.date_range("2026-01-06 09:00:00", periods=6, freq="5min")
    idx = day1.append(day2)

    # Day 1: ORB(2) High = max(102, 104) = 104, Low = min(99, 100) = 99
    # Bar 2 breaks up (Close=105), Bar 3 stays up (Close=106), Bar 4 inside, Bar 5 breaks down (Close=98)
    # Day 2: ORB(2) High = max(112, 111) = 112, Low = min(109, 108) = 108
    # Bar 2 breaks down (Close=107), Bar 3 breaks down again (Close=106), Bar 4/5 inside
    data = {
        "Open":  [100.0, 101.0, 103.0, 105.0, 102.0, 100.0, 110.0, 110.0, 109.0, 107.0, 109.0, 110.0],
        "High":  [102.0, 104.0, 106.0, 107.0, 103.5, 100.5, 112.0, 111.0, 109.5, 107.5, 111.0, 111.5],
        "Low":   [ 99.0, 100.0, 102.5, 104.5, 101.0,  97.5, 109.0, 108.0, 106.5, 105.5, 108.5, 109.5],
        "Close": [101.0, 103.0, 105.0, 106.0, 102.0,  98.0, 110.5, 109.0, 107.0, 106.0, 110.0, 110.5],
        "Volume":[1000.0] * 12,
    }
    df = pd.DataFrame(data, index=idx)
    df.index.name = "Date"
    return df


def test_time_features_bar_in_day_and_minutes_to_close():
    df = _make_multiday_intraday_df()
    res = extract_time(df.copy(), Config())

    assert "bar_in_day" in res.columns
    assert "minutes_to_close" in res.columns
    assert list(res["bar_in_day"]) == [0, 1, 2, 3, 4, 5, 0, 1, 2, 3, 4, 5]
    # 09:00 -> (14*60+25) - (9*60) = 325 minutes to 14:25
    assert res["minutes_to_close"].iloc[0] == 325
    assert res["minutes_to_close"].iloc[1] == 320


def test_candlestick_body_atr_ratio():
    df = _make_multiday_intraday_df()
    res = extract_candlestick(df.copy(), Config())

    assert "body_atr_ratio" in res.columns
    assert np.isfinite(res["body_atr_ratio"]).all()
    # Positive body -> positive ratio; negative body -> negative ratio
    assert res["body_atr_ratio"].iloc[0] > 0
    assert res["body_atr_ratio"].iloc[5] < 0


def test_trend_close_vs_ema55_atr_and_slope():
    idx = pd.date_range("2026-01-05 09:00:00", periods=80, freq="5min")
    close = np.linspace(100.0, 120.0, len(idx))
    df = pd.DataFrame(
        {
            "Open": close - 0.2,
            "High": close + 0.5,
            "Low": close - 0.5,
            "Close": close,
            "Volume": np.full(len(idx), 1000.0),
        },
        index=idx,
    )
    res = extract_trend(df.copy(), Config())

    assert "close_vs_ema55_atr" in res.columns
    assert "ema55_slope_atr" in res.columns
    # Strictly rising prices after warmup -> positive distance and positive slope
    assert (res["close_vs_ema55_atr"].iloc[60:] > 0).all()
    assert (res["ema55_slope_atr"].iloc[60:] > 0).all()


def test_orb_features_values_and_multiday_reset():
    df = _make_multiday_intraday_df()
    cfg = Config(orb_window=2)
    res = extract_time(df.copy(), cfg)
    res = extract_orb(res, cfg)

    expected_cols = [
        "orb_high",
        "orb_low",
        "orb_is_ready",
        "orb_width_atr",
        "orb_dist_high_atr",
        "orb_dist_low_atr",
        "orb_pos",
        "orb_dist_high_delta_1",
        "orb_dist_low_delta_1",
        "orb_break_up_count",
        "orb_break_down_count",
        "orb_is_first_break_up",
        "orb_is_first_break_down",
    ]
    for col in expected_cols:
        assert col in res.columns, f"Missing column {col}"

    # Day 1 ORB values (strictly causal: bar 0 only sees bar 0)
    assert res["orb_high"].iloc[0] == 102.0
    assert res["orb_low"].iloc[0] == 99.0
    assert list(res["orb_high"].iloc[1:6]) == [104.0] * 5
    assert list(res["orb_low"].iloc[1:6]) == [99.0] * 5

    # Day 2 resets cleanly
    assert res["orb_high"].iloc[6] == 112.0
    assert res["orb_low"].iloc[6] == 109.0
    assert list(res["orb_high"].iloc[7:12]) == [112.0] * 5
    assert list(res["orb_low"].iloc[7:12]) == [108.0] * 5

    # Ready flags
    assert list(res["orb_is_ready"]) == [
        False, False, True, True, True, True,
        False, False, True, True, True, True,
    ]

    # Breakout counts and first-break flags
    assert list(res["orb_break_up_count"]) == [0, 0, 1, 2, 2, 2, 0, 0, 0, 0, 0, 0]
    assert list(res["orb_break_down_count"]) == [0, 0, 0, 0, 0, 1, 0, 0, 1, 2, 2, 2]
    assert list(res["orb_is_first_break_up"]) == [
        False, False, True, False, False, False,
        False, False, False, False, False, False,
    ]
    assert list(res["orb_is_first_break_down"]) == [
        False, False, False, False, False, True,
        False, False, True, False, False, False,
    ]

    # Sign checks for normalized distances
    assert res["orb_dist_high_atr"].iloc[2] > 0
    assert res["orb_pos"].iloc[2] > 1.0
    assert res["orb_dist_low_atr"].iloc[8] < 0
    assert res["orb_pos"].iloc[8] < 0.0
    # Delta resets to 0 on bar 0 of each day
    assert res["orb_dist_high_delta_1"].iloc[0] == 0.0
    assert res["orb_dist_high_delta_1"].iloc[6] == 0.0


def test_orb_no_lookahead_leakage():
    df_orig = _make_multiday_intraday_df()
    df_mut = df_orig.copy()
    # Mutate bar 1 dramatically; bar 0 ORB values MUST remain identical
    df_mut.iloc[1, df_mut.columns.get_loc("High")] = 999.0
    df_mut.iloc[1, df_mut.columns.get_loc("Low")] = 1.0

    cfg = Config(orb_window=2)
    res_orig = extract_orb(df_orig.copy(), cfg)
    res_mut = extract_orb(df_mut.copy(), cfg)

    assert res_orig["orb_high"].iloc[0] == res_mut["orb_high"].iloc[0]
    assert res_orig["orb_low"].iloc[0] == res_mut["orb_low"].iloc[0]
    assert res_orig["orb_dist_high_atr"].iloc[0] == res_mut["orb_dist_high_atr"].iloc[0]


def test_orb_config_and_disable_module():
    cfg = _config_from_mapping({"ORB_WINDOW": 4, "DISABLE_MODULES": ["orb"]})
    assert cfg.orb_window == 4
    step_names = [name for name, _ in get_feature_steps(cfg)]
    assert "orb_features" not in step_names

    default_steps = [name for name, _ in get_feature_steps(Config())]
    assert "orb_features" in default_steps


def test_daily_ema20_features_weekend_safe_and_no_leakage():
    # Fri 2026-01-02 -> Mon 2026-01-05 (skips Sat/Sun) -> Tue 2026-01-06 -> Wed 2026-01-07
    # Mon close jumps up, Tue jumps up, Wed drops sharply
    days = [
        ("2026-01-02", 100.0),
        ("2026-01-05", 105.0),
        ("2026-01-06", 110.0),
        ("2026-01-07", 95.0),
    ]
    frames = []
    for day_str, base in days:
        idx = pd.date_range(f"{day_str} 09:00:00", periods=4, freq="5min")
        close = np.array([base - 0.5, base, base + 0.2, base])
        frames.append(
            pd.DataFrame(
                {
                    "Open": close - 0.2,
                    "High": close + 0.5,
                    "Low": close - 0.5,
                    "Close": close,
                    "Volume": np.full(4, 1000.0),
                },
                index=idx,
            )
        )
    df = pd.concat(frames)
    df.index.name = "Date"

    res = extract_resample(df.copy(), Config())

    expected_cols = [
        "prev_day_ema20",
        "prev_day_ema20_bias",
        "prev_day_close_vs_ema20_pct",
        "prev_day_ema20_slope_pct",
        "prev_day_bias_streak",
        "close_vs_prev_day_ema20_atr",
        "close_vs_prev_day_close_atr",
    ]
    for col in expected_cols:
        assert col in res.columns, f"Missing column {col}"

    # Monday (rows 4..7) MUST receive Friday's completed daily EMA20 (not NaN from Sunday!)
    mon_rows = res.loc["2026-01-05"]
    assert mon_rows["prev_day_ema20"].notna().all()
    assert np.allclose(mon_rows["prev_day_ema20"], 100.0)
    assert (mon_rows["prev_day_ema20_bias"] == 0.0).all()

    # Tuesday (rows 8..11) sees Monday (close 105 > ema20) -> bias = +1, streak = +1, slope > 0
    tue_rows = res.loc["2026-01-06"]
    assert (tue_rows["prev_day_ema20_bias"] == 1.0).all()
    assert (tue_rows["prev_day_bias_streak"] == 1.0).all()
    assert (tue_rows["prev_day_close_vs_ema20_pct"] > 0).all()
    assert (tue_rows["prev_day_ema20_slope_pct"] > 0).all()
    assert (tue_rows["close_vs_prev_day_ema20_atr"] > 0).all()

    # Wednesday (rows 12..15) sees Tuesday (2nd consecutive up day) -> streak = +2
    wed_rows = res.loc["2026-01-07"]
    assert (wed_rows["prev_day_ema20_bias"] == 1.0).all()
    assert (wed_rows["prev_day_bias_streak"] == 2.0).all()
    # Even though Wed intraday Close dropped to 95, prev_day_ema20_bias must NOT leak Wed's close!
    assert (wed_rows["close_vs_prev_day_close_atr"] < 0).all()

    # Strict no-leakage check: mutating Wednesday's last bar must NOT alter Wednesday's prev_day_ema20*
    df_mut = df.copy()
    df_mut.loc["2026-01-07 09:15:00", "Close"] = 500.0
    res_mut = extract_resample(df_mut, Config())
    assert np.allclose(
        res.loc["2026-01-07", "prev_day_ema20"],
        res_mut.loc["2026-01-07", "prev_day_ema20"],
    )
    assert np.allclose(
        res.loc["2026-01-07", "prev_day_ema20_bias"],
        res_mut.loc["2026-01-07", "prev_day_ema20_bias"],
    )


def test_price_session_shelf_morning_lunch_persistence_and_no_leakage():
    # Single full VN session spanning morning (<=11:00), lunch (11:00..12:55), and afternoon (>12:55)
    timestamps = pd.to_datetime([
        "2026-01-05 09:00:00",
        "2026-01-05 10:00:00",
        "2026-01-05 10:55:00",
        "2026-01-05 11:00:00",
        "2026-01-05 11:25:00",
        "2026-01-05 12:55:00",
        "2026-01-05 13:00:00",
        "2026-01-05 13:30:00",
    ])
    df = pd.DataFrame(
        {
            "Open":  [100.0, 101.0, 102.0, 103.0, 102.5, 103.5, 105.0, 106.0],
            "High":  [101.0, 102.5, 103.0, 104.0, 103.5, 104.5, 106.5, 107.0],
            "Low":   [ 99.5, 100.5, 101.5, 102.0, 102.0, 103.0, 104.5, 105.5],
            "Close": [100.5, 102.0, 102.5, 103.5, 103.0, 104.0, 106.0, 106.5],
            "Volume":[1000.0, 1200.0, 1100.0, 1500.0, 900.0, 1300.0, 2000.0, 1800.0],
            "prev_day_close": [99.0] * 8,
        },
        index=timestamps,
    )
    df.index.name = "Date"

    res = extract_price(df.copy(), Config())

    expected_cols = [
        "session_range_pct",
        "opening_gap_pct",
        "volume_shelf_12",
        "volume_shelf_z_12",
        "morning_high",
        "morning_low",
        "morning_is_ready",
        "morning_breakout_up",
        "morning_breakout_down",
        "morning_accept_above_mid",
        "lunch_high",
        "lunch_low",
        "lunch_is_ready",
        "lunch_pos",
        "lunch_breakout_up",
        "lunch_breakout_down",
        "persist_above_open",
        "persist_below_open",
    ]
    for col in expected_cols:
        assert col in res.columns, f"Missing column {col}"

    # Opening gap: (100 - 99) / 99 > 0
    assert np.allclose(res["opening_gap_pct"], (100.0 - 99.0) / 99.0, rtol=1e-6)
    # Morning ready only after 11:00
    assert list(res["morning_is_ready"]) == [False, False, False, False, True, True, True, True]
    # Lunch ready only after 12:55
    assert list(res["lunch_is_ready"]) == [False, False, False, False, False, False, True, True]
    # Morning frozen after 11:00: high=104.0, low=99.5
    assert res["morning_high"].iloc[4] == 104.0
    assert res["morning_low"].iloc[4] == 99.5
    # Lunch frozen after 12:55: high=104.5, low=102.0
    assert res["lunch_high"].iloc[6] == 104.5
    assert res["lunch_low"].iloc[6] == 102.0
    assert res["lunch_breakout_up"].iloc[6] > 0
    # All closes > session_open (100.0) -> persist_above_open == 1.0, persist_below_open == 0.0
    assert (res["persist_above_open"] == 1.0).all()
    assert (res["persist_below_open"] == 0.0).all()
    # Volume shelf z-score positive at afternoon breakout
    assert res["volume_shelf_z_12"].iloc[-1] > 0

    # Strict no-leakage check: mutating 10:55 and 12:55 must NOT affect earlier bars
    df_mut = df.copy()
    df_mut.iloc[2, df_mut.columns.get_loc("High")] = 999.0  # 10:55
    df_mut.iloc[5, df_mut.columns.get_loc("High")] = 888.0  # 12:55
    res_mut = extract_price(df_mut, Config())
    # Bar 0 (09:00) morning_high unaffected by 10:55 mutation
    assert res["morning_high"].iloc[0] == res_mut["morning_high"].iloc[0]
    # Bar 4 (11:25) lunch_high unaffected by 12:55 mutation
    assert res["lunch_high"].iloc[4] == res_mut["lunch_high"].iloc[4]


def test_close_monotonicity_fast_rsi_and_trend_adx42():
    idx = pd.date_range("2026-01-05 09:00:00", periods=100, freq="5min")
    # Strictly linear uptrend -> meso_corr_12 should equal +1.0
    close = np.linspace(100.0, 150.0, len(idx))
    df = pd.DataFrame(
        {
            "Open": close - 0.1,
            "High": close + 0.5,
            "Low": close - 0.5,
            "Close": close,
            "Volume": np.full(len(idx), 1000.0),
        },
        index=idx,
    )
    res_close = extract_close(df.copy(), Config())
    assert "meso_corr_12" in res_close.columns
    assert "micro_ret_3" in res_close.columns
    assert "rsi_5" in res_close.columns
    assert "rsi_8" in res_close.columns
    assert np.allclose(res_close["meso_corr_12"].iloc[11:], 1.0, atol=1e-10)
    assert (res_close["micro_ret_3"].iloc[3:] > 0).all()
    assert (res_close["rsi_5"].iloc[10:] > 90.0).all()
    assert (res_close["rsi_8"].iloc[15:] > 90.0).all()

    res_trend = extract_trend(df.copy(), Config())
    assert "adx_42" in res_trend.columns
    assert res_trend["adx_42"].iloc[-1] > 50.0
