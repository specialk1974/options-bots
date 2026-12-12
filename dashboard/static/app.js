const $ = (id) => document.getElementById(id);
const money = (n, sign = false) => {
  if (n === null || n === undefined) return "–";
  const s = Math.abs(n).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: Math.abs(n) >= 10000 ? 0 : 2 });
  return (n < 0 ? "-" : sign && n > 0 ? "+" : "") + s;
};
const cls = (n) => (n > 0 ? "pos" : n < 0 ? "neg" : "");
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const tm = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", timeZone: "America/New_York" });
const dt = (iso) => new Date(iso).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "America/New_York" });

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail; } catch {} throw new Error(m); }
  return r.json();
}
function toast(msg) { const t = $("toast"); t.textContent = msg; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 3000); }

let state = null, strategies = [], riskDirty = false, autoDirty = false;

function statusDot(b) {
  const s = b.status || "";
  if (b.position) return "trade";
  if (s === "Scanning") return "scan";
  if (s === "Error") return "err";
  if (/Paused|cap|Kill|Done/.test(s)) return "stop";
  return "";
}

function renderBots(bots) {
  const root = $("bots");
  if (root.children.length !== bots.length) {
    root.innerHTML = bots.map((b) => `<div class="bot" id="bot-${b.id}"></div>`).join("");
  }
  for (const b of bots) {
    const el = $("bot-" + b.id);
    if (el.contains(document.activeElement) && document.activeElement.tagName === "SELECT") continue;
    el.classList.toggle("intrade", !!b.position);
    const wr = b.win_rate ?? 0;
    const p = b.position;
    el.innerHTML = `
      <div class="head"><div><div class="name">${esc(b.name)}</div><div class="tick">${esc(b.symbol)} $${b.price.toFixed(2)} · ${b.dte}DTE</div></div>
        <div class="status"><span class="dot ${statusDot(b)}"></span>${esc(b.status)}</div></div>
      <select data-bot="${b.id}" aria-label="Strategy">${strategies.map((s) => `<option value="${s.name}" ${s.name === b.strategy ? "selected" : ""}>${esc(s.label)}</option>`).join("")}</select>
      ${rankNote(b)}
      ${autoNote(b)}
      ${b.default_strategy && b.strategy !== b.default_strategy && !autoSwitchedHere(b) ? `<div class="stratnote">Switched from its usual ${esc((strategies.find((s) => s.name === b.default_strategy) || {}).label || b.default_strategy)}. <a href="#" data-restore="${b.id}" data-strat="${b.default_strategy}">Switch back</a></div>` : ""}
      <div class="stats">
        <div class="stat"><div class="l">Today</div><div class="v ${cls(b.day_pnl)}">${money(b.day_pnl, true)}</div></div>
        <div class="stat"><div class="l">All-time</div><div class="v ${cls(b.total_pnl)}">${money(b.total_pnl, true)}</div></div>
        <div class="stat"><div class="l">Win rate</div><div class="v">${b.win_rate === null ? "–" : wr + "%"}</div><div class="bar"><i style="width:${wr}%"></i></div></div>
        <div class="stat"><div class="l">Trades</div><div class="v">${b.trades}</div><div class="l">${b.wins} won · ${b.trades_today} today</div></div>
      </div>
      ${p ? `<div class="posbox"><div class="d">${p.qty}× ${esc(p.description)}</div>
              <div>${p.kind === "long_option" ? "Paid" : "Credit"} $${p.entry.toFixed(2)} · now $${p.mark.toFixed(2)} · <b class="${cls(p.unrealized)}">${money(p.unrealized, true)} (${p.return_pct > 0 ? "+" : ""}${p.return_pct}%)</b></div>
              <div class="muted">${esc(p.reason)}</div></div>`
          : `<div class="posbox empty">No open trade</div>`}
      <div class="last">${esc(b.last_action)}</div>
      <div class="actions">
        <button class="btn small" data-pause="${b.id}" data-paused="${b.paused}">${b.paused ? "▶ Resume" : "⏸ Pause"}</button>
        ${p ? `<button class="btn small" data-close="${b.id}">Close trade</button>` : ""}
      </div>`;
  }
}

function rankNote(b) {
  const r = b.rank;
  if (!r || r.rank === null) return `<div class="ranknote muted">Rank: no closed trades yet</div>`;
  const pf = r.profit_factor === null ? "no losses" : r.profit_factor;
  return `<div class="ranknote" title="Score out of 100 from profit factor (50 pts), win rate (30 pts) and average win vs average loss (20 pts). Average win ${money(r.avg_win)}, average loss ${money(r.avg_loss)}.">`
    + `<b class="rk rk${r.rank}">#${r.rank}</b> of ${r.of} · score <b>${Math.round(r.score)}</b>/100 · profit factor ${pf}</div>`;
}
const stratLabel = (n) => (strategies.find((s) => s.name === n) || {}).label || n;
const autoSwitchedHere = (b) => b.auto && b.auto.last_switch && b.auto.last_switch.to === b.strategy;
function autoNote(b) {
  const a = b.auto, on = state && state.auto_switch && state.auto_switch.enabled;
  let html = "";
  if (autoSwitchedHere(b)) {
    const ls = a.last_switch;
    html += `<div class="stratnote auto" title="${esc(ls.pick)}">🔁 Auto-switched from ${esc(stratLabel(ls.from))} on ${dt(ls.ts)}: ${esc(ls.why)}.`
      + (b.default_strategy && b.strategy !== b.default_strategy ? ` <a href="#" data-restore="${b.id}" data-strat="${b.default_strategy}">Back to its usual ${esc(stratLabel(b.default_strategy))}</a>` : "") + `</div>`;
  }
  if (on && a) {
    const seen = Math.min(a.trades, a.needed);
    const nums = a.win_rate === null ? "" : ` · ${a.win_rate}% won · profit factor ${a.profit_factor === null ? "no losses" : a.profit_factor}`;
    html += `<div class="autoreview ${a.failing ? "bad" : ""}" title="Auto-switch reviews this strategy after ${a.needed} trades on it and moves the bot to the best strategy for ${esc(b.symbol)} if it's underperforming">`
      + (a.trades < a.needed ? `Auto-switch review: ${seen}/${a.needed} trades${nums}` : `Auto-switch: last ${state.auto_switch.review_trades} trades${nums}${a.failing ? " · underperforming" : " · on track"}`) + `</div>`;
  }
  return html;
}

function renderAutoSwitch(s) {
  const a = s.auto_switch;
  if (!a) return;
  if (!autoDirty) {
    $("asEnabled").checked = a.enabled; $("asReview").value = a.review_trades; $("asWin").value = a.min_win_rate;
    $("asPf").value = a.min_profit_factor; $("asCompare").value = a.compare_trades; $("asProven").value = a.min_compare_trades;
  }
}
async function renderSwitchLog() {
  const rows = await api("/api/autoswitch/log");
  $("switchLog").tBodies[0].innerHTML = rows.length ? rows.slice(0, 30).map((r) => `<tr><td>${dt(r.ts)}</td><td>${esc(r.bot)}</td><td>${esc(stratLabel(r.from))} → <b>${esc(stratLabel(r.to))}</b></td><td class="muted">${esc(r.why)}</td><td class="muted">${esc(r.pick)}</td></tr>`).join("")
    : `<tr><td colspan="5" class="muted">No automatic switches yet</td></tr>`;
}

function renderHeader(s) {
  const r = s.risk;
  $("clock").textContent = `v${s.version || ""} · ${s.replay ? (s.replay.simulated ? "replay, simulated prices" : "replay of real prices") : s.demo ? "practice prices" : "live prices"} · ${s.real_money ? "REAL MONEY" : "paper money"}`;
  $("noticeBar").hidden = !s.notice; $("noticeBar").textContent = s.notice || "";
  $("noticeBar").className = "noticebar" + (s.notice_level === "bad" ? " bad" : s.notice_level === "warn" ? " warnbar" : "");
  $("badges").innerHTML = [
    s.replay ? `<span class="badge demo">REPLAY · ${s.replay.simulated ? "simulated" : "real"} prices</span>` : s.demo ? `<span class="badge demo">PRACTICE PRICES</span>` : `<span class="badge on">LIVE PRICES</span>`,
    s.real_money ? `<span class="badge real">REAL MONEY · ${s.real_money.armed ? "trading" : s.real_money.halted ? "stopped for today" : "waiting for confirm"}</span>`
      : `<span class="badge on">PAPER · ${s.broker === "sim" ? "simulated balance" : "Alpaca paper"}</span>`,
    `<span class="badge ${r.kill_switch_enabled ? (r.kill_switch_engaged ? "warn" : "on") : "off"}">Kill switch: ${r.kill_switch_enabled ? (r.kill_switch_engaged ? "ENGAGED" : "armed") : "off"}</span>`,
    `<span class="badge ${r.loss_cap_enabled ? (r.cap_hit_today ? "warn" : "on") : "off"}">Loss cap: ${r.loss_cap_enabled ? (r.cap_hit_today ? "HIT" : money(r.max_daily_loss)) : "off"}</span>`,
  ].join("");
  const k = $("killBtn");
  k.disabled = !r.kill_switch_enabled && !s.real_money;
  k.classList.toggle("engaged", r.kill_switch_engaged);
  k.textContent = r.kill_switch_engaged ? "RESET KILL SWITCH" : "KILL SWITCH";
  k.title = r.kill_switch_enabled ? "Close every trade and stop all bots" : "Turn the kill switch on in Safety settings first";
  if (!riskDirty) {
    $("ksEnabled").checked = r.kill_switch_enabled; $("capEnabled").checked = r.loss_cap_enabled;
    $("capMax").value = r.max_daily_loss; $("capBot").value = r.per_bot_max_daily_loss;
  }
  $("equity").textContent = money(s.equity);
  $("startBal").textContent = `started with ${money(s.starting_balance)}`;
  for (const [id, v] of [["dayPnl", s.day_pnl], ["totPnl", s.total_pnl]]) { $(id).textContent = money(v, true); $(id).className = "val " + cls(v); }
  $("winRate").textContent = s.win_rate === null ? "–" : s.win_rate + "%";
  $("tradeCount").textContent = `${s.trades} closed trades`;
  $("openPos").textContent = s.open_positions;
  if (window.renderReal) window.renderReal(s);
  $("verInfo").textContent = `version ${s.version}`;
  renderUpdate(s.update, s);
  $("errorBar").hidden = !s.error; $("errorBar").textContent = s.error ? "Problem talking to the market data: " + s.error : "";
}

function renderBoard(rows) {
  $("board").tBodies[0].innerHTML = rows.length ? rows.map((r) => `<tr><td>${r.rank}</td><td>${esc(r.strategy)}</td><td>${esc(r.symbol)}</td><td>${r.trades}</td>
    <td>${r.win_rate}%</td><td>${r.profit_factor === null ? "no losses" : r.profit_factor}</td><td class="pos">${money(r.avg_win)}</td><td class="neg">${money(r.avg_loss)}</td><td class="${cls(r.pnl)}"><b>${money(r.pnl, true)}</b></td><td><b>${Math.round(r.score)}</b></td></tr>`).join("")
    : `<tr><td colspan="10" class="muted">No closed trades yet</td></tr>`;
}

function renderFeed(ev) {
  $("feed").innerHTML = ev.map((e) => `<li class="${e.level}"><span class="t">${tm(e.ts)}</span><b>${esc(e.bot)}</b>${esc(e.msg)}</li>`).join("");
}

async function renderTrades() {
  const rows = await api("/api/trades?limit=100");
  const names = Object.fromEntries((state?.bots || []).map((b) => [b.id, b.name]));
  $("trades").tBodies[0].innerHTML = rows.length ? rows.map((t) => `<tr><td>${dt(t.closed_at)}</td><td>${esc(names[t.bot_id] || t.bot_id)}</td><td>${esc(t.description)}</td><td>${t.qty}</td>
    <td>$${t.entry_price.toFixed(2)}</td><td>$${t.exit_price.toFixed(2)}</td><td class="${cls(t.pnl)}"><b>${money(t.pnl, true)}</b></td><td class="muted">${esc(t.exit_reason)}</td></tr>`).join("")
    : `<tr><td colspan="8" class="muted">No closed trades yet</td></tr>`;
}

async function renderChart() {
  const pts = await api("/api/equity");
  const box = $("chart");
  if (!box.clientWidth) return;   // dashboard tab hidden (Backtest Lab open)
  if (pts.length < 2) { box.innerHTML = `<div class="muted" style="padding:20px">The chart fills in once the market is open.</div>`; return; }
  const W = box.clientWidth, H = box.clientHeight, pl = 64, pr = 12, pt = 10, pb = 24;
  const ys = pts.map((p) => p.equity), lo = Math.min(...ys), hi = Math.max(...ys), pad = Math.max((hi - lo) * 0.1, 10);
  const y0 = lo - pad, y1 = hi + pad;
  const X = (i) => pl + (i / (pts.length - 1)) * (W - pl - pr), Y = (v) => pt + (1 - (v - y0) / (y1 - y0)) * (H - pt - pb);
  const start = state?.starting_balance ?? ys[0];
  const ticks = [0, 1, 2, 3].map((k) => y0 + ((y1 - y0) * k) / 3);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p.equity).toFixed(1)}`).join("");
  const up = ys[ys.length - 1] >= start;
  const color = up ? "#22c55e" : "#ef4444";
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Account value over time">
    ${ticks.map((t) => `<line x1="${pl}" x2="${W - pr}" y1="${Y(t)}" y2="${Y(t)}" stroke="#1f2633"/><text x="${pl - 8}" y="${Y(t) + 4}" fill="#8a95a8" font-size="11" text-anchor="end">${money(t)}</text>`).join("")}
    ${start > y0 && start < y1 ? `<line x1="${pl}" x2="${W - pr}" y1="${Y(start)}" y2="${Y(start)}" stroke="#8a95a8" stroke-dasharray="4 4" opacity=".6"/>` : ""}
    <path d="${line}L${X(pts.length - 1)},${H - pb}L${pl},${H - pb}Z" fill="${color}" opacity=".08"/>
    <path d="${line}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round"/>
    <text x="${pl}" y="${H - 6}" fill="#8a95a8" font-size="11">${dt(pts[0].ts)}</text>
    <text x="${W - pr}" y="${H - 6}" fill="#8a95a8" font-size="11" text-anchor="end">${dt(pts[pts.length - 1].ts)}</text>
    <line id="xh" y1="${pt}" y2="${H - pb}" stroke="#8a95a8" opacity="0"/><circle id="xd" r="4" fill="${color}" stroke="#141922" stroke-width="2" opacity="0"/>
    <rect x="${pl}" y="0" width="${W - pl - pr}" height="${H}" fill="transparent" id="hit"/></svg><div class="tip" id="tip" hidden></div>`;
  $("eqRange").textContent = `since ${dt(pts[0].ts)}`;
  const hit = $("hit"), tip = $("tip");
  hit.addEventListener("mousemove", (e) => {
    const rect = box.getBoundingClientRect();
    const i = Math.round(((e.clientX - rect.left - pl) / (W - pl - pr)) * (pts.length - 1));
    const p = pts[Math.max(0, Math.min(pts.length - 1, i))], x = X(pts.indexOf(p)), y = Y(p.equity);
    $("xh").setAttribute("x1", x); $("xh").setAttribute("x2", x); $("xh").setAttribute("opacity", ".5");
    $("xd").setAttribute("cx", x); $("xd").setAttribute("cy", y); $("xd").setAttribute("opacity", "1");
    tip.hidden = false; tip.innerHTML = `${dt(p.ts)}<br><b>${money(p.equity)}</b> <span class="${cls(p.equity - start)}">${money(p.equity - start, true)}</span>`;
    tip.style.left = Math.min(x + 10, W - 170) + "px"; tip.style.top = Math.max(y - 40, 0) + "px";
  });
  hit.addEventListener("mouseleave", () => { tip.hidden = true; $("xh").setAttribute("opacity", "0"); $("xd").setAttribute("opacity", "0"); });
}

async function refresh() {
  try {
    state = await api("/api/state");
    strategies = state.strategies;
    renderHeader(state); renderBots(state.bots); window.__lastState = state; if (window.renderCity) renderCity(state); renderBoard(state.leaderboard); renderFeed(state.events); renderAutoSwitch(state);
  } catch (e) { $("clock").textContent = "Can't reach the bots. Is run.py still running?"; }
}
let slow = 0;
async function loop() {
  await refresh();
  if (slow++ % 3 === 0) { renderTrades().catch(() => {}); renderSwitchLog().catch(() => {}); if (!$("chart").matches(":hover")) renderChart().catch(() => {}); }
}

document.addEventListener("change", async (e) => {
  const id = e.target.dataset.bot;
  if (id) {
    try { await api(`/api/bots/${id}/strategy`, { strategy: e.target.value }); toast("Strategy switched"); } catch (err) { toast(err.message); }
    e.target.blur(); refresh();
  }
  if (["ksEnabled", "capEnabled", "capMax", "capBot"].includes(e.target.id)) riskDirty = true;
  if (["asEnabled", "asReview", "asWin", "asPf", "asCompare", "asProven"].includes(e.target.id)) autoDirty = true;
});
document.addEventListener("click", async (e) => {
  const t = e.target;
  if (t.dataset && t.dataset.restore) {
    e.preventDefault();
    try { await api(`/api/bots/${t.dataset.restore}/strategy`, { strategy: t.dataset.strat }); toast("Switched back"); refresh(); } catch (err) { toast(err.message); }
    return;
  }
  try {
    if (t.dataset.pause) { await api(`/api/bots/${t.dataset.pause}/pause`, { paused: t.dataset.paused !== "true" }); refresh(); }
    if (t.dataset.close && confirmClose(t)) { await api(`/api/bots/${t.dataset.close}/close`, {}); toast("Trade closed"); refresh(); }
  } catch (err) { toast(err.message); }
});
function confirmClose(btn) {
  // two-click confirm instead of a browser popup
  if (btn.dataset.armed) return true;
  btn.dataset.armed = "1"; btn.textContent = "Click again to close";
  setTimeout(() => { delete btn.dataset.armed; }, 3000);
  return false;
}
$("killBtn").addEventListener("click", async (e) => {
  try {
    if (state.risk.kill_switch_engaged) { await api("/api/kill/reset", {}); toast("Kill switch reset"); }
    else if (confirmClose(e.target)) { await api("/api/kill", {}); toast("Kill switch engaged: everything closed"); }
  } catch (err) { toast(err.message); }
  refresh();
});
$("saveRisk").addEventListener("click", async () => {
  try {
    await api("/api/risk", { kill_switch_enabled: $("ksEnabled").checked, loss_cap_enabled: $("capEnabled").checked,
      max_daily_loss: +$("capMax").value, per_bot_max_daily_loss: +$("capBot").value });
    riskDirty = false; toast("Safety settings saved");
  } catch (err) { toast(err.message); }
  refresh();
});
$("saveAuto").addEventListener("click", async () => {
  try {
    await api("/api/autoswitch", { enabled: $("asEnabled").checked, review_trades: +$("asReview").value, min_win_rate: +$("asWin").value,
      min_profit_factor: +$("asPf").value, compare_trades: +$("asCompare").value, min_compare_trades: +$("asProven").value });
    autoDirty = false; toast("Auto-switch settings saved");
  } catch (err) { toast(err.message); }
  refresh(); renderSwitchLog().catch(() => {});
});
async function loadSettings() {
  const st = await api("/api/settings");
  $("setMode").value = st.mode || (state && state.mode) || "demo";
  $("setSpeed").value = String(st.replay_speed ?? 2); $("setDays").value = String(st.replay_days ?? 5);
  showReplayOpts();
  $("setKey").placeholder = st.alpaca_api_key || "paste key";
  $("setSecret").placeholder = st.alpaca_secret_key || "paste secret";
  $("setPaperOrders").checked = st.paper_orders !== false;
  showKeyState(st);
  $("setGh").placeholder = st.github_token || "GitHub token";
  $("setAuto").checked = st.auto_update !== false;
  $("alHook").placeholder = st.discord_webhook || "https://discord.com/api/webhooks/…";
  for (const [id, k] of AL_KEYS) $(id).checked = !!st[k];
  renderAlerts(st);
}
const AL_KEYS = [["alOn", "alerts_enabled"], ["alTrades", "alert_trades"], ["alOpens", "alert_opens"], ["alMarket", "alert_market"],
  ["alWarn", "alert_warnings"], ["alApp", "alert_app"], ["alReplay", "alert_replay"]];
async function renderAlerts(st) {
  let info = {};
  try { info = await api("/api/alerts"); } catch (e) {}
  const set = !!(st.discord_webhook || info.configured);
  const [lbl, cls] = !set ? ["Not set up", "idle"] : !st.alerts_enabled ? ["Off", "idle"] : info.last_error ? ["Problem", "bad"] : ["On", "ok"];
  $("alState").textContent = lbl; $("alState").className = "updstate " + cls;
  $("alMeta").textContent = info.last_error ? info.last_error : info.last_sent ? `Last alert sent ${info.last_sent}` : (set ? "" : "No webhook saved yet.");
  if (!set) $("alHelp").open = true;
}
$("alSave").addEventListener("click", async () => {
  const body = { discord_webhook: $("alHook").value };
  for (const [id, k] of AL_KEYS) body[k] = $(id).checked;
  try { await api("/api/settings", body); $("alHook").value = ""; toast("Alert settings saved"); loadSettings(); }
  catch (err) { toast(err.message); }
});
$("alTest").addEventListener("click", async () => {
  $("alTest").disabled = true;
  try { await api("/api/alerts/test", { webhook: $("alHook").value }); toast("Test message sent. Check Discord."); }
  catch (err) { toast(err.message); }
  $("alTest").disabled = false;
});
$("saveSettings").addEventListener("click", async () => {
  try {
    await api("/api/settings", { mode: $("setMode").value, replay_speed: +$("setSpeed").value, replay_days: +$("setDays").value, alpaca_api_key: $("setKey").value, alpaca_secret_key: $("setSecret").value, paper_orders: $("setPaperOrders").checked,
      github_token: $("setGh").value, auto_update: $("setAuto").checked });
    await api("/api/restart", {});
    toast("Saved. Restarting…");
    setTimeout(() => location.reload(), 6000);
  } catch (err) { toast(err.message); }
});
function showKeyState(st, test) {
  const el = $("keyState");
  const k = !!st.alpaca_api_key, sc = !!st.alpaca_secret_key;
  let msg, cls;
  if (test) {
    if (test.ok) {
      const a = test.account || {};
      msg = `Connected to your Alpaca paper account${a.number ? " " + esc(a.number) : ""} (equity ${money(a.equity)}).`
        + (test.warning ? " " + esc(test.warning) : "")
        + (test.needs_restart ? " The app is still on practice prices: click Save &amp; restart (with Market data set to Live) to switch." : "");
      cls = test.warning ? "warn" : "ok";
    } else { msg = "Not connected: " + esc(test.error || "unknown problem"); cls = "bad"; }
  } else if (k && sc) { msg = "Paper key and secret are saved. Click Test keys to check them with Alpaca."; cls = "idle"; }
  else if (k || sc) { msg = `Only the ${k ? "key" : "secret"} is saved. Paste the ${k ? "secret" : "key"} too, then Save &amp; restart.`; cls = "bad"; }
  else { msg = "No paper keys saved, so Live mode runs on practice prices. Paste your Alpaca PAPER key and secret above."; cls = "bad"; }
  el.innerHTML = msg; el.className = "keystate small " + cls;
}
$("testKeys").addEventListener("click", async () => {
  $("testKeys").disabled = true; $("keyState").textContent = "Checking with Alpaca…"; $("keyState").className = "keystate small idle";
  try {
    const st = await api("/api/settings");
    const res = await api("/api/alpaca/test", { key: $("setKey").value, secret: $("setSecret").value });
    showKeyState(st, res);
  } catch (err) { showKeyState({}, { ok: false, error: err.message }); }
  $("testKeys").disabled = false;
});
let helpShown = false;
const UPD_LABEL = { idle: ["Not checked", "idle"], no_token: ["Needs token", "bad"], checking: ["Checking…", "busy"],
  up_to_date: ["Up to date", "ok"], downloading: ["Downloading", "busy"], ready: ["Ready to install", "ready"],
  installing: ["Installing…", "busy"], error: ["Problem", "bad"], source: ["Update available", "ready"] };
function renderUpdate(u, s) {
  $("dataDir").textContent = s.data_dir || "";
  const modeName = { live: "Live", replay: "Replay", demo: "Practice" }[s.mode] || s.mode;
  $("acctMode").textContent = `showing the ${modeName} account`;
  const rp = s.replay;
  $("startOver").textContent = startArmed ? `Click again to wipe the ${modeName} account` : (s.mode === "replay" && rp && rp.finished ? "Start a new replay" : `Start over (${modeName})…`);
  $("tempBar").hidden = !(u && u.from_temp);
  if (!u) { $("updState").textContent = "Off"; $("updStatus").textContent = "Updates are not set up in this copy."; return; }
  const [lbl, cls] = UPD_LABEL[u.state] || [u.state, "idle"];
  $("updState").textContent = lbl; $("updState").className = "updstate " + cls;
  $("updStatus").textContent = u.status;
  $("updBar").hidden = u.state !== "downloading"; $("updBarFill").style.width = (u.progress || 0) + "%";
  $("installNow").hidden = u.state !== "ready";
  $("updLink").href = u.release_url || "#"; $("updLink").hidden = !u.release_url;
  $("updMeta").textContent = `You have v${u.version}` + (u.latest ? ` · newest is v${u.latest}` : "") + (u.last_checked ? ` · last checked ${u.last_checked}` : "") + (u.token_set ? "" : " · no update token saved");
  if (!helpShown && (u.state === "no_token" || (u.state === "error" && /token/i.test(u.status)))) { helpShown = true; $("tokenHelp").open = true; }
  const b = $("updBanner");
  if (u.state === "ready" || u.state === "installing") {
    b.className = "noticebar updbanner"; b.hidden = false;
    b.innerHTML = u.state === "ready" ? `Update v${u.latest} is downloaded. <button class="btn go" onclick="installUpdate()">Install now</button> <span class="muted">or it installs by itself when no bot is in a trade. Your account carries over.</span>` : "Installing the update. The app will close and reopen in a few seconds…";
  } else if (u.state === "no_token" || (u.state === "error" && /token/i.test(u.status))) {
    b.className = "noticebar updbanner bad"; b.hidden = false;
    b.textContent = "Automatic updates aren't working: " + u.status + " (see Updates at the bottom of the page)";
  } else b.hidden = true;
}
async function installUpdate() {
  try { await api("/api/update/install", {}); toast("Installing update. The app will reopen in a few seconds…"); setTimeout(() => location.reload(), 15000); }
  catch (err) { toast(err.message); }
}
window.installUpdate = installUpdate;
$("installNow").addEventListener("click", installUpdate);
$("checkUpdate").addEventListener("click", async () => {
  $("updState").textContent = "Checking…"; $("updState").className = "updstate busy";
  try { const u = await api("/api/update/check", {}); if (state) renderUpdate(u, state); } catch (err) { toast(err.message); }
});
$("moveDesk").addEventListener("click", async () => {
  try { const r = await api("/api/app/move-to-desktop", {}); toast("Copied to " + r.path + ". Reopening from the Desktop…"); }
  catch (err) { toast(err.message); }
});
let startArmed = false, startTimer = null;
$("startOver").addEventListener("click", async () => {
  const mode = state ? state.mode : "demo";
  if (!startArmed) {
    startArmed = true; $("startOver").classList.add("armed");
    if (state) renderUpdate(state.update, state);
    clearTimeout(startTimer);
    startTimer = setTimeout(() => { startArmed = false; $("startOver").classList.remove("armed"); if (state) renderUpdate(state.update, state); }, 6000);
    return;
  }
  startArmed = false; $("startOver").classList.remove("armed");
  try { await api("/api/account/reset", { mode, confirm: "START OVER" }); toast("Starting over (a backup was kept). Restarting…"); setTimeout(() => location.reload(), 6000); }
  catch (err) { toast(err.message); }
});
loadSettings().catch(() => {});
window.addEventListener("resize", () => renderChart().catch(() => {}));
loop(); setInterval(loop, 2000);

// ---------- Sydney / New York clocks ----------
function fmtTime(tz) { return new Date().toLocaleTimeString("en-AU", { timeZone: tz, hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true }); }
function fmtDate(tz) { return new Date().toLocaleDateString("en-AU", { timeZone: tz, weekday: "short", day: "numeric", month: "short" }); }
function span(ms) {
  if (ms <= 0) return "now";
  const m = Math.floor(ms / 60000), d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60), mm = m % 60;
  return (d ? d + "d " : "") + (d || h ? h + "h " : "") + mm + "m";
}
const STATE_TEXT = { open: "US market OPEN", premarket: "Pre-market", afterhours: "After hours", closed: "US market closed" };
let lastMkt = null, warned = null, muted = localStorage.getItem("muted") === "1";
function chime(kind) {
  if (muted) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const notes = kind === "open" ? [660, 880, 1320] : kind === "close" ? [880, 660, 440] : [880, 880];
    notes.forEach((f, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain(); o.type = "sine"; o.frequency.value = f;
      o.connect(g); g.connect(ctx.destination);
      const t = ctx.currentTime + i * 0.22; g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.5);
      o.start(t); o.stop(t + 0.55);
    });
  } catch {}
}
function banner(text, kind) {
  const b = $("alertBanner"); b.textContent = text; b.className = "alertbanner " + kind; b.hidden = false;
  clearTimeout(b._h); b._h = setTimeout(() => (b.hidden = true), 12000);
  chime(kind);
}
$("alertBanner").addEventListener("click", () => ($("alertBanner").hidden = true));
$("bell").textContent = muted ? "🔕" : "🔔";
$("bell").addEventListener("click", () => { muted = !muted; localStorage.setItem("muted", muted ? "1" : "0"); $("bell").textContent = muted ? "🔕" : "🔔"; if (!muted) chime("warn"); });
function showReplayOpts() { document.querySelectorAll(".rponly").forEach((el) => (el.style.display = $("setMode").value === "replay" ? "" : "none")); }
$("setMode").addEventListener("change", showReplayOpts);

function tickClocks() {
  $("clkSyd").textContent = fmtTime("Australia/Sydney"); $("dateSyd").textContent = fmtDate("Australia/Sydney");
  $("clkNy").textContent = fmtTime("America/New_York"); $("dateNy").textContent = fmtDate("America/New_York");
  if (!state || !state.us_market) return;
  const um = state.us_market, m = $("mkt");
  m.className = "mkt " + um.state;
  $("mktState").textContent = (state.replay ? "Real " : "") + (STATE_TEXT[um.state] || "US market");
  const open = um.state === "open", t = new Date(open ? um.next_close : um.next_open), left = t - Date.now();
  const syd = t.toLocaleString("en-AU", { timeZone: "Australia/Sydney", weekday: "short", hour: "numeric", minute: "2-digit", hour12: true });
  $("mktCount").textContent = open ? `closes in ${span(left)} (${syd} Sydney)` : `opens in ${span(left)} (${syd} Sydney)`;
  if (open) { const total = 6.5 * 3600e3; $("mktBar").style.width = Math.max(0, Math.min(100, 100 * (1 - left / total))) + "%"; } else $("mktBar").style.width = "0%";
  // alerts
  if (lastMkt && lastMkt !== um.state) {
    if (um.state === "open") banner("🔔 The US stock market is now OPEN. Live bots are trading.", "open");
    else if (lastMkt === "open" && (um.state === "afterhours" || um.state === "closed")) banner("🔔 The US stock market has CLOSED for the day.", "close");
  }
  lastMkt = um.state;
  if (!open && left > 0 && left <= 10 * 60e3 && warned !== um.next_open) { warned = um.next_open; banner(`⏰ The US stock market opens in ${Math.ceil(left / 60e3)} minutes.`, "warn"); }
  // replay clock
  const rp = state.replay;
  $("rp").hidden = !rp;
  if (rp) {
    const now = new Date(state.now);
    $("rp").className = "mkt replay " + (rp.finished ? "closed" : state.market_open ? "open" : "closed");
    $("rpState").textContent = rp.finished ? "Replay finished" : "Replay " + now.toLocaleString("en-AU", { timeZone: "America/New_York", weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true }) + " NY";
    $("rpCount").textContent = rp.finished ? "Start a new replay in Settings (bottom of the page)" : `${rp.simulated ? "simulated prices" : "real prices"} · day ${rp.day} of ${rp.days} · 1 min every ${rp.speed}s`;
  }
}
tickClocks(); setInterval(tickClocks, 1000);

// ---------- session reports ----------
function mdToHtml(md) {
  const out = []; let table = null;
  const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|\s)_(.+?)_(?=\s|$)/g, "$1<i>$2</i>");
  for (const line of md.split("\n")) {
    if (line.startsWith("|")) {
      const cells = line.split("|").slice(1, -1).map((c) => c.trim());
      if (cells.every((c) => /^-+$/.test(c))) continue;
      if (!table) { table = []; out.push({ table }); }
      table.push(cells); continue;
    }
    table = null;
    if (line.startsWith("# ")) out.push(`<h1>${inline(line.slice(2))}</h1>`);
    else if (line.startsWith("## ")) out.push(`<h2>${inline(line.slice(3))}</h2>`);
    else if (line.startsWith("- ")) out.push(`<li>${inline(line.slice(2))}</li>`);
    else if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  return out.map((o) => typeof o === "string" ? o : `<table>${o.table.map((r, i) => `<tr>${r.map((c) => i ? `<td>${inline(c)}</td>` : `<th>${inline(c)}</th>`).join("")}</tr>`).join("")}</table>`).join("");
}
function coverText(r) {
  const bits = [];
  if (r.covers === "whole replay" && r.replay) bits.push(r.replay.finished ? `all ${r.replay.days} days` : `day ${r.replay.day} of ${r.replay.days}`);
  else if (r.covers === "trading day" && r.day) bits.push(r.day);
  if (r.opened > 1) bits.push(`app opened ${r.opened}×`);
  return bits.length ? `<div class="muted">${esc(bits.join(" · "))}</div>` : "";
}
// Which filter button a report belongs under. Replay with simulated prices counts as Replay.
function sessKind(r) {
  if (r.mode === "real") return "real";
  if (r.mode === "replay") return "replay";
  if (r.mode === "live") return "paper";
  return "sim"; // practice / demo prices
}
let sessFilter = localStorage.getItem("sessFilter") || "all", lastSessions = null;
const SESS_EMPTY = { all: "No sessions yet", sim: "No simulated sessions yet", replay: "No replay sessions yet", paper: "No live paper sessions yet", real: "No real-money sessions yet" };
async function renderSessions() {
  const d = await api("/api/sessions");
  lastSessions = d; drawSessions();
}
function drawSessions() {
  const d = lastSessions; if (!d) return;
  $("sessFolder").textContent = "Saved in: " + d.folder;
  const counts = { all: d.sessions.length, sim: 0, replay: 0, paper: 0, real: 0 };
  d.sessions.forEach((r) => counts[sessKind(r)]++);
  for (const b of $("sessFilter").querySelectorAll("button[data-kind]")) {
    const k = b.dataset.kind;
    b.classList.toggle("on", k === sessFilter);
    b.dataset.label ??= b.textContent.trim();
    b.innerHTML = esc(b.dataset.label) + `<span class="n">${counts[k]}</span>`;
  }
  const rows = sessFilter === "all" ? d.sessions : d.sessions.filter((r) => sessKind(r) === sessFilter);
  $("sessions").tBodies[0].innerHTML = rows.length ? rows.map((r) => {
    const o = r.overall, a = r.account;
    const best = Object.entries(r.by_bot).filter(([, v]) => v.trades).sort((x, y) => y[1].pnl - x[1].pnl)[0];
    const started = new Date(r.started).toLocaleString("en-AU", { timeZone: "Australia/Sydney", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true });
    return `<tr data-session="${esc(r.session)}"><td>${started} ${r.session === d.current ? '<span class="live-tag">running now</span>' : ""}</td>
      <td>${esc(r.mode)}${r.prices === "simulated" ? " (simulated)" : ""}${coverText(r)}</td><td>v${esc(r.version)}</td><td>${o.trades}</td>
      <td>${o.win_rate === null ? "–" : o.win_rate + "%"}</td><td class="${cls(o.pnl)}"><b>${money(o.pnl, true)}</b></td>
      <td>${o.profit_factor ?? "–"}</td><td>${money(a.max_drawdown)} (${a.max_drawdown_pct}%)</td>
      <td>${best ? esc(best[0]) + " " + money(best[1].pnl, true) : "–"}</td><td class="sess-act"><a class="btn small dl" href="/api/sessions/${encodeURIComponent(r.session)}/download" download title="Download just this report (.zip)">Download</a> <span class="muted">view ›</span></td></tr>`;
  }).join("") : `<tr><td colspan="10" class="muted">${SESS_EMPTY[sessFilter] || SESS_EMPTY.all}</td></tr>`;
}
$("sessFilter").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-kind]"); if (!b) return;
  sessFilter = b.dataset.kind; localStorage.setItem("sessFilter", sessFilter); drawSessions();
});
$("sessions").addEventListener("click", async (e) => {
  if (e.target.closest("a.dl")) return; // the Download button downloads, it doesn't open the report
  const tr = e.target.closest("tr[data-session]"); if (!tr) return;
  try { const r = await api(`/api/sessions/${encodeURIComponent(tr.dataset.session)}/summary`); $("reportBody").innerHTML = mdToHtml(r.markdown); $("reportModal").hidden = false; }
  catch (err) { toast(err.message); }
});
$("closeReport").addEventListener("click", () => ($("reportModal").hidden = true));
$("reportModal").addEventListener("click", (e) => { if (e.target.id === "reportModal") $("reportModal").hidden = true; });
$("openSessions").addEventListener("click", async () => { try { await api("/api/sessions/open-folder", {}); } catch (err) { toast(err.message); } });
renderSessions().catch(() => {}); setInterval(() => renderSessions().catch(() => {}), 30000);
