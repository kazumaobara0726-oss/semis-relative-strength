"""データを取得してスコアを計算し、docs/data.json を書き出す。

使い方:
  python -m rs.build          # 本番（yfinance / Finnhub から取得）
  python -m rs.build --demo   # 架空データで docs/data.demo.json を作る（画面確認用）
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import earnings as earn
from . import trends
from .scoring import EARN, Params, score_series, window_days

ROOT = Path(__file__).resolve().parent.parent


def _f(x, nd=3):
    if x is None:
        return None
    try:
        if isinstance(x, (float, np.floating)) and (math.isnan(x) or math.isinf(x)):
            return None
    except TypeError:
        return None
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return round(float(x), nd)
    return x


def _ds(d) -> str:
    return pd.Timestamp(d).date().isoformat()


def _rank(scores: dict[str, float]) -> dict[str, int | None]:
    valid = sorted(((s, k) for k, s in scores.items() if s is not None and not math.isnan(s)),
                   key=lambda x: -x[0])
    ranks = {k: None for k in scores}
    for i, (_, k) in enumerate(valid, 1):
        ranks[k] = i
    return ranks


def _window(df: pd.DataFrame, p: Params, weak: bool) -> list[dict]:
    return [{"date": _ds(w["date"]), "status": w["status"], "pts": _f(w["pts"], 2),
             "counted": w["counted"], "reset": w["reset"], "w": _f(w["w"], 2)}
            for w in window_days(df, p, weak)]


def _entity(df: pd.DataFrame, p: Params, history_days: int) -> dict:
    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last
    hist = df.iloc[-history_days:]
    return {
        "score": _f(last["score"]),
        "prev_score": _f(prev["score"]),
        "status": last["status"],
        "streak": _f(last["streak"]) if last["status"] != "na" else None,
        "ret": _f(last["ret"], 2),
        "beta": _f(last["beta"], 2),
        "sigma": _f(last["sigma"], 2),
        "resid": _f(last["resid"], 2),
        "z": _f(last["z"], 2),
        "pts": _f(last["pts"], 2),
        "mult": _f(last["mult"], 2),
        "window": _window(df, p, False),
        "w_score": _f(last["w_score"]),
        "w_prev_score": _f(prev["w_score"]),
        "w_streak": _f(last["w_streak"]) if last["status"] != "na" else None,
        "w_window": _window(df, p, True),
        "history": [{"d": _ds(d), "s": _f(r["score"], 2), "ws": _f(r["w_score"], 2), "r": _f(r["ret"], 2),
                     "e": _f(r["resid"], 2), "z": _f(r["z"], 2), "p": _f(r["pts"], 2),
                     "b": _f(r["beta"], 2), "st": r["status"], "x": bool(r["reset"])}
                    for d, r in hist.iterrows()],
    }


def build(demo: bool = False) -> Path:
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    p = Params.from_dict(cfg["params"])
    bench = cfg["benchmark"]["symbol"]
    groups = cfg["groups"]
    tickers = [t for g in groups for t in g["tickers"]]
    group_of = {t: g["name"] for g in groups for t in g["tickers"]}
    now = earn.now_et()
    today = now.date()

    if demo:
        from .demo import generate

        closes, ecal = generate(tickers, bench, today)
    else:
        from .prices import drop_incomplete_today, fetch_closes

        closes = drop_incomplete_today(fetch_closes(tickers + [bench]), now)
        ecal = earn.update(tickers, ROOT / "data" / "earnings.json", today)

    missing = [t for t in tickers + [bench] if t not in closes.columns or closes[t].isna().all()]
    if bench in missing:
        raise RuntimeError("SOX指数のデータが取得できませんでした")
    if missing:
        print("データが取得できなかった銘柄:", ", ".join(missing))

    rets = closes.pct_change(fill_method=None) * 100.0
    sox = rets[bench].dropna()
    cal = sox.index
    hd = int(cfg["params"].get("history_days", 130))
    badge_days = int(cfg["params"].get("earnings_badge_days", 6))

    stock_dfs: dict[str, pd.DataFrame] = {}
    excluded: dict[str, set] = {}
    stocks = []
    for t in tickers:
        if t in missing:
            continue
        ents = ecal.get(t, [])
        excluded[t] = earn.reaction_days(ents, cal)
        df = score_series(rets[t], sox, excluded[t], p)
        stock_dfs[t] = df
        rec = {"ticker": t, "group": group_of[t], **_entity(df, p, hd),
               "earnings": earn.upcoming(ents, today, badge_days)}
        stocks.append(rec)

    # サブセクター: 決算の反応日の銘柄を除いた単純平均の騰落率に、同じルールを当てはめる
    group_recs = []
    group_dfs: dict[str, pd.DataFrame] = {}
    for g in groups:
        members = [t for t in g["tickers"] if t in stock_dfs]
        if not members:
            continue
        mat = pd.DataFrame({t: rets[t].reindex(cal) for t in members})
        for t in members:
            mat.loc[mat.index.isin(list(excluded[t])), t] = np.nan
        gret = mat.mean(axis=1, skipna=True)
        df = score_series(gret, sox, frozenset(), p)
        group_dfs[g["name"]] = df
        group_recs.append({"name": g["name"], "members": members, **_entity(df, p, hd)})

    def nz(v):
        return v if v is not None else float("nan")

    for recs in (stocks, group_recs):
        key = "ticker" if recs is stocks else "name"
        for pre in ("", "w_"):
            now_r = _rank({r[key]: nz(r[pre + "score"]) for r in recs})
            prev_r = _rank({r[key]: nz(r[pre + "prev_score"]) for r in recs})
            for r in recs:
                r[pre + "rank"], r[pre + "prev_rank"] = now_r[r[key]], prev_r[r[key]]
        recs.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0))

    out = {
        "demo": demo,
        "generated_at": now.isoformat(timespec="minutes"),
        "as_of": _ds(cal[-1]),
        "benchmark": {"symbol": bench, "name": cfg["benchmark"]["name"],
                      "ret": _f(sox.iloc[-1], 2),
                      "history": [{"d": _ds(d), "r": _f(v, 2)} for d, v in sox.iloc[-hd:].items()]},
        "params": cfg["params"],
        "missing": missing,
        "groups": group_recs,
        "stocks": stocks,
        "trends": {
            "lookback": int(cfg["params"].get("trend_lookback", 20)),
            "groups": trends.summarize(group_dfs, int(cfg["params"].get("trend_lookback", 20))),
            "stocks": trends.summarize(stock_dfs, int(cfg["params"].get("trend_lookback", 20))),
        },
    }
    path = ROOT / "docs" / ("data.demo.json" if demo else "data.json")
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{path.relative_to(ROOT)} を書き出しました（基準日 {out['as_of']}、{len(stocks)}銘柄）")
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="架空データで画面確認用のファイルを作る")
    build(demo=ap.parse_args().demo)


if __name__ == "__main__":
    main()
