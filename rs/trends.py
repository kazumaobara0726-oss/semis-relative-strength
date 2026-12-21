"""日々のスコアから「強い（弱い）状態がどれだけ続いているか」の傾向をまとめる。

強い状態 = その日の強さスコアがプラス、弱い状態 = 弱さスコアがプラス。
決算の反応日はスコアが前日のまま引き継がれるので、状態も途切れない扱いになる。
"""

from __future__ import annotations

import pandas as pd


def _run_length(pos: pd.Series) -> int:
    """最新日から遡って True が続いている日数。"""
    n = 0
    for v in reversed(pos.tolist()):
        if not v:
            break
        n += 1
    return n


def _profile(score: pd.Series, lookback: int) -> dict:
    s = score.dropna()
    if s.empty:
        return {"run": 0, "pos_days": 0, "avg": None, "now": None, "prev_run": 0, "ended_ago": None}
    pos = s > 0
    run = _run_length(pos)
    recent = s.iloc[-lookback:]
    # 直近で途切れた連続（今はプラスでない場合）
    prev_run, ended_ago = 0, None
    if run == 0:
        k = len(pos) - 1
        ago = 0
        while k >= 0 and not pos.iloc[k]:
            k -= 1
            ago += 1
        if k >= 0:
            prev_run = _run_length(pos.iloc[:k + 1])
            ended_ago = ago
    # 今回の連続が始まる前の lookback 日で、プラスだった日数
    before = pos.iloc[max(0, len(pos) - run - lookback):len(pos) - run]
    return {
        "run": run,
        "pos_days": int((recent > 0).sum()),
        "avg": round(float(recent.mean()), 2),
        "now": round(float(s.iloc[-1]), 2),
        "prev_run": prev_run,
        "ended_ago": ended_ago,
        "pos_before": int(before.sum()),
    }


def summarize(dfs: dict[str, pd.DataFrame], lookback: int = 20, min_run: int = 3,
              top: int = 6, fade_min_run: int = 5, fade_within: int = 3) -> dict:
    """dfs: 名前 → score_series の結果。強い・弱いそれぞれの傾向を返す。"""
    out = {}
    for side, col in (("strong", "score"), ("weak", "w_score")):
        prof = {name: _profile(df[col], lookback) for name, df in dfs.items()}
        lasting = sorted(((n, p) for n, p in prof.items() if p["run"] >= min_run),
                         key=lambda x: (-x[1]["run"], -(x[1]["now"] or 0)))[:top]
        frequent = sorted(((n, p) for n, p in prof.items() if p["pos_days"] > 0),
                          key=lambda x: (-x[1]["pos_days"], -(x[1]["avg"] or 0)))[:top]
        new = sorted(((n, p) for n, p in prof.items()
                      if 1 <= p["run"] <= 2 and p["pos_before"] <= lookback // 4),
                     key=lambda x: -(x[1]["now"] or 0))[:top]
        faded = sorted(((n, p) for n, p in prof.items()
                        if p["run"] == 0 and p["prev_run"] >= fade_min_run
                        and p["ended_ago"] is not None and p["ended_ago"] <= fade_within),
                       key=lambda x: -x[1]["prev_run"])[:top]
        pack = lambda items: [{"name": n, **p} for n, p in items]  # noqa: E731
        out[side] = {"lasting": pack(lasting), "frequent": pack(frequent),
                     "new": pack(new), "faded": pack(faded)}
    return out
