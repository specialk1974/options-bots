// Bot City: each bot is a tower in a night skyline.
//  height        = all-time P&L (taller = more money made)
//  window color  = today's P&L (green up, red down, warm yellow flat)
//  lit windows   = market open / bot busy
//  rooftop light = status (blue blink scanning, green in a trade, amber paused/stopped, red error)
//  spotlights    = a trade is open right now
//  shape         = strategy (Momentum: needle spire, 0DTE Scalp: glass tower with antenna, Credit Spreads: wide stepped block)
(function () {
  const W = 1400, H = 470, GROUND = 380;
  const NS = "http://www.w3.org/2000/svg";
  let svg, towersG, built = false, sigs = {};
  const rnd = (seed) => { let s = 0; for (const c of seed) s = (s * 31 + c.charCodeAt(0)) >>> 0; return () => ((s = (s * 1103515245 + 12345) >>> 0) / 4294967296); };
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const money = (n) => (n < 0 ? "-" : n > 0 ? "+" : "") + "$" + Math.abs(n).toLocaleString(undefined, { maximumFractionDigits: 0 });

  function buildScene(root) {
    const r = rnd("skyline");
    let stars = "", back = "", cars = "";
    for (let i = 0; i < 90; i++) stars += `<circle cx="${(r() * W).toFixed(0)}" cy="${(r() * 220).toFixed(0)}" r="${(r() * 1.3 + 0.3).toFixed(1)}" class="star" style="animation-delay:${(r() * 4).toFixed(1)}s"/>`;
    for (let x = -20; x < W; ) {
      const w = 40 + r() * 70, h = 60 + r() * 150;
      back += `<rect x="${x.toFixed(0)}" y="${GROUND - h}" width="${w.toFixed(0)}" height="${h}" fill="#121826"/>`;
      for (let wy = GROUND - h + 10; wy < GROUND - 10; wy += 16)
        for (let wx = x + 6; wx < x + w - 8; wx += 12) if (r() < 0.12) back += `<rect x="${wx.toFixed(0)}" y="${wy.toFixed(0)}" width="5" height="7" fill="#3a3524"/>`;
      x += w + 4 + r() * 10;
    }
    for (let i = 0; i < 6; i++) cars += `<g class="car" style="animation-duration:${(9 + r() * 10).toFixed(1)}s;animation-delay:-${(r() * 15).toFixed(1)}s">
        <rect x="0" y="${GROUND + 56 + (i % 2) * 8}" width="18" height="5" rx="2" fill="${i % 2 ? "#ef4444" : "#fde68a"}" opacity=".85"/></g>`;
    root.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMax slice" role="img" aria-label="Bot City: one tower per bot">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#05070d"/><stop offset=".7" stop-color="#101a33"/><stop offset="1" stop-color="#1d2a4d"/></linearGradient>
        <linearGradient id="beam" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#9ec5ff" stop-opacity=".35"/><stop offset="1" stop-color="#9ec5ff" stop-opacity="0"/></linearGradient>
        <linearGradient id="glass" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1b2740"/><stop offset=".5" stop-color="#25365a"/><stop offset="1" stop-color="#162034"/></linearGradient>
        <linearGradient id="stone" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1e2433"/><stop offset="1" stop-color="#171c28"/></linearGradient>
        <filter id="glow"><feGaussianBlur stdDeviation="3"/></filter>
      </defs>
      <rect width="${W}" height="${H}" fill="url(#sky)" class="skyrect"/>
      <g class="stars">${stars}</g>
      <circle cx="${W - 90}" cy="80" r="22" fill="#f4f1e6" opacity=".9"/><circle cx="${W - 80}" cy="73" r="20" fill="#0a0f1c" opacity=".9"/>
      <g>${back}</g>
      <rect x="0" y="${GROUND}" width="${W}" height="${H - GROUND}" fill="#0a0d14"/>
      <rect x="0" y="${GROUND + 52}" width="${W}" height="2" fill="#2a3142"/>
      <g id="towers"></g>
      <g>${cars}</g>
    </svg>`;
    svg = root.querySelector("svg");
    towersG = svg.querySelector("#towers");
    built = true;
  }

  function towerSVG(b, i, n, marketOpen) {
    const slot = W / (n + 1), cx = slot * (i + 1);
    const shape = b.strategy; // momentum | scalp_0dte | credit_spread
    const w = shape === "credit_spread" ? 170 : shape === "scalp_0dte" ? 115 : 105;
    const h = Math.round(Math.max(100, Math.min(250, 170 + (b.total_pnl / 2000) * 90)));
    const x = cx - w / 2, top = GROUND - h;
    const r = rnd(b.id);
    const winColor = b.day_pnl > 0 ? "#86efac" : b.day_pnl < 0 ? "#fca5a5" : "#fde68a";
    const busy = !!b.position || b.status === "Scanning";
    const litP = !marketOpen ? 0.12 : b.paused ? 0.25 : busy ? 0.75 : 0.45;
    const status = b.position ? "trade" : b.status === "Scanning" ? "scan" : b.status === "Error" ? "err" : /Paused|cap|Kill|Done/.test(b.status) ? "stop" : "idle";
    const beacon = { trade: "#22c55e", scan: "#5b8cff", stop: "#f59e0b", err: "#ef4444", idle: "#64748b" }[status];
    let body = "", wins = "";
    const fill = shape === "scalp_0dte" ? "url(#glass)" : "url(#stone)";
    let roofY = top;
    if (shape === "credit_spread") {
      // stepped setbacks
      body += `<rect x="${x}" y="${top + 50}" width="${w}" height="${h - 50}" fill="${fill}" stroke="#2c3548"/>`;
      body += `<rect x="${x + 22}" y="${top + 20}" width="${w - 44}" height="32" fill="${fill}" stroke="#2c3548"/>`;
      body += `<rect x="${x + 48}" y="${top}" width="${w - 96}" height="22" fill="${fill}" stroke="#2c3548"/>`;
    } else if (shape === "scalp_0dte") {
      body += `<rect x="${x}" y="${top}" width="${w}" height="${h}" fill="${fill}" stroke="#34507f"/>`;
      body += `<line x1="${cx}" y1="${top}" x2="${cx}" y2="${top - 46}" stroke="#7b8aa5" stroke-width="2"/>`;
      body += `<line x1="${cx - 10}" y1="${top - 20}" x2="${cx + 10}" y2="${top - 20}" stroke="#7b8aa5" stroke-width="1.5"/>`;
      roofY = top - 46;
    } else {
      body += `<polygon points="${x},${GROUND} ${x},${top + 30} ${cx},${top} ${x + w},${top + 30} ${x + w},${GROUND}" fill="${fill}" stroke="#2c3548"/>`;
      body += `<line x1="${cx}" y1="${top}" x2="${cx}" y2="${top - 60}" stroke="#a3b1c7" stroke-width="3"/>`;
      roofY = top - 60;
    }
    const wy0 = shape === "credit_spread" ? top + 62 : top + (shape === "momentum" ? 42 : 14);
    const cols = Math.floor((w - 16) / 14);
    const ox = cx - (cols * 14 - 6) / 2;
    for (let wy = wy0; wy < GROUND - 14; wy += 16)
      for (let c = 0; c < cols; c++) {
        const lit = r() < litP;
        wins += `<rect x="${(ox + c * 14).toFixed(1)}" y="${wy}" width="8" height="9" rx="1" fill="${lit ? winColor : "#0d121c"}" opacity="${lit ? (0.65 + r() * 0.35).toFixed(2) : 1}"/>`;
      }
    const beams = b.position
      ? `<polygon class="beam" points="${cx - 8},${roofY} ${cx - 120},0 ${cx - 60},0" fill="url(#beam)"/><polygon class="beam b2" points="${cx + 8},${roofY} ${cx + 60},0 ${cx + 120},0" fill="url(#beam)"/>`
      : "";
    const blink = status === "scan" || status === "err" ? "blink" : "";
    const signY = GROUND + 6;
    const dayCls = b.day_pnl > 0 ? "up" : b.day_pnl < 0 ? "down" : "";
    return `<g class="tower" data-bot="${esc(b.id)}" tabindex="0">
      <title>${esc(b.name)}: ${esc(b.strategy_label)} on ${esc(b.symbol)}. ${esc(b.status)}. Today ${money(b.day_pnl)}, all-time ${money(b.total_pnl)}, win rate ${b.win_rate ?? "–"}%</title>
      ${beams}
      ${body}${wins}
      <circle cx="${cx}" cy="${roofY - 4}" r="9" fill="${beacon}" opacity=".5" filter="url(#glow)" class="${blink}"/>
      <circle cx="${cx}" cy="${roofY - 4}" r="4" fill="${beacon}" class="${blink}"/>
      <g class="label" transform="translate(${cx},${roofY - 24})">
        <text class="tname" text-anchor="middle" y="-18">${esc(b.name)}</text>
        <text class="tsub" text-anchor="middle" y="-3">${esc(b.strategy_label)} · ${esc(b.symbol)}</text>
      </g>
      <g transform="translate(${cx},${signY})">
        <rect x="-70" y="0" width="140" height="44" rx="6" fill="#0f1522" stroke="#2a3346"/>
        <text class="tpnl ${dayCls}" text-anchor="middle" y="19">${money(b.day_pnl)} today</text>
        <text class="tsub" text-anchor="middle" y="35">win ${b.win_rate ?? "–"}% · ${b.trades} trades</text>
      </g>
    </g>`;
  }

  window.renderCity = function (state) {
    if (document.getElementById("city").classList.contains("three")) return;
    const root = document.getElementById("city");
    if (!root || !state) return;
    if (!built) buildScene(root);
    root.classList.toggle("closed", !state.market_open);
    const n = state.bots.length;
    const want = state.bots.map((b) => b.id).join(",");
    if (towersG.dataset.ids !== want) { towersG.innerHTML = state.bots.map((b) => `<g id="t-${b.id}"></g>`).join(""); towersG.dataset.ids = want; sigs = {}; }
    state.bots.forEach((b, i) => {
      const sig = [b.strategy, b.status, b.paused, !!b.position, Math.round(b.total_pnl / 50), Math.round(b.day_pnl), b.win_rate, b.trades, state.market_open].join("|");
      if (sigs[b.id] === sig) return;
      sigs[b.id] = sig;
      towersG.querySelector(`#t-${CSS.escape(b.id)}`).innerHTML = towerSVG(b, i, n, state.market_open);
    });
  };

  document.addEventListener("click", (e) => {
    const t = e.target.closest && e.target.closest(".tower");
    if (!t) return;
    const card = document.getElementById("bot-" + t.dataset.bot);
    if (card) { card.scrollIntoView({ behavior: "smooth", block: "center" }); card.classList.add("flash"); setTimeout(() => card.classList.remove("flash"), 1200); }
  });
})();
