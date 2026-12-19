"""相対強度スコアの計算。

考え方:
    銘柄の騰落率 = β × SOXの騰落率 + 独自の値動き
独自の値動きがプラスの日を「勝ち」とし、何日も続けて勝っている銘柄ほど高スコアになる。
ルールの詳細は README.md を参照。
"""

from __future__ import annotations

from dataclasses import dataclass, fields

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Params:
    window: int = 60            # β・普段のブレ幅の計算に使う営業日数（前日まで）
    min_obs: int = 20           # これより観測が少ない間は採点しない
    sigma_floor: float = 0.5    # 普段のブレ幅の下限（%ポイント）
    z_cap: float = 5.0          # 1日の強さの上限（±）
    streak_step: float = 0.5    # 連続倍率の1日あたりの上がり幅
    streak_max: float = 3.0     # 連続倍率の上限
    down_day_mult: float = 2.0  # SOXが下げた日の勝ちの倍率
    score_days: int = 5         # スコアに入れる直近の日数
    reset_losses: int = 2       # この日数続けて負けたらリセット
    # 新しい日ほど重く: [当日, 1日前, 2日前, ...]（決算の反応日は数えない）
    recency_weights: tuple = (1.0, 0.9, 0.8, 0.7, 0.6)

    @classmethod
    def from_dict(cls, d: dict) -> "Params":
        names = {f.name for f in fields(cls)}
        kw = {k: v for k, v in d.items() if k in names}
        if "recency_weights" in kw:
            kw["recency_weights"] = tuple(kw["recency_weights"])
        return cls(**kw)

    def weight(self, age: int) -> float:
        w = self.recency_weights
        return float(w[age]) if age < len(w) else float(w[-1])


# 1日の状態
WIN, LOSS, TIE = "win", "loss", "tie"
EARN = "earn"        # 決算の反応日（存在しない日として扱う）
WARMUP = "warmup"    # 観測不足で採点しない
NA = "na"            # 上場前などでデータなし

COLUMNS = ["ret", "sox", "beta", "sigma", "resid", "z", "status", "streak",
           "mult", "pts", "score", "reset",
           # 弱さ（強さと鏡写しのルール）
           "w_status", "w_streak", "w_mult", "w_pts", "w_score", "w_reset"]
FLIP = {WIN: LOSS, LOSS: WIN, TIE: TIE}


def regress(y: np.ndarray, x: np.ndarray, sigma_floor: float) -> tuple[float, float]:
    """切片ありの回帰で β と 残差の標準偏差（下限あり）を返す。"""
    x_mean, y_mean = x.mean(), y.mean()
    var_x = ((x - x_mean) ** 2).sum()
    beta = float(((x - x_mean) * (y - y_mean)).sum() / var_x) if var_x > 0 else 0.0
    alpha = y_mean - beta * x_mean
    resid = y - alpha - beta * x
    dof = max(len(y) - 2, 1)
    sigma = float(np.sqrt((resid ** 2).sum() / dof))
    return beta, max(sigma, sigma_floor)


class RuleState:
    """勝ち負けの連続・リセット・直近5日の重み付き合計を管理する。

    強さ: z と SOXの騰落率をそのまま渡す。
    弱さ: 符号を反転して渡す（-z, -SOX）。すると
      アンダーパフォームが「勝ち」、SOXが上げた日のアンダーパフォームが2倍、
      2日続けてアウトパフォームしたらリセット、という鏡写しのルールになる。
    """

    def __init__(self, p: Params):
        self.p = p
        self.pts_log: list[float] = []
        self.reset_k = -1
        self.streak = 0
        self.losses = 0

    def step(self, z: float, sox_ret: float) -> dict:
        p = self.p
        k = len(self.pts_log)
        reset = False
        if z > 0:
            self.streak += 1
            self.losses = 0
            mult = min(1.0 + p.streak_step * (self.streak - 1), p.streak_max)
            if sox_ret < 0:
                mult *= p.down_day_mult
            pts, status = z * mult, WIN
        elif z < 0:
            self.streak = 0
            self.losses += 1
            mult, pts, status = 1.0, z, LOSS
            if self.losses >= p.reset_losses:
                self.reset_k = k
                reset = True
        else:
            mult, pts, status = 0.0, 0.0, TIE
        self.pts_log.append(pts)
        lo = max(self.reset_k + 1, k - p.score_days + 1)
        score = float(sum(p.weight(k - j) * self.pts_log[j] for j in range(lo, k + 1)))
        return dict(status=status, mult=mult, pts=pts, streak=self.streak,
                    score=score, reset=reset)


def score_series(ret: pd.Series, sox: pd.Series, excluded=frozenset(),
                 p: Params = Params()) -> pd.DataFrame:
    """1銘柄（または1サブセクター）の日次スコアを計算する。

    ret, sox: 日次騰落率（%）。インデックスは営業日。sox の営業日が基準カレンダー。
    excluded: 決算の反応日（存在しない日として扱う日付の集合）。
    """
    dates = sox.index
    ret = ret.reindex(dates)
    state = RuleState(p)
    weak = RuleState(p)
    hist_r: list[float] = []
    hist_m: list[float] = []
    score = w_score = np.nan

    rows = []
    for d in dates:
        r, m = ret.loc[d], sox.loc[d]
        row = dict(ret=r, sox=m, beta=np.nan, sigma=np.nan, resid=np.nan, z=np.nan,
                   status=NA, streak=state.streak, mult=np.nan, pts=np.nan,
                   score=score, reset=False, w_status=NA, w_streak=weak.streak,
                   w_mult=np.nan, w_pts=np.nan, w_score=w_score, w_reset=False)
        if pd.isna(r) or pd.isna(m):
            rows.append(row)
            continue
        if d in excluded:
            row["status"] = row["w_status"] = EARN
            rows.append(row)
            continue

        if len(hist_r) < p.min_obs:
            row["status"] = row["w_status"] = WARMUP
        else:
            beta, sigma = regress(np.asarray(hist_r[-p.window:]),
                                  np.asarray(hist_m[-p.window:]), p.sigma_floor)
            resid = r - beta * m          # 切片（α）は引かない
            z = float(np.clip(resid / sigma, -p.z_cap, p.z_cap))
            row.update(beta=beta, sigma=sigma, resid=resid, z=z)
            row.update(state.step(z, m))
            score = row["score"]
            wk = weak.step(-z, -m)
            row.update({"w_" + k: v for k, v in wk.items()})
            w_score = row["w_score"]

        hist_r.append(float(r))
        hist_m.append(float(m))
        rows.append(row)

    return pd.DataFrame(rows, index=dates, columns=COLUMNS)


def window_days(df: pd.DataFrame, p: Params = Params(), weak: bool = False) -> list[dict]:
    """最新日のスコアを構成する日々（＋その間に挟まる決算反応日）を古い順に返す。

    counted: その日の点数が現在のスコアに入っているか（リセットした日とそれ以前は False）。
    w: スコアに掛かる重み（新しい日ほど大きい）。
    weak=True なら弱さのスコアについて返す。
    """
    pre = "w_" if weak else ""
    out = []
    scored = 0
    reset_seen = False
    for d in reversed(df.index):
        row = df.loc[d]
        st = row[pre + "status"]
        if st in (NA, WARMUP):
            break
        if st == EARN:
            out.append(dict(date=d, status=st, pts=None, counted=False, reset=False, w=None))
            continue
        if row[pre + "reset"]:
            reset_seen = True
        out.append(dict(date=d, status=st, pts=float(row[pre + "pts"]),
                        counted=not reset_seen, reset=bool(row[pre + "reset"]),
                        w=p.weight(scored)))
        scored += 1
        if scored >= p.score_days:
            break
    while out and out[-1]["status"] == EARN:   # 窓より古い決算日は落とす
        out.pop()
    return list(reversed(out))
