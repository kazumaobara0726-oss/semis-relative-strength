import numpy as np
import pandas as pd
import pytest

from rs.scoring import EARN, LOSS, WIN, Params, RuleState, regress, score_series, window_days

P = Params()


def run(zs, sox=None):
    st = RuleState(P)
    sox = sox or [1.0] * len(zs)
    return [st.step(z, m) for z, m in zip(zs, sox)]


def test_consistent_winner_example():
    # 話し合いの例: 強さ0.5で5日連続の勝ち → 0.5×(1+1.5+2+2.5+3) = 5.0
    out = run([0.5] * 5)
    assert out[-1]["score"] == pytest.approx(5.0)
    assert [o["streak"] for o in out] == [1, 2, 3, 4, 5]


def test_volatile_example():
    # 強さ 2.0, -0.2, 1.5, -0.125, 0.75 → 3.925（毎回連続が途切れるので倍率は×1）
    out = run([2.0, -0.2, 1.5, -0.125, 0.75])
    assert out[-1]["score"] == pytest.approx(3.925)


def test_streak_multiplier_caps_at_3():
    out = run([1.0] * 7)
    assert [o["pts"] for o in out] == pytest.approx([1, 1.5, 2, 2.5, 3, 3, 3])


def test_only_last_5_days_count():
    # 6日目には1日目の点数が外れる
    out = run([1.0] * 6)
    assert out[4]["score"] == pytest.approx(10.0)
    assert out[5]["score"] == pytest.approx(1.5 + 2 + 2.5 + 3 + 3)


def test_sox_down_day_doubles_win():
    out = run([1.0], sox=[-2.0])
    assert out[0]["pts"] == pytest.approx(2.0)


def test_down_day_does_not_double_loss():
    out = run([-1.0], sox=[-2.0])
    assert out[0]["pts"] == pytest.approx(-1.0)


def test_single_loss_deducts_and_resets_streak():
    out = run([1.0, 1.0, -0.5, 1.0])
    assert out[2]["score"] == pytest.approx(1 + 1.5 - 0.5)
    assert out[3]["pts"] == pytest.approx(1.0)        # 連続日数は1に戻る
    assert out[3]["score"] == pytest.approx(1 + 1.5 - 0.5 + 1)


def test_two_losses_reset():
    out = run([1.0, 1.0, -0.5, -0.5, 0.8])
    assert out[3]["reset"] and out[3]["score"] == 0.0
    assert out[4]["score"] == pytest.approx(0.8)


def test_continued_losses_stay_zero():
    out = run([1.0, -0.5, -0.5, -1.0, -2.0])
    assert [o["score"] for o in out[2:]] == [0.0, 0.0, 0.0]


def test_negative_score_allowed():
    out = run([-0.5, -0.5, 0.5, -2.0])
    assert out[-1]["score"] == pytest.approx(-1.5)


def test_regress_recovers_beta():
    rng = np.random.default_rng(0)
    x = rng.normal(0, 2, 60)
    y = 1.8 * x + 0.3 + rng.normal(0, 1, 60)
    beta, sigma = regress(y, x, 0.5)
    assert beta == pytest.approx(1.8, abs=0.15)
    assert sigma == pytest.approx(1.0, abs=0.25)


def test_regress_sigma_floor():
    x = np.linspace(-2, 2, 30)
    beta, sigma = regress(2 * x, x, 0.5)
    assert beta == pytest.approx(2.0) and sigma == 0.5


def _series(n=40, seed=1):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-01-01", periods=n)
    m = pd.Series(rng.normal(0, 2, n), index=dates)
    r = 1.5 * m + rng.normal(0, 1, n)
    return dates, r, m


def test_alpha_is_not_subtracted():
    # 毎日 +1% ずつ SOX を上回る（β=1, 一定の上乗せ）銘柄は、毎日「勝ち」になる
    dates = pd.bdate_range("2026-01-01", periods=40)
    rng = np.random.default_rng(2)
    m = pd.Series(rng.normal(0, 2, 40), index=dates)
    r = m + 1.0 + rng.normal(0, 0.05, 40)
    df = score_series(r, m, p=P)
    scored = df[df["status"].isin([WIN, LOSS])]
    assert (scored["status"] == WIN).all()


def test_earnings_day_is_skipped():
    dates, r, m = _series()
    d = dates[30]
    base = score_series(r, m, p=P)
    skip = score_series(r, m, excluded={d}, p=P)
    assert skip.loc[d, "status"] == EARN
    assert np.isnan(skip.loc[d, "pts"])
    # 決算日のスコアは前日のまま
    assert skip.loc[d, "score"] == skip.loc[dates[29], "score"]
    # 決算日の値動きはβの推定にも使わない → 翌日以降のβが変わる
    assert skip.loc[dates[31], "beta"] != base.loc[dates[31], "beta"]


def test_uses_only_previous_days():
    # 当日の値を変えても、当日のβは変わらない
    dates, r, m = _series()
    a = score_series(r, m, p=P)
    r2 = r.copy()
    r2.iloc[-1] += 10
    b = score_series(r2, m, p=P)
    assert a["beta"].iloc[-1] == b["beta"].iloc[-1]


def test_window_days_marks_reset_and_earnings():
    dates, r, m = _series(n=40)
    df = score_series(r, m, excluded={dates[-2]}, p=P)
    w = window_days(df, P)
    assert sum(1 for x in w if x["status"] != EARN) == 5
    assert any(x["status"] == EARN for x in w)
    last = df.iloc[-1]
    assert sum(x["pts"] for x in w if x["counted"]) == pytest.approx(last["score"])
