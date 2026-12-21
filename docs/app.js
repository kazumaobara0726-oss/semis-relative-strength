"use strict";

const WD = ["日", "月", "火", "水", "木", "金", "土"];
const HOUR = { bmo: "取引前", amc: "引け後", dmh: "取引中", "": "時刻未定" };
const STATUS = { win: "勝ち", loss: "負け", tie: "引き分け", earn: "決算反応日（除外）", warmup: "準備期間", na: "データなし" };

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sign = (v, nd = 2) => (v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "±") + Math.abs(v).toFixed(nd));
const pct = (v) => (v == null ? "—" : sign(v) + "%");
const ink = (v) => (v == null || v === 0 ? "" : v > 0 ? "pos-ink" : "neg-ink");
function md(iso) { const d = new Date(iso + "T00:00:00"); return `${d.getMonth() + 1}/${d.getDate()}(${WD[d.getDay()]})`; }

let DATA = null;
let filter = "すべて";

/* ---------- ツールチップ ---------- */
const tip = $("#tooltip");
function showTip(html, x, y) {
  tip.innerHTML = html; tip.hidden = false;
  const r = tip.getBoundingClientRect();
  let left = x + 14, top = y + 14;
  if (left + r.width > innerWidth - 8) left = x - r.width - 14;
  if (top + r.height > innerHeight - 8) top = y - r.height - 14;
  tip.style.left = Math.max(8, left) + "px"; tip.style.top = Math.max(8, top) + "px";
}
function hideTip() { tip.hidden = true; }

/* ---------- 色 ---------- */
function boxStyle(pts, weak = false, maxAbs = 6) {
  if (pts == null) return "";
  if (pts === 0) return "";
  const k = Math.min(Math.abs(pts) / maxAbs, 1);
  const mix = Math.round(28 + k * 72);
  const v = (pts > 0) !== weak ? "--pos" : "--neg";
  const fg = mix > 58 ? "color:#fff;" : "";
  return `background:color-mix(in oklab, var(${v}) ${mix}%, var(--surface-1));${fg}`;
}

const WEAK_STATUS = { win: "負け（弱さに加点）", loss: "勝ち（弱さから減点）", tie: "引き分け" };
function boxesHTML(win, weak = false) {
  if (!win || !win.length) return `<div class="boxes"><span class="hint">採点前</span></div>`;
  return `<div class="boxes">` + win.map((w) => {
    if (w.status === "earn") {
      return `<span class="box earn" data-tip="${esc(md(w.date) + " 決算反応日：除外")}">決</span>`;
    }
    const cls = ["box", w.counted ? "" : "dim", w.reset ? "reset" : ""].join(" ");
    const note = w.reset ? "（2日続けて負け → リセット）" : !w.counted ? "（リセット前のためスコア対象外）" : "";
    const st = weak ? WEAK_STATUS[w.status] : STATUS[w.status];
    const wt = w.counted && w.w != null ? ` × 重み${w.w.toFixed(1)} = ${sign(w.pts * w.w)}` : "";
    const label = `${md(w.date)} ${st} ${sign(w.pts)}点${wt}${note}`;
    return `<span class="${cls}" style="${boxStyle(w.pts, weak)}" data-tip="${esc(label)}" aria-label="${esc(label)}">${w.pts == null ? "" : Math.abs(w.pts) < 0.05 ? "0.0" : (w.pts > 0 ? "+" : "") + w.pts.toFixed(1)}</span>`;
  }).join("") + `</div>`;
}

function moveHTML(rank, prev) {
  if (rank == null || prev == null) return "—";
  const d = prev - rank;
  if (d > 0) return `<span class="pos-ink">↑${d}</span>`;
  if (d < 0) return `<span class="neg-ink">↓${-d}</span>`;
  return "→";
}

function streakText(e) {
  if (e.status === "earn") return "決算反応日";
  if (e.streak > 0) return `${e.streak}日連続の勝ち`;
  return e.status === "loss" ? "直近は負け" : "—";
}

function earnBadge(e) {
  if (!e) return "";
  const when = e.days_until === 0 ? "本日" : `あと${e.days_until}日`;
  return `<span class="earn-badge">決算 ${md(e.date)} ${HOUR[e.hour || ""]}・${when}</span>`;
}

/* ---------- サブセクター ---------- */
function weakStreakText(e) {
  if (e.status === "earn") return "決算反応日";
  if (e.w_streak > 0) return `${e.w_streak}日連続の負け`;
  return e.status === "win" ? "直近は勝ち" : "—";
}

function renderGroups(mode, el) {
  const weak = mode === "weak";
  const pre = weak ? "w_" : "";
  const n = (DATA.params && DATA.params.group_top_n) || 5;
  const gs = DATA.groups
    .filter((g) => (g[pre + "score"] || 0) > 0)
    .sort((a, b) => (a[pre + "rank"] ?? 99) - (b[pre + "rank"] ?? 99))
    .slice(0, n);
  if (!gs.length) {
    el.innerHTML = `<div class="empty">スコアがプラスのサブセクターはありません。</div>`;
    return;
  }
  el.innerHTML = gs.map((g) => {
    const sc = g[pre + "score"];
    return `<div class="g-row" role="row" tabindex="0" data-group="${esc(g.name)}">
      <div class="g-rank num">${g[pre + "rank"] ?? "—"}</div>
      <div class="g-move num" aria-label="前日からの順位の変化">${moveHTML(g[pre + "rank"], g[pre + "prev_rank"])}</div>
      <div class="g-name">${esc(g.name)}<span class="g-members">${g.members.map(esc).join(" · ")}</span></div>
      ${boxesHTML(g[pre + "window"], weak)}
      <div><div class="g-score num ${weak ? "neg-ink" : "pos-ink"}">${sign(sc, 1)}</div><div class="g-streak">${weak ? weakStreakText(g) : streakText(g)}</div></div>
    </div>`;
  }).join("");
  bindBoxTips(el);
  el.querySelectorAll(".g-row").forEach((row) => {
    const go = () => { setFilter(row.dataset.group); $("#filters").scrollIntoView({ behavior: "smooth", block: "start" }); };
    row.addEventListener("click", go);
    row.addEventListener("keydown", (ev) => { if (ev.key === "Enter") go(); });
  });
}

/* ---------- 銘柄 ---------- */
function renderFilters() {
  const names = ["すべて", "決算が近い", ...DATA.groups.map((g) => g.name)];
  $("#filters").innerHTML = names.map((n) =>
    `<button class="chip" aria-pressed="${n === filter}" data-f="${esc(n)}">${esc(n)}</button>`).join("");
  document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => setFilter(c.dataset.f)));
}
function setFilter(f) { filter = f; renderFilters(); renderStocks(); }

function cardHTML(s, weak) {
  const pre = weak ? "w_" : "";
  const sc = s[pre + "score"];
  const today = s.status === "earn"
    ? `<div class="c-note">本日は決算の反応日のため、スコアの計算から除外しています</div>`
    : `<div class="c-today">
        <span>騰落率 <b class="${ink(s.ret)}">${pct(s.ret)}</b></span>
        <span>β <b>${s.beta == null ? "—" : s.beta.toFixed(2)}</b></span>
        <span>独自の値動き <b class="${ink(s.resid)}">${sign(s.resid)}</b></span>
      </div>`;
  return `<button class="card" data-t="${esc(s.ticker)}" aria-label="${esc(s.ticker)} の詳細を開く">
    ${earnBadge(s.earnings)}
    <div class="c-head"><span class="c-rank num">${s[pre + "rank"] ?? "—"}位</span><span class="c-ticker">${esc(s.ticker)}</span><span class="c-group">${esc(s.group)}</span></div>
    <div class="c-score-row"><span class="c-score num ${weak ? "neg-ink" : "pos-ink"}">${sign(sc, 1)}</span><span class="c-streak">${weak ? weakStreakText(s) : streakText(s)}</span><span class="c-streak">${moveHTML(s[pre + "rank"], s[pre + "prev_rank"])}</span></div>
    ${boxesHTML(s[pre + "window"], weak)}
    ${today}
  </button>`;
}

function renderStocks() {
  const n = (DATA.params && DATA.params.stock_top_n) || 10;
  let list = DATA.stocks;
  if (filter === "決算が近い") list = list.filter((s) => s.earnings);
  else if (filter !== "すべて") list = list.filter((s) => s.group === filter);
  const top = (pre) => list
    .filter((s) => (s[pre + "score"] || 0) > 0)
    .sort((a, b) => (a[pre + "rank"] ?? 999) - (b[pre + "rank"] ?? 999))
    .slice(0, n);
  const strong = top(""), weak = top("w_");
  const empty = `<div class="empty">スコアがプラスの銘柄はありません。</div>`;
  $("#stocks-strong").innerHTML = strong.length ? strong.map((s) => cardHTML(s, false)).join("") : empty;
  $("#stocks-weak").innerHTML = weak.length ? weak.map((s) => cardHTML(s, true)).join("") : empty;
  const shown = new Set([...strong, ...weak].map((s) => s.ticker));
  const rest = list.filter((s) => !shown.has(s.ticker));
  $("#stocks-rest").innerHTML = rest.length
    ? `どちらにも表示されていない銘柄: ${rest.map((s) => `<a href="#" data-t="${esc(s.ticker)}">${esc(s.ticker)}</a>`).join("、")}（タップで詳細）`
    : "";
  document.querySelectorAll(".card, #stocks-rest a").forEach((c) => c.addEventListener("click", (ev) => { ev.preventDefault(); openDetail(c.dataset.t); }));
  bindBoxTips($("#stocks-strong"));
  bindBoxTips($("#stocks-weak"));
}

/* ---------- チャート（SVG） ---------- */
function niceTicks(min, max, n = 4) {
  const span = max - min || 1;
  const step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(6));
  return out;
}

function chart(el, rows, opt) {
  const W = Math.max(320, el.clientWidth || 600), H = opt.height || 190;
  const m = { l: 40, r: 10, t: 10, b: 24 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const vals = rows.map(opt.y).filter((v) => v != null);
  let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  if (hi - lo < 1) { hi += 0.5; lo -= 0.5; }
  const pad = (hi - lo) * 0.08; lo -= lo < 0 ? pad : 0; hi += pad;
  const x = (i) => m.l + (rows.length <= 1 ? iw / 2 : (i / (rows.length - 1)) * iw);
  const bw = Math.max(1, (iw / rows.length) - 2);
  const xb = (i) => m.l + (i + 0.5) * (iw / rows.length);
  const y = (v) => m.t + ih - ((v - lo) / (hi - lo)) * ih;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opt.label)}">`;
  for (const t of niceTicks(lo, hi)) {
    s += `<line class="${t === 0 ? "zeroline" : "gridline"}" x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/>`;
    s += `<text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t}</text>`;
  }
  const step = Math.ceil(rows.length / 6);
  rows.forEach((r, i) => {
    if (i % step === 0) s += `<text x="${opt.type === "bar" ? xb(i) : x(i)}" y="${H - 6}" text-anchor="middle">${md(r.d).replace(/\(.\)/, "")}</text>`;
  });
  if (opt.type === "bar") {
    rows.forEach((r, i) => {
      const v = opt.y(r);
      if (v == null) {
        if (r.st === "earn") s += `<rect x="${xb(i) - bw / 2}" y="${m.t}" width="${bw}" height="${ih}" fill="var(--earn)" opacity=".25"/>`;
        return;
      }
      const y0 = y(0), y1 = y(v);
      const h = Math.max(1, Math.abs(y1 - y0));
      s += `<rect x="${xb(i) - bw / 2}" y="${Math.min(y0, y1)}" width="${bw}" height="${h}" rx="${Math.min(2, bw / 2)}" fill="var(${v >= 0 ? "--pos" : "--neg"})"/>`;
    });
  } else {
    let d = "", pen = false;
    rows.forEach((r, i) => {
      const v = opt.y(r);
      if (v == null) { pen = false; return; }
      d += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1);
      pen = true;
    });
    s += `<path class="line" d="${d}"/>`;
    rows.forEach((r, i) => { if (r.x) s += `<circle cx="${x(i)}" cy="${y(0)}" r="3.5" fill="var(--neg)" stroke="var(--surface-1)" stroke-width="2"/>`; });
  }
  s += `<line class="cross" x1="0" x2="0" y1="${m.t}" y2="${m.t + ih}" visibility="hidden"/>`;
  s += `<circle class="dot" r="4" fill="var(--text-primary)" stroke="var(--surface-1)" stroke-width="2" visibility="hidden"/>`;
  s += `<rect class="hit" x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent"/></svg>`;
  el.innerHTML = s;

  const svg = el.querySelector("svg"), cross = svg.querySelector(".cross"), dot = svg.querySelector(".dot");
  const move = (ev) => {
    const pt = svg.getBoundingClientRect();
    const px = ((ev.clientX - pt.left) / pt.width) * W;
    let i = opt.type === "bar" ? Math.floor(((px - m.l) / iw) * rows.length) : Math.round(((px - m.l) / iw) * (rows.length - 1));
    i = Math.max(0, Math.min(rows.length - 1, i));
    const r = rows[i], cx = opt.type === "bar" ? xb(i) : x(i), v = opt.y(r);
    cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
    if (v != null && opt.type !== "bar") { dot.setAttribute("cx", cx); dot.setAttribute("cy", y(v)); dot.setAttribute("visibility", "visible"); }
    else dot.setAttribute("visibility", "hidden");
    showTip(opt.tip(r), ev.clientX, ev.clientY);
  };
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerdown", move);
  svg.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); hideTip(); });
}

function dayTip(r) {
  return `<b>${md(r.d)}</b> ${STATUS[r.st] || ""}${r.x ? "（リセット）" : ""}<br>
    スコア ${sign(r.s)}<br>騰落率 ${pct(r.r)} ／ SOX ${pct(r.sox)}<br>
    β ${r.b == null ? "—" : r.b.toFixed(2)} ／ 独自の値動き ${sign(r.e)}<br>強さ ${sign(r.z)} ／ 点数 ${sign(r.p)}`;
}

/* ---------- 詳細 ---------- */
const dlg = $("#detail");
function openDetail(ticker) {
  const s = DATA.stocks.find((x) => x.ticker === ticker);
  if (!s) return;
  const soxBy = Object.fromEntries(DATA.benchmark.history.map((h) => [h.d, h.r]));
  const rows = s.history.map((h) => ({ ...h, sox: soxBy[h.d] }));
  $("#detail-title").textContent = `${s.ticker}（${s.group}）`;
  $("#detail-body").innerHTML = `
    ${earnBadge(s.earnings)}
    <div class="stat-row">
      <span>順位<b class="num">${s.rank ?? "—"}位</b></span>
      <span>強さスコア<b class="num pos-ink">${sign(s.score, 1)}</b></span>
      <span>弱さスコア<b class="num neg-ink">${sign(s.w_score, 1)}</b></span>
      <span>連続<b>${streakText(s)}</b></span>
      <span>β（60日）<b class="num">${s.beta == null ? "—" : s.beta.toFixed(2)}</b></span>
      <span>普段のブレ幅<b class="num">${s.sigma == null ? "—" : s.sigma.toFixed(2) + "pt"}</b></span>
    </div>
    ${boxesHTML(s.window)}
    <div class="chart-title">スコアの推移</div>
    <p class="chart-sub">赤い点は「2日続けて負け」でリセットした日です。</p>
    <div class="chart" id="c-score"></div>
    <div class="chart-title">毎日の独自の値動き（騰落率 − β × SOX、%ポイント）</div>
    <p class="chart-sub">グレーの帯は決算の反応日（除外）です。</p>
    <div class="chart" id="c-resid"></div>
    <div class="legend"><span><i style="background:var(--pos)"></i>プラス（勝ち）</span><span><i style="background:var(--neg)"></i>マイナス（負け）</span><span><i style="background:var(--earn)"></i>決算反応日</span></div>
    <div class="chart-title">直近20営業日</div>
    <div class="table-wrap"><table class="days"><thead><tr><th>日付</th><th>騰落率</th><th>SOX</th><th>β</th><th>独自</th><th>強さ</th><th>点数</th><th>スコア</th><th>状態</th></tr></thead><tbody>
    ${rows.slice(-20).reverse().map((r) => `<tr><td>${md(r.d)}</td><td class="${ink(r.r)}">${pct(r.r)}</td><td class="${ink(r.sox)}">${pct(r.sox)}</td><td>${r.b == null ? "—" : r.b.toFixed(2)}</td><td class="${ink(r.e)}">${sign(r.e)}</td><td>${sign(r.z)}</td><td class="${ink(r.p)}">${sign(r.p)}</td><td>${sign(r.s)}</td><td>${STATUS[r.st] || ""}${r.x ? "・リセット" : ""}</td></tr>`).join("")}
    </tbody></table></div>`;
  dlg.querySelector(".dialog-inner").appendChild(tip);
  dlg.showModal();
  bindBoxTips(dlg);
  const draw = () => {
    chart($("#c-score"), rows, { y: (r) => r.s, label: `${s.ticker} のスコアの推移`, tip: dayTip });
    chart($("#c-resid"), rows, { y: (r) => r.e, type: "bar", label: `${s.ticker} の独自の値動き`, tip: dayTip });
  };
  requestAnimationFrame(draw);
  dlg._draw = draw;
}
$("#detail-close").addEventListener("click", () => dlg.close());
dlg.addEventListener("click", (ev) => { if (ev.target === dlg) dlg.close(); });
dlg.addEventListener("close", () => { hideTip(); document.querySelector("body > .viz-root:not(.tooltip)").appendChild(tip); dlg._draw = null; });
addEventListener("resize", () => { if (dlg.open && dlg._draw) dlg._draw(); });

function bindBoxTips(root) {
  root.querySelectorAll("[data-tip]").forEach((el) => {
    el.addEventListener("pointerenter", (ev) => showTip(esc(el.dataset.tip), ev.clientX, ev.clientY));
    el.addEventListener("pointermove", (ev) => showTip(esc(el.dataset.tip), ev.clientX, ev.clientY));
    el.addEventListener("pointerleave", hideTip);
  });
}

/* ---------- 傾向 ---------- */
function agoText(ago) { return ago <= 1 ? "本日" : `${ago - 1}営業日前`; }

function trendCard(t, weak, lb, isStock) {
  const word = weak ? "弱" : "強";
  const tags = (items, fmt) => items.length
    ? items.map((x) => `<span class="tag"><b>${esc(x.name)}</b> <small>${fmt(x)}</small></span>`).join("")
    : `<span class="hint">該当なし</span>`;
  const lastingNames = new Set(t.lasting.map((x) => x.name));
  const frequent = t.frequent.filter((x) => !lastingNames.has(x.name) && x.pos_days >= Math.ceil(lb / 2));
  return `<div class="trend-card">
    <h4 class="${weak ? "neg" : "pos"}">${word}い${isStock ? "銘柄" : "サブセクター"}</h4>
    <dl>
      <dt>${word}い状態が続いている</dt>
      <dd>${tags(t.lasting, (x) => `${x.run}日連続`)}</dd>
      <dt>連続ではないが${word}い日が多い（直近${lb}日中）</dt>
      <dd>${tags(frequent, (x) => `${x.pos_days}日`)}</dd>
      <dt>新たに${word}くなった</dt>
      <dd>${tags(t.new, (x) => x.run === 1 ? "本日から" : `${x.run}日目`)}</dd>
      <dt>${word}い状態が途切れた</dt>
      <dd>${tags(t.faded, (x) => `${x.prev_run}日続いて${agoText(x.ended_ago)}途切れた`)}</dd>
    </dl>
  </div>`;
}

function renderTrends() {
  const T = DATA.trends;
  if (!T) { $("#trends").innerHTML = ""; return; }
  const lb = T.lookback;
  $("#trend-title").textContent = `傾向（直近${lb}営業日）`;
  const top = (arr) => (arr && arr.length ? arr[0] : null);
  const phrase = (x, word) => x ? `<b>${esc(x.name)}</b>（${x.run}日連続で${word}い）` : `なし`;
  const gS = top(T.groups.strong.lasting), gW = top(T.groups.weak.lasting);
  const sS = top(T.stocks.strong.lasting), sW = top(T.stocks.weak.lasting);
  $("#trends").innerHTML = `
    <div class="trend-lead">
      いちばん長く強い状態が続いているのは、サブセクターでは ${phrase(gS, "強")}、銘柄では ${phrase(sS, "強")}。<br>
      いちばん長く弱い状態が続いているのは、サブセクターでは ${phrase(gW, "弱")}、銘柄では ${phrase(sW, "弱")}。
    </div>
    <div class="trend-block"><h3>サブセクター</h3><div class="trend-cols">
      ${trendCard(T.groups.strong, false, lb, false)}${trendCard(T.groups.weak, true, lb, false)}
    </div></div>
    <div class="trend-block"><h3>銘柄</h3><div class="trend-cols">
      ${trendCard(T.stocks.strong, false, lb, true)}${trendCard(T.stocks.weak, true, lb, true)}
    </div></div>`;
}

/* ---------- 起動 ---------- */
async function main() {
  const demo = new URLSearchParams(location.search).has("demo");
  try {
    const res = await fetch(demo ? "data.demo.json" : "data.json", { cache: "no-cache" });
    if (!res.ok) throw new Error(res.status);
    DATA = await res.json();
  } catch (e) {
    $("#meta").textContent = "データがまだありません。GitHub Actions の「update」を実行すると作成されます。";
    return;
  }
  const b = DATA.benchmark;
  const gen = new Date(DATA.generated_at);
  $("#meta").innerHTML = `基準日 <b>${md(DATA.as_of)}</b> ／ ${esc(b.name)} <b class="${ink(b.ret)}">${pct(b.ret)}</b>
    ／ 更新 ${gen.toLocaleString("ja-JP", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}
    ${DATA.missing && DATA.missing.length ? `<br>取得できなかった銘柄: ${DATA.missing.map(esc).join(", ")}` : ""}`;
  $("#demo-banner").hidden = !DATA.demo;
  renderGroups("strong", $("#groups-strong"));
  renderGroups("weak", $("#groups-weak"));
  renderFilters();
  renderStocks();
  renderTrends();
}
main();
