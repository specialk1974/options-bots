// Saved setups: name a snapshot of every bot's strategy + Backtest Lab settings, load it any time.
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  async function api(path, body) {
    const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail; } catch {} throw new Error(m); }
    return r.json();
  }
  const toast = (m) => { const t = $("toast"); t.textContent = m; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 3500); };
  const pct = (v) => Math.round(v * 100) + "%";
  const NICE = {
    take_profit_pct: (v) => `target +${pct(v)}`, stop_loss_pct: (v) => `stop -${pct(v)}`, max_hold_minutes: (v) => `${v} min limit`,
    max_trades_per_day: (v) => `${v} trades/day`, cooldown_minutes: (v) => `${v} min wait`, max_losses_per_day: (v) => `stop after ${v} losses`,
    skip_lunch: (v) => (v ? "skips lunch" : "trades lunch"), need_trend: (v) => (v ? "with trend only" : "any trend"),
    min_volume_surge: (v) => `volume ${v}x`, trail_after_pct: (v) => `trailing from +${pct(v)}`, trail_giveback_pct: (v) => `give back ${pct(v)}`,
    sizing: (v) => `${v} size`, risk_per_trade_pct: (v) => `risk ${pct(v)}`,
    signal: (v) => ({ call: "sells call spreads", put: "sells put spreads", vwap: "side of VWAP", ema: "side of the EMAs", trend: "with the trend", open: "way the day is going", fade: "fades stretches" }[v] || v),
    short_delta: (v) => `${Math.round(v * 100)} delta`, width: (v) => `$${v} wide`,
    entry_start: (v) => `from ${v}`, entry_end: (v) => `to ${v}`, risk_pct: (v) => `max loss ${pct(v)} of the bot`,
  };
  const label = (n) => ((window.__lastState && window.__lastState.strategies) || []).find((x) => x.name === n)?.label || n;

  function summary(b) {
    const lab = (b.lab_settings || {})[b.strategy] || {};
    const bits = Object.entries(lab).filter(([k, v]) => NICE[k] && v !== null).map(([k, v]) => NICE[k](v));
    return `<b>${esc(b.name)}</b>: ${esc(label(b.strategy))}${bits.length ? " · " + esc(bits.join(", ")) : " · usual settings"}`;
  }

  let data = { profiles: [], replay_auto: "" };
  function draw() {
    $("profAuto").innerHTML = `<option value="">Nothing (keep the usual settings)</option>` +
      data.profiles.map((p) => `<option value="${esc(p.name)}" ${p.name === data.replay_auto ? "selected" : ""}>${esc(p.name)}</option>`).join("");
    $("profTable").innerHTML = data.profiles.length ? `<thead><tr><th>Setup</th><th>Bots</th><th>Saved</th><th></th></tr></thead><tbody>` +
      data.profiles.map((p) => `<tr><td><b>${esc(p.name)}</b>${p.name === data.replay_auto ? ' <span class="muted">(new replays)</span>' : ""}</td>
        <td class="muted">${Object.values(p.bots || {}).map(summary).join("<br>")}</td>
        <td class="muted">${esc(p.saved)}${p.from_mode ? " · " + esc(p.from_mode) : ""}</td>
        <td style="white-space:nowrap"><button class="btn small go" data-load="${esc(p.name)}">Load</button>${p.builtin ? ' <span class="muted">built in</span>' : ` <button class="btn small" data-del="${esc(p.name)}">Delete</button>`}</td></tr>`).join("") + "</tbody>"
      : `<tbody><tr><td class="muted">No saved setups yet. Set your bots up (strategy dropdowns, Backtest Lab Apply), type a name and click Save current setup.</td></tr></tbody>`;
  }
  async function refresh() { try { data = await api("/api/profiles"); draw(); } catch {} }

  $("profSave").addEventListener("click", async () => {
    const name = $("profName").value.trim();
    try {
      if (data.profiles.some((p) => p.name === name) && !$("profSave").dataset.sure) {
        $("profSave").dataset.sure = "1"; $("profSave").textContent = `Click again to replace "${name}"`;
        setTimeout(() => { delete $("profSave").dataset.sure; $("profSave").textContent = "Save current setup"; }, 4000);
        return;
      }
      data = await api("/api/profiles/save", { name }); draw();
      delete $("profSave").dataset.sure; $("profSave").textContent = "Save current setup";
      toast(`Saved "${name}"`); $("profName").value = "";
    } catch (e) { toast(e.message); }
  });
  $("profAuto").addEventListener("change", async (e) => {
    try { data = await api("/api/profiles/replay-auto", { name: e.target.value }); draw();
      toast(e.target.value ? `"${e.target.value}" will load each time a new replay starts` : "New replays use the usual settings"); }
    catch (err) { toast(err.message); }
  });
  $("profTable").addEventListener("click", async (e) => {
    const b = e.target, load = b.dataset.load, del = b.dataset.del;
    if (!load && !del) return;
    if (!b.dataset.sure) {   // click twice to confirm
      const was = b.textContent; b.dataset.sure = "1";
      b.textContent = load ? (window.__lastState?.mode === "real" ? "Click again: changes REAL-MONEY bots" : "Click again to load") : "Click again to delete";
      setTimeout(() => { delete b.dataset.sure; b.textContent = was; }, 4000);
      return;
    }
    try {
      if (load) { const r = await api("/api/profiles/apply", { name: load }); toast(`"${load}" loaded on ${r.applied.length} bots. Used from each bot's next trade.`); }
      else { data = await api("/api/profiles/delete", { name: del }); draw(); toast(`Deleted "${del}"`); }
    } catch (err) { toast(err.message); }
  });
  refresh();
})();
