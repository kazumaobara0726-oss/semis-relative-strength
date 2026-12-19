"""株価（配当・分割調整後の終値）の取得。"""

from __future__ import annotations

import time
from datetime import datetime

import pandas as pd

from .earnings import ET


def fetch_closes(symbols: list[str], period: str = "2y") -> pd.DataFrame:
    import yfinance as yf

    last_err = None
    for attempt in range(3):
        try:
            df = yf.download(symbols, period=period, auto_adjust=True, progress=False,
                             threads=True, group_by="column")
            closes = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]]
            closes = closes.dropna(how="all")
            if len(closes):
                closes.index = pd.DatetimeIndex(closes.index).tz_localize(None).normalize()
                return closes
        except Exception as e:  # noqa: BLE001
            last_err = e
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"株価を取得できませんでした: {last_err}")


def drop_incomplete_today(closes: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """取引時間中に実行した場合、確定していない当日分を落とす。"""
    now = now or datetime.now(ET)
    if len(closes) and closes.index[-1].date() == now.date():
        if now.hour * 60 + now.minute < 16 * 60 + 15:
            return closes.iloc[:-1]
    return closes


def to_returns(closes: pd.DataFrame) -> pd.DataFrame:
    """日次騰落率（%）。上場前などの欠損は欠損のまま。"""
    return closes.pct_change(fill_method=None) * 100.0
