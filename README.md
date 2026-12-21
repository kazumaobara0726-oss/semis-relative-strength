# 米国半導体株 相対強度

米国の半導体株34銘柄と12のサブセクターについて、SOX指数に対する「相対的な強さ・弱さ」を毎日採点し、Webページで見える化するツールです。
GitHub Actions が平日の米国市場が閉まった後にデータを取得・計算し、GitHub Pages で公開します。

## 考え方

```
銘柄の騰落率 ＝ β × SOXの騰落率 ＋ 独自の値動き
```

SOXの動きでは説明できない「独自の値動き」がプラスの日を **勝ち** とし、**何日も続けて勝っている銘柄を強い銘柄** とします。

## スコアのルール

| 項目 | 内容 |
|---|---|
| β・普段のブレ幅 | 前日までの直近60営業日で、銘柄の騰落率をSOXの騰落率に回帰して毎日計算（決算の反応日は除く）。ブレ幅は回帰の残差の標準偏差（下限0.5%ポイント） |
| 独自の値動き | 騰落率 − β × SOXの騰落率（切片αは引かない。上昇トレンドを打ち消さないため） |
| 強さ | 独自の値動き ÷ 普段のブレ幅（±5で打ち切り） |
| 勝った日の点数 | 強さ × 連続倍率 × SOXが下げた日なら2倍。連続倍率は1日目から ×1.0, 1.5, 2.0, 2.5, 3.0（上限） |
| 負けた日の点数 | 強さ（マイナス）をそのまま減点。倍率なし。連続日数は0に戻る |
| リセット | 2日続けて負けたら、それまでの点数をすべて捨てる |
| スコア | リセット以降の直近3営業日の点数に、新しい日ほど大きい重み（当日×1.0、1日前×0.8、2日前×0.7）を掛けた合計。各日の点数はその日に付いた値で固定 |
| 弱さのスコア | 強さと鏡写し。独自の値動きがマイナスの日に加点（連続倍率あり、SOXが上げた日は2倍）、プラスの日は減点、2日続けてプラスならリセット。重みも同じ |
| 決算 | 反応日（取引前・取引中の発表は当日、引け後または時刻不明は翌営業日）は存在しない日として扱う。決算日まで6日以内になったらカードの上に表示 |
| サブセクター | 所属銘柄の騰落率の単純平均（決算の反応日の銘柄は除く）に同じルールを当てはめる |

サブセクターは強い・弱いそれぞれスコアがプラスの上位6つ（`group_top_n`）、銘柄は上位10銘柄（`stock_top_n`）を表示します。

ページの一番下の「傾向」では、直近20営業日（`trend_lookback`）の日々のスコアから次をまとめます（強い・弱いそれぞれ、サブセクターと銘柄）。

- 強い（弱い）状態が続いている: スコアがプラスの日が今日まで3日以上連続
- 連続ではないが強い（弱い）日が多い: 直近20日の半分以上でスコアがプラス
- 新たに強く（弱く）なった: 1〜2日前からプラスになり、その前の20日はほとんどプラスでなかった
- 強い（弱い）状態が途切れた: 5日以上続いたプラスが直近3日以内に途切れた

パラメータは `config.json` の `params` で変えられます。

## 銘柄

`config.json` の `groups` で管理しています。

| サブセクター | 銘柄 |
|---|---|
| CPU | INTC, AMD, ARM, QCOM |
| AIアクセラレータ・カスタムチップ | NVDA, AVGO, MRVL, CBRS |
| AI向け接続チップ | ALAB, CRDO |
| 光通信 | COHR, LITE |
| メモリ | MU, SKHY |
| ストレージ | WDC, STX, SNDK |
| 受託製造・後工程 | TSM, TSEM, AMKR |
| 前工程の製造装置 | AMAT, LRCX, KLAC, ASML |
| テスト | TER, FORM |
| アナログ・タイミング | TXN, SITM |
| ネオクラウド | NBIS, CRWV, IREN |
| 電力 | BE, CAT, VRT |

## 初回の設定

1. **Finnhub の APIキーを登録する**
   リポジトリの Settings → Secrets and variables → Actions → New repository secret
   Name: `FINNHUB_API_KEY`、Value: Finnhub のダッシュボードに表示される APIキー
2. **GitHub Pages を有効にする**
   Settings → Pages → Build and deployment の Source を **GitHub Actions** にする
3. **初回のデータを作る**
   Actions タブ → `update` → Run workflow
   完了すると `https://<ユーザー名>.github.io/semis-relative-strength/` で見られます

以降は平日 22:15 UTC（日本時間 翌7:15）に自動で更新されます。

## 手元で動かす

```bash
pip install -r requirements.txt
python -m pytest -q             # ルールのテスト
python -m rs.build --demo       # 架空データで docs/data.demo.json を作る
cd docs && python -m http.server 8000
# → http://localhost:8000/?demo で画面確認
```

本番データは `FINNHUB_API_KEY` を設定して `python -m rs.build` を実行すると `docs/data.json` に書き出されます。

## ファイル構成

| パス | 内容 |
|---|---|
| `config.json` | 銘柄・サブセクター・パラメータ |
| `rs/scoring.py` | スコアの計算（β、独自の値動き、勝ち負け、リセット） |
| `rs/earnings.py` | 決算日の取得と反応日の判定 |
| `rs/prices.py` | 株価の取得（yfinance） |
| `rs/trends.py` | 傾向（強い・弱い状態の継続）のまとめ |
| `rs/build.py` | 全体の処理。`docs/data.json` を書き出す |
| `docs/` | Webページ（GitHub Pages で公開） |
| `data/earnings.json` | 取得した決算日の蓄積 |
| `tests/` | ルールのテスト |

株価は Yahoo Finance（yfinance、非公式）、決算日は Finnhub と Yahoo Finance から取得しています。投資判断は自己責任でお願いします。
