"""株価（配当・分割調整後の終値）の取得。"""

from __future__ import annotations

import time
from datetime import datetime

import pandas as pd

from .earnings import ET


def _download(symbols: list[str], period: str) -> pd.DataFrame:
    import yfinance as yf

    df = yf.download(symbols, period=period, auto_adjust=True, progress=False,
                     threads=len(symbols) > 1, group_by="column")
    if df is None or len(df) == 0:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        closes = df["Close"]
    else:
        closes = df[["Close"]].rename(columns={"Close": symbols[0]})
    closes = closes.dropna(how="all")
    closes.index = pd.DatetimeIndex(closes.index).tz_localize(None).normalize()
    return closes


def _missing(closes: pd.DataFrame, symbols: list[str]) -> list[str]:
    return [s for s in symbols if s not in closes.columns or closes[s].isna().all()]


def fetch_closes(symbols: list[str], period: str = "2y") -> pd.DataFrame:
    """まとめて取得し、取れなかった銘柄は1銘柄ずつ取り直す。"""
    closes = pd.DataFrame()
    last_err = None
    for attempt in range(3):
        try:
            closes = _download(symbols, period)
            if len(closes):
                break
        except Exception as e:  # noqa: BLE001
            last_err = e
        time.sleep(10 * (attempt + 1))
    if not len(closes):
        raise RuntimeError(f"株価を取得できませんでした: {last_err}")

    for sym in _missing(closes, symbols):
        for attempt in range(4):
            time.sleep(3 * (attempt + 1))
            try:
                one = _download([sym], period)
            except Exception as e:  # noqa: BLE001
                print(f"  {sym} の取り直しに失敗（{attempt + 1}回目）: {e}")
                continue
            if sym in one.columns and one[sym].notna().any():
                closes = closes.drop(columns=[sym], errors="ignore").join(one[[sym]], how="outer")
                print(f"  {sym} を取り直しました")
                break
    return closes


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
