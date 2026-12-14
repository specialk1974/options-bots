// Backtest Lab tab: pick a bot, two setups, run on past prices, compare, apply.
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const money = (n, sign = false) => n === null || n === undefined ? "–" :
    (n < 0 ? "-" : sign && n > 0 ? "+" : "") + Math.abs(n).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  async function api(path, body) {
    const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail; } catch {} throw new Error(m); }
    return r.json();
  }
  const toast = (m) => { const t = $("toast"); t.textContent = m; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => (t.hidden = true), 3500); };

  // ---- tabs
  function show(tab) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
    document.querySelectorAll(".dashview").forEach((el) => (el.hidden = tab !== "dash"));
    $("labview").hidden = tab !== "lab";
    if (tab === "lab") init();
    localStorage.setItem("tab", tab);
  }
  $("tabs").addEventListener("click", (e) => { if (e.target.dataset.tab) show(e.target.dataset.tab); });

  // ---- setup forms. pct = shown as % in the form, stored as a fraction
  const F = [
    ["take_profit_pct", "Profit target %", "pct", 1], ["stop_loss_pct", "Stop loss %", "pct", 1],
    ["max_hold_minutes", "Time limit (minutes, 0 = none)", "int", 5], ["max_trades_per_day", "Max trades a day", "int", 1],
    ["cooldown_minutes", "Wait after a trade (minutes)", "int", 1], ["max_losses_per_day", "Stop after this many losses a day (0 = never)", "int", 1],
    ["min_volume_surge", "Breakout volume (x average)", "num", 0.05],
  ];
  // on/off entry filters; only shown for strategies that have them
  const B = [["skip_lunch", "Sit out lunch (11:30 AM - 1 PM New York)"], ["need_trend", "Only trade with the bigger trend"]];
  let info = null, strategies = [], ready = false;
  const S = { A: null, B: null, C: null };   // {strategy, settings}

  async function init() {
    if (ready) return;
    const st = window.__lastState || await api("/api/state");
    strategies = st.strategies;
    const keep = $("labBot").value;
    $("labBot").innerHTML = st.bots.map((b) => `<option value="${b.id}">${esc(b.name)} (${esc(b.symbol)})</option>`).join("");
    if (keep) $("labBot").value = keep;
    ready = true;
    await loadBot();
    poll();
  }

  async function loadBot() {
    info = await api(`/api/lab/setup/${$("labBot").value}`);
    S.A = { strategy: info.strategy, settings: { ...info.settings[info.strategy] } };
    // B starts as the same setup with the two new features turned on, ready to compare
    S.B = { strategy: info.strategy, settings: { ...info.settings[info.strategy], trail_after_pct: 0.15, trail_giveback_pct: 0.08, sizing: "risk" } };
    // C starts with only the trailing stop on, so A / B / C show each feature's effect
    S.C = { strategy: info.strategy, settings: { ...info.settings[info.strategy], trail_after_pct: 0.15, trail_giveback_pct: 0.08 } };
    drawAll();
  }

  function val(k, v, kind) { return kind === "pct" ? +(v * 100).toFixed(2) : v; }
  function draw(L) {
    const s = S[L], st = s.settings, el = $("setup" + L);
    const off = !on(L);
    el.classList.toggle("off", off);
    el.hidden = L === "C" && off;
    const applied = info.applied && info.applied[s.strategy];
    el.innerHTML = `<h3><span class="lg${L}">Setup ${L}</span>${L === "A" ? `<span class="muted">starts as the bot's current settings</span>` : `<span style="display:flex;gap:6px">${presetButtons(L, s.strategy)}<button class="btn small" data-copy="${L}" style="flex:0">Copy A here</button></span>`}</h3>
      <div class="grid">
        <label style="grid-column:1/-1">Strategy <select data-k="strategy">${strategies.map((x) => `<option value="${x.name}" ${x.name === s.strategy ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</select></label>
        ${applied ? `<div class="applied" style="grid-column:1/-1">This bot already uses Lab settings for ${esc(label(s.strategy))}.</div>` : ""}
        ${F.filter(([k]) => st[k] !== null && st[k] !== undefined).map(([k, lbl, kind, step]) => `<label>${lbl}<input type="number" data-k="${k}" data-kind="${kind}" step="${step}" min="0" value="${val(k, st[k], kind)}"></label>`).join("")}
        ${B.filter(([k]) => st[k] !== null && st[k] !== undefined).map(([k, lbl]) => `<div class="grp"><label class="sw" style="flex-direction:row"><input type="checkbox" data-k="${k}" data-kind="bool" ${st[k] ? "checked" : ""}><span></span></label> ${lbl}</div>`).join("")}
        <div class="grp"><label class="sw" style="flex-direction:row"><input type="checkbox" data-k="trail_on" ${st.trail_after_pct > 0 ? "checked" : ""}><span></span></label> Trailing stop</div>
        <div class="hint">Once the trade is up the first amount, close it if it gives back the second amount from its best point. Replaces the fixed profit target so winners can run.</div>
        <label>Start trailing at +%<input type="number" data-k="trail_after_pct" data-kind="pct" step="1" min="1" value="${val(0, st.trail_after_pct || 0.15, "pct")}" ${st.trail_after_pct > 0 ? "" : "disabled"}></label>
        <label>Give back %<input type="number" data-k="trail_giveback_pct" data-kind="pct" step="1" min="1" value="${val(0, st.trail_giveback_pct, "pct")}" ${st.trail_after_pct > 0 ? "" : "disabled"}></label>
        <div class="grp">Trade size <select data-k="sizing" style="width:auto"><option value="fixed" ${st.sizing !== "risk" ? "selected" : ""}>Fixed (the strategy's usual size)</option><option value="risk" ${st.sizing === "risk" ? "selected" : ""}>By risk</option></select></div>
        <div class="hint">By risk: each trade is sized so hitting the stop loss costs about this % of the bot's money, and trades get smaller after a losing run.</div>
        <label>Risk per trade %<input type="number" data-k="risk_per_trade_pct" data-kind="pct" step="0.5" min="0.1" value="${val(0, st.risk_per_trade_pct, "pct")}" ${st.sizing === "risk" ? "" : "disabled"}></label>
        <label>Smaller after this many losses in a row<input type="number" data-k="shrink_after_losses" data-kind="int" step="1" min="0" value="${st.shrink_after_losses}" ${st.sizing === "risk" ? "" : "disabled"}></label>
        <label>…down to % of normal size<input type="number" data-k="shrink_factor" data-kind="pct" step="10" min="10" max="100" value="${val(0, st.shrink_factor, "pct")}" ${st.sizing === "risk" ? "" : "disabled"}></label>
      </div>`;
  }
  // ready-made setups (e.g. "More trades") that fill this form; nothing changes on the bot until Apply
  function presetButtons(L, strategy) {
    return Object.entries((info && info.presets) || {}).filter(([, p]) => p.settings[strategy])
      .map(([id, p]) => `<button class="btn small" data-preset="${id}" data-into="${L}" title="${esc(p.about)}" style="flex:0">Load “${esc(p.label)}”</button>`).join("");
  }
  const on = (L) => L === "A" || (L === "B" ? $("labCompare").checked : $("labCompareC").checked);
  function drawAll() {
    ["A", "B", "C"].forEach(draw);
    $("setups").classList.toggle("three", on("C"));
  }
  const label = (n) => (strategies.find((x) => x.name === n) || {}).label || n;

  function onEdit(e) {
    const el = e.target.closest(".setup"); if (!el) return;
    const L = el.id.slice(-1), s = S[L], k = e.target.dataset.k; if (!k) return;
    if (k === "strategy") { s.strategy = e.target.value; s.settings = { ...info.settings[s.strategy], ...(L !== "A" ? { trail_after_pct: s.settings.trail_after_pct, trail_giveback_pct: s.settings.trail_giveback_pct, sizing: s.settings.sizing } : {}) }; return draw(L); }
    if (k === "trail_on") { s.settings.trail_after_pct = e.target.checked ? (s.settings._trail || 0.15) : 0; return draw(L); }
    if (k === "sizing") { s.settings.sizing = e.target.value; return draw(L); }
    if (e.target.dataset.kind === "bool") { s.settings[k] = e.target.checked; return; }
    let v = parseFloat(e.target.value); if (isNaN(v)) return;
    if (e.target.dataset.kind === "pct") v = v / 100;
    if (k === "trail_after_pct") s.settings._trail = v;
    s.settings[k] = v;
  }
  document.querySelector(".setups").addEventListener("change", onEdit);
  document.querySelector(".setups").addEventListener("click", (e) => {
    const L = e.target.dataset.copy;
    if (L) { S[L] = JSON.parse(JSON.stringify(S.A)); draw(L); }
    const P = e.target.dataset.preset;
    if (P) {
      const into = e.target.dataset.into, pre = info.presets[P];
      S[into] = { strategy: S[into].strategy, settings: { ...info.settings[S[into].strategy], ...pre.settings[S[into].strategy] } };
      draw(into);
      toast(`“${pre.label}” loaded into setup ${into}. Run the backtest, then Apply it if you like the result.`);
    }
  });
  $("labBot").addEventListener("change", loadBot);
  $("labCompare").addEventListener("change", drawAll);
  $("labCompareC").addEventListener("change", drawAll);

  const payload = (L) => { const st = { ...S[L].settings }; delete st._trail; return { label: L, strategy: S[L].strategy, settings: st }; };

  // ---- run / poll
  $("labRun").addEventListener("click", async () => {
    const setups = ["A", "B", "C"].filter(on).map(payload);
    try { await api("/api/lab/run", { bot_id: $("labBot").value, days: +$("labDays").value, setups, real_options: $("labRealOpt").checked }); poll(); }
    catch (err) { toast(err.message); }
  });
  $("labStop").addEventListener("click", () => api("/api/lab/cancel", {}).catch(() => {}));

  let timer = null, lastShown = "";
  async function poll() {
    clearTimeout(timer);
    let j; try { j = await api("/api/lab/status"); } catch { return; }
    const running = j.state === "running";
    $("labRun").disabled = running; $("labStop").hidden = !running;
    $("labProg").hidden = j.state === "idle";
    $("labBar").style.width = (j.progress || 0) + "%";
    $("labMsg").textContent = j.state === "error" ? "⚠ " + j.message : running ? j.message : j.state === "done" ? `Finished ${j.finished || ""}` : j.message || "";
    if (j.results && j.results.length) {
      const key = JSON.stringify([j.started, j.results.length, j.state]);
      if (key !== lastShown) { lastShown = key; results(j); }
    }
    if (running) timer = setTimeout(poll, 700);
  }

  function results(j) {
    const R = j.results;
    $("labResults").hidden = false;
    $("labSource").textContent = `${j.bot} · ${j.trading_days} trading days, ${j.first_day} to ${j.last_day} · ${j.source === "real" ? "real stock prices" : "SIMULATED prices (add Alpaca keys for real ones)"} · ${j.option_source === "real" ? `REAL option prices (${R.map((r) => r.real_option_share + "%").join(" / ")} of option prices were real trades)` : "modelled option prices"}`;
    const rows = [
      ["Score (out of 100)", (r) => r.score, (x) => Math.round(x), 1],
      ["Profit / loss", (r) => r.pnl, (x) => money(x, true), 1],
      ["Return on the bot's money", (r) => r.return_pct, (x) => (x > 0 ? "+" : "") + x + "%", 1],
      ["Win rate", (r) => r.win_rate, (x) => (x === null ? "–" : x + "%"), 1],
      ["Profit factor", (r) => (r.profit_factor === null ? 99 : r.profit_factor), (x) => (x === 99 ? "no losses" : x), 1],
      ["Average win", (r) => r.avg_win, (x) => money(x), 1],
      ["Average loss", (r) => r.avg_loss, (x) => money(x), 1],
      ["Biggest drop (drawdown)", (r) => r.max_drawdown, (x) => money(x), -1],
      ["Profit per trading day", (r) => (r.days ? r.pnl / r.days : 0), (x) => money(x, true), 1],
      ["Trades", (r) => r.trades, (x) => x, 0],
      ["Trades per day", (r) => (r.days ? r.trades / r.days : 0), (x) => x.toFixed(1), 0],
      ["Contracts per trade (avg)", (r) => r.avg_contracts, (x) => x, 0],
      ["Green days / red days", (r) => r.green_days - r.red_days, (x, r) => `${r.green_days} / ${r.red_days}`, 1],
      ["Best day / worst day", (r) => r.worst_day, (x, r) => `${money(r.best_day, true)} / ${money(r.worst_day, true)}`, 1],
    ];
    const head = `<thead><tr><th></th>${R.map((r) => `<th class="lg${r.label}">Setup ${r.label} · ${esc(r.strategy_label)}</th>`).join("")}</tr></thead>`;
    const body = rows.map(([name, get, fmt, better]) => {
      const vals = R.map(get);
      const best = R.length > 1 && better && new Set(vals).size > 1 ? (better > 0 ? Math.max(...vals) : Math.min(...vals)) : null;
      return `<tr><td>${name}</td>${R.map((r, i) => `<td class="${best !== null && vals[i] === best ? "win" : ""}">${fmt(vals[i], r)}</td>`).join("")}</tr>`;
    }).join("") + `<tr><td>How trades closed</td>${R.map((r) => `<td class="muted">${r.exit_reasons.map(([k, n]) => `${esc(k)} ${n}`).join(" · ")}</td>`).join("")}</tr>`;
    $("labTable").innerHTML = head + `<tbody>${body}</tbody>`;
    chart(R);
    const bot = $("labBot").selectedOptions[0]?.textContent || j.bot;
    $("labApply").innerHTML = j.state !== "done" ? "" : R.map((r) => `<button class="btn ${R.length > 1 && r.score === Math.max(...R.map((x) => x.score)) ? "go" : ""}" data-apply="${r.label}">Apply setup ${r.label} to ${esc(j.bot)}</button>`).join("")
      + `<button class="btn" data-clear="1">Put ${esc(j.bot)} back on its usual settings</button>`;
    $("labApply").dataset.bot = j.bot_id;
    $("labApply")._results = R;
    const t = R[R.length - 1];
    $("labTrades").innerHTML = `<thead><tr><th>Setup</th><th>Closed (NY)</th><th>Trade</th><th>Qty</th><th>In</th><th>Out</th><th>P&amp;L</th><th>Why it closed</th></tr></thead><tbody>`
      + R.flatMap((r) => r.recent_trades.slice(0, 60).map((x) => `<tr><td class="lg${r.label}">${r.label}</td><td>${new Date(x.closed_at).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "America/New_York" })}</td><td>${esc(x.description)}</td><td>${x.qty}</td><td>$${x.entry_price.toFixed(2)}</td><td>$${x.exit_price.toFixed(2)}</td><td class="${x.pnl >= 0 ? "pos" : "neg"}">${money(x.pnl, true)}</td><td class="muted">${esc(x.exit_reason)}</td></tr>`)).join("") + "</tbody>";
  }

  function chart(R) {
    const W = 600, H = 220, P = 6;
    const all = R.flatMap((r) => [r.start, ...r.daily.map((d) => d.equity)]);
    const lo = Math.min(...all), hi = Math.max(...all), span = hi - lo || 1;
    const n = Math.max(...R.map((r) => r.daily.length));
    const x = (i) => P + (i / Math.max(1, n)) * (W - 2 * P), y = (v) => H - P - ((v - lo) / span) * (H - 2 * P);
    const colors = { A: "#5b8cff", B: "#f59e0b", C: "#2dd4bf" };
    const lines = R.map((r) => `<polyline fill="none" stroke="${colors[r.label]}" stroke-width="2" points="${[r.start, ...r.daily.map((d) => d.equity)].map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ")}"/>`).join("");
    const base = `<line x1="${P}" x2="${W - P}" y1="${y(R[0].start)}" y2="${y(R[0].start)}" stroke="#334155" stroke-dasharray="4 4"/>`;
    $("labChart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${base}${lines}</svg>`
      + `<div class="muted">${R.map((r) => `<span class="lg${r.label}">━ Setup ${r.label}: ${money(r.start)} → ${money(r.daily.length ? r.daily[r.daily.length - 1].equity : r.start)}</span>`).join(" &nbsp; ")}</div>`;
  }

  $("labApply").addEventListener("click", async (e) => {
    const box = $("labApply"), bot = box.dataset.bot;
    try {
      if (e.target.dataset.apply) {
        const r = box._results.find((x) => x.label === e.target.dataset.apply);
        const s = { ...r.settings };
        if (!e.target.dataset.sure) {   // click twice to confirm
          e.target.dataset.sure = "1"; const was = e.target.textContent;
          e.target.textContent = `Click again to use setup ${r.label} (${r.strategy_label}) from the next trade`;
          setTimeout(() => { delete e.target.dataset.sure; e.target.textContent = was; }, 4000);
          return;
        }
        await api("/api/lab/apply", { bot_id: bot, strategy: r.strategy, settings: s });
        toast(`Setup ${r.label} applied. It's used from the bot's next trade.`);
      } else if (e.target.dataset.clear) {
        await api("/api/lab/apply", { bot_id: bot, strategy: info.strategy, settings: {} });
        toast("Back on its usual settings");
      } else return;
      ready = false; await init();
    } catch (err) { toast(err.message); }
  });

  if (localStorage.getItem("tab") === "lab") show("lab");
})();
