"""画面確認用の架空データ（実在の株価ではない）。"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd


def generate(tickers: list[str], bench: str, today: date, seed: int = 7):
    rng = np.random.default_rng(seed)
    end = pd.Timestamp(today) - pd.offsets.BDay(0 if pd.Timestamp(today).weekday() < 5 else 1)
    dates = pd.bdate_range(end=end, periods=500)
    n = len(dates)
    m = rng.normal(0.08, 2.2, n)
    rets = {bench: m}
    earnings: dict[str, list[dict]] = {}
    for i, t in enumerate(tickers):
        beta = rng.uniform(0.6, 2.4)
        sig = rng.uniform(1.0, 4.5)
        alpha = np.zeros(n)
        for k in range(1, n):  # ゆっくり変わる上乗せ分 → 連勝・連敗が生まれる
            alpha[k] = 0.9 * alpha[k - 1] + rng.normal(0, 0.35 * sig)
        r = beta * m + alpha + rng.normal(0, sig, n)
        # 四半期ごとの決算
        ents = []
        first = int(rng.integers(5, 60))
        for k in range(first, n + 63, 63):
            if k < n:
                d = dates[k]
                hour = "amc" if rng.random() < 0.75 else "bmo"
                react = k + (1 if hour == "amc" else 0)
                if react < n:
                    r[react] += rng.normal(0, 4 * sig)
                ents.append({"date": d.date().isoformat(), "hour": hour, "source": "demo"})
        # 一部の銘柄は6日以内に決算予定
        if i % 7 == 0:
            ents.append({"date": (today + timedelta(days=int(rng.integers(0, 7)))).isoformat(),
                         "hour": "amc", "source": "demo"})
        if t in ("CBRS", "SKHY"):  # 上場が新しい銘柄
            r[: n - (150 if t == "CBRS" else 110)] = np.nan
        rets[t] = r
        earnings[t] = ents
    rets_df = pd.DataFrame(rets, index=dates)
    closes = 100 * (1 + rets_df / 100).cumprod()
    closes.iloc[0] = 100
    for t in ("CBRS", "SKHY"):
        if t in closes:
            closes.loc[rets_df[t].isna(), t] = np.nan
    return closes, earnings
