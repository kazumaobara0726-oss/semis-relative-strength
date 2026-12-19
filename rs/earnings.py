"""決算日と発表タイミング（取引前 bmo / 引け後 amc）の取得と、反応日の判定。

取得元:
  1. Finnhub の決算カレンダー（環境変数 FINNHUB_API_KEY があるとき）
  2. yfinance（Finnhub で見つからない銘柄の補助）
取得した決算日は data/earnings.json に蓄積する（過去分の反応日判定に使うため）。
"""

from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo("America/New_York")
FINNHUB_URL = "https://finnhub.io/api/v1/calendar/earnings"


def load_cache(path: Path) -> dict[str, list[dict]]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_cache(path: Path, cache: dict[str, list[dict]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {t: sorted(v, key=lambda e: e["date"]) for t, v in sorted(cache.items())}
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _norm_hour(h: str | None) -> str:
    h = (h or "").lower()
    return h if h in ("bmo", "amc", "dmh") else ""


def fetch_finnhub(ticker: str, start: date, end: date, token: str) -> list[dict] | None:
    import requests

    for attempt in range(3):
        try:
            res = requests.get(FINNHUB_URL, params={
                "from": start.isoformat(), "to": end.isoformat(),
                "symbol": ticker, "token": token}, timeout=20)
            if res.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            res.raise_for_status()
            items = res.json().get("earningsCalendar") or []
            return [{"date": it["date"], "hour": _norm_hour(it.get("hour")), "source": "finnhub"}
                    for it in items if it.get("date")]
        except Exception as e:  # noqa: BLE001
            print(f"  finnhub {ticker}: {e}")
            time.sleep(2)
    return None


def fetch_yfinance(ticker: str) -> list[dict] | None:
    try:
        import yfinance as yf

        df = yf.Ticker(ticker).get_earnings_dates(limit=12)
    except Exception as e:  # noqa: BLE001
        print(f"  yfinance earnings {ticker}: {e}")
        return None
    if df is None or len(df) == 0:
        return None
    out = []
    for ts in df.index:
        ts = pd.Timestamp(ts)
        if ts.tzinfo is not None:
            ts = ts.tz_convert(ET)
        hour = ""
        if ts.hour or ts.minute:
            hm = ts.hour * 60 + ts.minute
            hour = "bmo" if hm < 9 * 60 + 30 else ("amc" if hm >= 16 * 60 else "dmh")
        out.append({"date": ts.date().isoformat(), "hour": hour, "source": "yfinance"})
    return out


def _merge(old: list[dict], new: list[dict], today: date) -> list[dict]:
    """過去分は残し、今日以降の予定は新しい取得結果で置き換える（日程変更に対応）。"""
    by_date = {e["date"]: e for e in old if e["date"] < today.isoformat()}
    for e in new:
        prev = by_date.get(e["date"])
        if prev and prev.get("hour") and not e.get("hour"):
            continue  # 時刻が分かっている既存の情報は消さない
        by_date[e["date"]] = e
    return list(by_date.values())


def update(tickers: list[str], cache_path: Path, today: date) -> dict[str, list[dict]]:
    cache = load_cache(cache_path)
    token = os.environ.get("FINNHUB_API_KEY", "").strip()
    start, end = today - timedelta(days=400), today + timedelta(days=100)
    if not token:
        print("FINNHUB_API_KEY が未設定のため、決算日は yfinance だけで取得します")
    for t in tickers:
        new = fetch_finnhub(t, start, end, token) if token else None
        if token:
            time.sleep(1.1)  # 無料枠: 60回/分
        has_future = bool(new) and any(e["date"] >= today.isoformat() for e in new)
        if not has_future:
            yf_new = fetch_yfinance(t)
            if yf_new:
                new = (new or []) + [e for e in yf_new
                                     if not new or e["date"] not in {x["date"] for x in new}]
        if new is None:
            continue  # 取得失敗時はキャッシュを維持
        cache[t] = _merge(cache.get(t, []), new, today)
    save_cache(cache_path, cache)
    return cache


def reaction_day(e: dict, calendar: pd.DatetimeIndex) -> pd.Timestamp | None:
    """決算への反応が出る営業日。取引前・取引中の発表は当日、引け後（または不明）は翌営業日。"""
    d = pd.Timestamp(e["date"])
    if e.get("hour") in ("bmo", "dmh"):
        pos = calendar.searchsorted(d, side="left")
    else:
        pos = calendar.searchsorted(d, side="right")
    return calendar[pos] if pos < len(calendar) else None


def reaction_days(entries: list[dict], calendar: pd.DatetimeIndex) -> set[pd.Timestamp]:
    out = set()
    for e in entries:
        rd = reaction_day(e, calendar)
        if rd is not None:
            out.add(rd)
    return out


def upcoming(entries: list[dict], today: date, within_days: int) -> dict | None:
    """今日から within_days 日以内の次の決算。"""
    future = sorted((e for e in entries if e["date"] >= today.isoformat()), key=lambda e: e["date"])
    if not future:
        return None
    e = future[0]
    days = (date.fromisoformat(e["date"]) - today).days
    if days > within_days:
        return None
    return {"date": e["date"], "hour": e.get("hour", ""), "days_until": days}


def now_et() -> datetime:
    return datetime.now(ET)
