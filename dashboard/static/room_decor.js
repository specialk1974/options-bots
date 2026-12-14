// Decorations for the trading rooms (room3d.js): everything that isn't the desk, the screens or the robot.
// Most of it reacts to the bot:
//   trophy shelf      = one gold cup per winning trade (up to 10), gold bars = all-time profit ($100 a bar)
//   LED ticker        = every bot's P&L scrolling above the window
//   market wall TV    = a mini chart for every ticker, on the right wall
//   server rack       = blinks faster while the bot is working
//   hologram          = the bot's ticker spinning above the desk, arrow up/down with its open trade
//   neon art, poster, rug and lights take the bot's own colour; the poster shows its strategy's motto
import * as THREE from "three";

const FONT = "Inter, Segoe UI, Arial, sans-serif";
const MONO = "Consolas, 'Cascadia Mono', Menlo, monospace";
const money = (n) => (n < 0 ? "-" : n > 0 ? "+" : "") + "$" + Math.abs(n || 0).toLocaleString(undefined, { maximumFractionDigits: 0 });
function rng(seed) { let s = 7; for (const c of String(seed)) s = (s * 31 + c.charCodeAt(0)) >>> 0; return () => ((s = (s * 1103515245 + 12345) >>> 0) / 4294967296); }
function canvasTex(w, h) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return { c, g: c.getContext("2d"), t };
}
const MOTTO = {
  momentum: ["RIDE THE", "TREND"],
  scalp_0dte: ["IN FAST", "OUT FASTER"],
  credit_spread: ["SELL THE", "PREMIUM"],
  credit_spread_0dte: ["SELL TODAY'S", "PREMIUM"],
};

export function decorate(scene, { glow, legMat }) {
  const accentMats = [];                       // materials that take the bot's colour
  const acc = (k = 1.6) => { const m = glow("#7ad7ff", k); m.userData.k = k; accentMats.push(m); return m; };
  const add = (geo, mat, x, y, z, rx = 0, ry = 0, rz = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); scene.add(m); return m; };
  const std = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.5, metalness: 0.3, ...o });

  // ---------- ceiling with light panels and a pendant lamp over the desk ----------
  add(new THREE.PlaneGeometry(9, 7), std("#14105a", { roughness: 0.9 }), 0.3, 3.9, 1.2, Math.PI / 2);
  for (const [x, z] of [[-1.6, -0.6], [0.3, -0.6], [2.2, -0.6], [-1.6, 1.6], [0.3, 1.6], [2.2, 1.6]]) add(new THREE.PlaneGeometry(1.2, 0.25), glow("#cfd8ff", 1.2), x, 3.89, z, Math.PI / 2);
  add(new THREE.CylinderGeometry(0.006, 0.006, 0.85, 4), legMat, 0.2, 3.47, 0.05);
  const shade = add(new THREE.ConeGeometry(0.2, 0.16, 24, 1, true), std("#20206a", { side: THREE.DoubleSide, metalness: 0.7 }), 0.2, 3.0, 0.05);
  add(new THREE.SphereGeometry(0.06, 12, 8), glow("#ffe9b8", 2.2), 0.2, 2.94, 0.05);
  const pend = new THREE.PointLight("#ffd9a0", 2.5, 3.5, 1.8); pend.position.set(0.2, 2.85, 0.05); scene.add(pend);
  shade.rotation.x = Math.PI;

  // ---------- right wall with the market-wall TV ----------
  add(new THREE.BoxGeometry(0.12, 3.9, 7), std("#2a2196", { roughness: 0.85 }), 3.75, 1.95, 1.2);
  const tv = canvasTex(1024, 576);
  add(new THREE.BoxGeometry(0.05, 1.06, 1.84), std("#08071c", { metalness: 0.7 }), 3.67, 1.95, 0.6);
  const tvMesh = add(new THREE.PlaneGeometry(1.76, 0.99), new THREE.MeshBasicMaterial({ map: tv.t, color: new THREE.Color(0.86, 0.86, 0.86), toneMapped: false }), 3.64, 1.95, 0.6, 0, -Math.PI / 2);
  tvMesh.userData.screen = "wall";
  add(new THREE.BoxGeometry(0.02, 0.02, 1.9), acc(1.8), 3.66, 1.42, 0.6);
  function drawTV(state) {
    const { g, c, t } = tv, W = c.width, H = c.height;
    g.fillStyle = "#060515"; g.fillRect(0, 0, W, H);
    g.font = `800 34px ${FONT}`; g.fillStyle = "#ffffff"; g.textAlign = "left"; g.textBaseline = "middle"; g.fillText("MARKET WALL", 28, 36);
    g.textAlign = "right"; g.font = `700 26px ${FONT}`; g.fillStyle = state.market_open ? "#39ff88" : "#ffb347";
    g.fillText(state.market_open ? "● MARKET OPEN" : "● MARKET CLOSED", W - 28, 36);
    const syms = Object.keys(state.prices || {}), n = Math.max(1, syms.length), rowH = (H - 80) / n;
    syms.forEach((s, i) => {
      const pts = state.prices[s] || [], y0 = 76 + i * rowH;
      g.fillStyle = "rgba(255,255,255,0.04)"; g.fillRect(16, y0 + 4, W - 32, rowH - 8);
      g.textAlign = "left"; g.font = `900 40px ${FONT}`; g.fillStyle = "#ffffff"; g.fillText(s, 34, y0 + rowH / 2);
      if (pts.length < 2) return;
      const up = pts[pts.length - 1] >= pts[0], col = up ? "#39ff88" : "#ff3d7f";
      const pct = ((pts[pts.length - 1] - pts[0]) / pts[0]) * 100;
      g.textAlign = "right"; g.font = `800 34px ${MONO}`; g.fillStyle = col; g.fillText(`${pts[pts.length - 1].toFixed(2)}  ${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`, W - 34, y0 + rowH / 2);
      const lo = Math.min(...pts), hi = Math.max(...pts), x0 = 190, x1 = W - 400, py = (v) => y0 + rowH - 18 - ((v - lo) / (hi - lo || 1)) * (rowH - 36);
      g.strokeStyle = col; g.lineWidth = 4; g.shadowColor = col; g.shadowBlur = 10; g.beginPath();
      pts.forEach((v, k) => { const x = x0 + (k / (pts.length - 1)) * (x1 - x0); k ? g.lineTo(x, py(v)) : g.moveTo(x, py(v)); }); g.stroke(); g.shadowBlur = 0;
    });
    t.needsUpdate = true;
  }

  // neon trim on the right wall
  add(new THREE.BoxGeometry(0.03, 0.03, 6.8), acc(1.8), 3.68, 0.03, 1.2);
  add(new THREE.BoxGeometry(0.03, 0.03, 6.8), acc(1.8), 3.68, 3.85, 1.2);
  for (const z of [-1.2, 2.4]) add(new THREE.BoxGeometry(0.02, 2.6, 0.02), glow("#6e5cff", 1.4), 3.68, 1.95, z);

  // ---------- front wall (behind you) with a glowing door ----------
  add(new THREE.BoxGeometry(7.2, 3.9, 0.12), std("#1d1672", { roughness: 0.9 }), 0.3, 1.95, 4.4);
  add(new THREE.BoxGeometry(1.1, 2.2, 0.04), std("#0d0b30", { metalness: 0.5 }), 1.6, 1.1, 4.32);
  for (const [w, h, x, y] of [[1.2, 0.04, 1.6, 2.22], [0.04, 2.22, 1.02, 1.11], [0.04, 2.22, 2.18, 1.11]]) add(new THREE.BoxGeometry(w, h, 0.04), acc(1.8), x, y, 4.3);
  add(new THREE.SphereGeometry(0.035, 10, 8), glow("#ffe066", 2), 1.25, 1.05, 4.28);
  { const exitT = canvasTex(256, 96); const g = exitT.g; g.fillStyle = "#06200f"; g.fillRect(0, 0, 256, 96); g.font = `900 60px ${FONT}`; g.textAlign = "center"; g.textBaseline = "middle";
    g.fillStyle = "#39ff88"; g.shadowColor = "#39ff88"; g.shadowBlur = 14; g.fillText("EXIT", 128, 50); exitT.t.needsUpdate = true;
    add(new THREE.PlaneGeometry(0.42, 0.16), new THREE.MeshBasicMaterial({ map: exitT.t, toneMapped: false }), 1.6, 2.45, 4.33, 0, Math.PI); }

  // ---------- LED ticker above the window (every bot's P&L, scrolling) ----------
  const tk = canvasTex(2048, 64); tk.t.wrapS = THREE.RepeatWrapping; tk.t.repeat.set(1.4, 1);
  add(new THREE.BoxGeometry(5.6, 0.26, 0.05), std("#07061a"), 0.15, 3.6, -2.12);
  add(new THREE.PlaneGeometry(5.5, 0.2), new THREE.MeshBasicMaterial({ map: tk.t, toneMapped: false }), 0.15, 3.6, -2.09);
  let tkKey = "";
  function drawTicker(state) {
    const parts = (state.bots || []).map((b) => [`${b.name.toUpperCase()} ${b.position ? (b.position.direction === "bull" ? "▲" : "▼") : "•"} ${money(b.day_pnl)}`, b.day_pnl > 0 ? "#39ff88" : b.day_pnl < 0 ? "#ff3d7f" : "#ffd98a"]);
    parts.push([`ACCOUNT $${Math.round(state.equity || 0).toLocaleString()}`, "#ffe066"]);
    const key = parts.map((p) => p[0]).join("|"); if (key === tkKey) return; tkKey = key;
    const { g, c, t } = tk; g.fillStyle = "#050414"; g.fillRect(0, 0, c.width, c.height);
    g.font = `800 40px ${MONO}`; g.textBaseline = "middle"; let x = 20;
    for (let rep = 0; rep < 3 && x < c.width; rep++) for (const [txt, col] of parts) { g.fillStyle = col; g.fillText(txt, x, 34); x += g.measureText(txt).width + 70; }
    t.needsUpdate = true;
  }

  // ---------- server rack in the back-right corner ----------
  const rack = new THREE.Group(); rack.position.set(3.25, 0, -1.75); rack.rotation.y = -0.5; scene.add(rack);
  const rackBox = new THREE.Mesh(new THREE.BoxGeometry(0.7, 2.1, 0.6), std("#0c0b26", { metalness: 0.7, roughness: 0.35 })); rackBox.position.y = 1.05; rack.add(rackBox);
  const leds = [];
  for (let u = 0; u < 9; u++) {
    const unit = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.16, 0.02), std("#1a1846", { metalness: 0.6 })); unit.position.set(0, 0.25 + u * 0.2, 0.305); rack.add(unit);
    for (let k = 0; k < 6; k++) { const m = new THREE.MeshBasicMaterial({ color: "#39ff88", toneMapped: false }); const l = new THREE.Mesh(new THREE.BoxGeometry(0.025, 0.025, 0.01), m);
      l.position.set(-0.22 + k * 0.045, 0.25 + u * 0.2, 0.318); rack.add(l); leds.push(m); }
    const bar = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.012, 0.01), acc(1.4)); bar.position.set(0.15, 0.25 + u * 0.2, 0.318); rack.add(bar);
  }
  const rackTop = new THREE.Mesh(new THREE.BoxGeometry(0.72, 0.02, 0.62), acc(1.8)); rackTop.position.y = 2.11; rack.add(rackTop);

  // ---------- left wall: neon candlesticks, strategy poster, bookshelf with trophies and gold ----------
  const candles = new THREE.Group(); candles.position.set(-3.13, 1.9, -1.55); candles.rotation.y = Math.PI / 2; scene.add(candles);
  { const r = rng("candles"); let y = 0;
    for (let k = 0; k < 8; k++) {
      const up = r() < 0.62, h = 0.1 + r() * 0.28, mid = y + (up ? h / 2 : -h / 2);
      const m = glow(up ? "#39ff88" : "#ff3d7f", 1.8);
      const body = new THREE.Mesh(new THREE.BoxGeometry(0.07, h, 0.015), m); body.position.set(-0.5 + k * 0.14, mid, 0); candles.add(body);
      const wick = new THREE.Mesh(new THREE.BoxGeometry(0.012, h + 0.14, 0.01), m); wick.position.set(-0.5 + k * 0.14, mid, 0); candles.add(wick);
      y += up ? h * 0.7 : -h * 0.6; y = Math.max(-0.45, Math.min(0.45, y));
    }
    const frame = new THREE.Mesh(new THREE.BoxGeometry(1.35, 1.25, 0.01), acc(1.2)); frame.position.z = -0.015; candles.add(frame);
    const inner = new THREE.Mesh(new THREE.BoxGeometry(1.31, 1.21, 0.012), std("#0b0930")); inner.position.z = -0.008; candles.add(inner); }
  const poster = canvasTex(512, 720);
  add(new THREE.BoxGeometry(0.03, 0.86, 0.62), std("#0b0930"), -3.14, 1.45, -0.6);
  add(new THREE.PlaneGeometry(0.58, 0.82), new THREE.MeshBasicMaterial({ map: poster.t, color: new THREE.Color(0.9, 0.9, 0.9), toneMapped: false }), -3.12, 1.45, -0.6, 0, Math.PI / 2);
  function drawPoster(b, color) {
    const { g, c, t } = poster, W = c.width, H = c.height;
    const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, "#160f5e"); gr.addColorStop(1, "#05041a"); g.fillStyle = gr; g.fillRect(0, 0, W, H);
    // sunset grid
    g.strokeStyle = color; g.globalAlpha = 0.45; g.lineWidth = 2;
    for (let i = 0; i < 9; i++) { const y = 470 + i * i * 4; g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
    for (let i = -6; i <= 6; i++) { g.beginPath(); g.moveTo(W / 2 + i * 20, 470); g.lineTo(W / 2 + i * 120, H); g.stroke(); }
    g.globalAlpha = 1;
    const sun = g.createLinearGradient(0, 260, 0, 470); sun.addColorStop(0, "#ffe066"); sun.addColorStop(1, "#ff3d7f");
    g.fillStyle = sun; g.beginPath(); g.arc(W / 2, 470, 150, Math.PI, 0); g.fill();
    g.fillStyle = "#05041a"; for (let i = 0; i < 5; i++) g.fillRect(W / 2 - 160, 400 + i * 14, 320, 4 + i);
    const [a, z] = MOTTO[b.strategy] || ["TRADE THE", "PLAN"];
    g.textAlign = "center"; g.font = `900 64px ${FONT}`; g.fillStyle = "#ffffff"; g.shadowColor = color; g.shadowBlur = 20;
    g.fillText(a, W / 2, 110); g.fillStyle = color; g.fillText(z, W / 2, 185); g.shadowBlur = 0;
    g.font = `700 28px ${FONT}`; g.fillStyle = "#c9d2ff"; g.fillText(`${b.strategy_label} · ${b.symbol}`, W / 2, H - 40);
    t.needsUpdate = true;
  }
  // bookshelf
  const shelf = new THREE.Group(); shelf.position.set(-2.98, 0, 1.3); shelf.rotation.y = Math.PI / 2; scene.add(shelf);
  const wood = std("#2a1f7a", { roughness: 0.6 });
  for (const [w, h, d, x, y] of [[1.7, 1.9, 0.04, 0, 0.95], [0.04, 1.9, 0.36, -0.83, 0.95], [0.04, 1.9, 0.36, 0.83, 0.95]]) { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), wood); m.position.set(x, y, d === 0.04 ? -0.16 : 0); shelf.add(m); }
  const shelfYs = [0.05, 0.5, 0.95, 1.4, 1.88];
  for (const y of shelfYs) { const s = new THREE.Mesh(new THREE.BoxGeometry(1.66, 0.035, 0.36), wood); s.position.y = y; shelf.add(s);
    const strip = new THREE.Mesh(new THREE.BoxGeometry(1.66, 0.01, 0.01), acc(1.6)); strip.position.set(0, y - 0.025, 0.18); shelf.add(strip); }
  { const r = rng("books"), cols = ["#ff5c8a", "#3ad7ff", "#ffd166", "#7dffb2", "#b79cff", "#ff9a5c", "#e9ecff"];   // books on the bottom two shelves
    for (const y of [0.07, 0.52]) { let x = -0.78; while (x < 0.75) { const w = 0.04 + r() * 0.05, h = 0.25 + r() * 0.15;
      const bk = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.24), std(cols[(r() * cols.length) | 0], { roughness: 0.7, metalness: 0.05 }));
      bk.position.set(x + w / 2, y + h / 2 + 0.02, 0); bk.rotation.z = r() < 0.08 ? 0.25 : 0; shelf.add(bk); x += w + 0.006 + (r() < 0.1 ? 0.12 : 0); } } }
  // trophies (one per win, up to 10) and gold bars (one per $100 all-time profit, up to 24)
  const goldMat = new THREE.MeshStandardMaterial({ color: "#ffcf4a", metalness: 0.9, roughness: 0.22, emissive: "#a86a00", emissiveIntensity: 0.35 });
  const trophies = [];
  for (let k = 0; k < 10; k++) {
    const t = new THREE.Group(); t.position.set(-0.72 + k * 0.16, 0.97, 0); shelf.add(t);
    const base = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.04, 0.07), std("#2b2a6e")); base.position.y = 0.02; t.add(base);
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.012, 0.06, 8), goldMat); stem.position.y = 0.07; t.add(stem);
    const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.018, 0.07, 16, 1, true), goldMat); cup.position.y = 0.135; t.add(cup);
    for (const s of [-1, 1]) { const h = new THREE.Mesh(new THREE.TorusGeometry(0.018, 0.005, 6, 12), goldMat); h.position.set(s * 0.045, 0.14, 0); t.add(h); }
    t.visible = false; trophies.push(t);
  }
  const bars = [];
  const barGeo = new THREE.BoxGeometry(0.11, 0.035, 0.05);
  for (let k = 0; k < 24; k++) {
    const row = Math.floor(k / 8), i = k % 8, layer = row;
    const m = new THREE.Mesh(barGeo, goldMat); m.position.set(-0.62 + i * 0.125 + (layer % 2) * 0.06, 1.44 + layer * 0.037, (layer % 2 ? 0.03 : -0.03)); shelf.add(m); m.visible = false; bars.push(m);
  }
  const plaque = canvasTex(256, 64); const plaqueMesh = new THREE.Mesh(new THREE.PlaneGeometry(0.34, 0.085), new THREE.MeshBasicMaterial({ map: plaque.t, toneMapped: false }));
  plaqueMesh.position.set(0.55, 1.5, 0.12); shelf.add(plaqueMesh);
  // little robot figurine and a globe on the top shelf
  { const fig = new THREE.Group(); fig.position.set(0.55, 1.9, 0); shelf.add(fig);
    const b = new THREE.Mesh(new THREE.CapsuleGeometry(0.04, 0.05, 4, 10), goldMat); b.position.y = 0.07; fig.add(b);
    const h = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.06, 0.07), goldMat); h.position.y = 0.16; fig.add(h);
    const globe = new THREE.Mesh(new THREE.SphereGeometry(0.09, 20, 14), new THREE.MeshStandardMaterial({ color: "#3ad7ff", emissive: "#1b6cff", emissiveIntensity: 0.5, wireframe: true }));
    globe.position.set(-0.45, 2.02, 0); shelf.add(globe); shelf.userData.globe = globe; }

  // ---------- floor: patterned rug, tall plants, floor lamp, beanbag and side table ----------
  const rugTex = canvasTex(512, 512);
  add(new THREE.PlaneGeometry(3.4, 2.6), new THREE.MeshStandardMaterial({ map: rugTex.t, roughness: 0.95 }), 0.1, 0.006, 0.55, -Math.PI / 2);
  function drawRug(color) {
    const { g, t } = rugTex; g.fillStyle = "#17125a"; g.fillRect(0, 0, 512, 512);
    g.strokeStyle = color; g.lineWidth = 10; g.strokeRect(18, 18, 476, 476); g.lineWidth = 3; g.strokeRect(40, 40, 432, 432);
    g.globalAlpha = 0.35; g.fillStyle = color;
    for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) if ((i + j) % 2 === 0) { g.save(); g.translate(76 + i * 51, 76 + j * 51); g.rotate(Math.PI / 4); g.fillRect(-9, -9, 18, 18); g.restore(); }
    g.globalAlpha = 1; t.needsUpdate = true;
  }
  const leafMat = new THREE.MeshStandardMaterial({ color: "#2ee6a6", emissive: "#13a879", emissiveIntensity: 0.45, side: THREE.DoubleSide });
  function plant(x, z, h, seed) {
    const p = new THREE.Group(); p.position.set(x, 0, z); scene.add(p);
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.15, 0.38, 20), std("#e9ecff", { roughness: 0.3 })); pot.position.y = 0.19; p.add(pot);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.2, 0.012, 6, 32), acc(1.6)); ring.rotation.x = Math.PI / 2; ring.position.y = 0.37; p.add(ring);
    const r = rng(seed);
    for (let k = 0; k < 11; k++) {
      const a = r() * Math.PI * 2, tilt = 0.2 + r() * 0.6, len = h * (0.5 + r() * 0.5);
      const leaf = new THREE.Mesh(new THREE.PlaneGeometry(0.16, len), leafMat);
      leaf.geometry.translate(0, len / 2, 0); leaf.position.y = 0.36; leaf.rotation.set(Math.cos(a) * tilt, a, Math.sin(a) * tilt); p.add(leaf);
    }
    return p;
  }
  plant(-2.75, -1.75, 1.2, "p1");
  plant(2.55, -1.85, 0.9, "p2");
  // floor lamp
  add(new THREE.CylinderGeometry(0.16, 0.18, 0.03, 20), legMat, 2.6, 0.015, -0.9);
  add(new THREE.CylinderGeometry(0.015, 0.015, 1.7, 8), legMat, 2.6, 0.86, -0.9);
  add(new THREE.CylinderGeometry(0.16, 0.22, 0.3, 20, 1, true), new THREE.MeshStandardMaterial({ color: "#fff1c9", emissive: "#ffd28a", emissiveIntensity: 1.2, side: THREE.DoubleSide }), 2.6, 1.8, -0.9);
  const lampLight = new THREE.PointLight("#ffcf8a", 3, 4, 1.6); lampLight.position.set(2.6, 1.7, -0.9); scene.add(lampLight);
  // beanbag + side table with a lava lamp
  const bean = add(new THREE.SphereGeometry(0.45, 24, 16), std("#ff5c8a", { roughness: 0.85, metalness: 0 }), 2.7, 0.3, 1.0); bean.scale.set(1.1, 0.65, 1);
  add(new THREE.SphereGeometry(0.3, 20, 12), std("#ff5c8a", { roughness: 0.85, metalness: 0 }), 2.95, 0.55, 1.15).scale.set(1.2, 0.8, 0.6);
  add(new THREE.CylinderGeometry(0.22, 0.22, 0.03, 24), std("#2c2a9c"), 2.6, 0.5, 0.0);
  add(new THREE.CylinderGeometry(0.03, 0.05, 0.5, 8), legMat, 2.6, 0.25, 0.0);
  add(new THREE.CylinderGeometry(0.05, 0.07, 0.06, 16), legMat, 2.6, 0.545, 0.0);
  const lavaGlass = add(new THREE.CylinderGeometry(0.035, 0.06, 0.3, 16), new THREE.MeshStandardMaterial({ color: "#ff9ad5", emissive: "#ff3d7f", emissiveIntensity: 0.7, transparent: true, opacity: 0.75 }), 2.6, 0.73, 0.0);
  const blobs = [0, 1, 2].map(() => add(new THREE.SphereGeometry(0.025, 10, 8), glow("#ffe066", 2), 2.6, 0.7, 0.0));

  // ---------- on the desk: speakers, hologram projector, headphones, books ----------
  for (const x of [-0.82, 1.12]) {
    const sp = add(new THREE.BoxGeometry(0.13, 0.24, 0.13), std("#0d0c2a", { metalness: 0.6 }), x, 0.91, -0.62);
    add(new THREE.CircleGeometry(0.04, 20), acc(1.4), x, 0.95, -0.553);
    add(new THREE.CircleGeometry(0.022, 16), acc(1.4), x, 0.86, -0.553);
    sp.userData.speaker = true;
  }
  const holo = new THREE.Group(); holo.position.set(-0.6, 0.79, 0.12); scene.add(holo);
  const holoBase = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.1, 0.035, 24), std("#14123f", { metalness: 0.8 })); holoBase.position.y = 0.018; holo.add(holoBase);
  const holoRing = new THREE.Mesh(new THREE.TorusGeometry(0.075, 0.006, 6, 32), acc(2)); holoRing.rotation.x = Math.PI / 2; holoRing.position.y = 0.037; holo.add(holoRing);
  const cone = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.07, 0.3, 24, 1, true), new THREE.MeshBasicMaterial({ color: "#7ad7ff", transparent: true, opacity: 0.12, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }));
  cone.position.y = 0.19; holo.add(cone);
  const holoTex = canvasTex(256, 256);
  const holoCard = new THREE.Mesh(new THREE.PlaneGeometry(0.2, 0.2), new THREE.MeshBasicMaterial({ map: holoTex.t, transparent: true, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }));
  holoCard.position.y = 0.24; holo.add(holoCard);
  let holoKey = "";
  function drawHolo(b, color) {
    const p = b.position, arrow = p ? (p.direction === "bull" ? "▲" : "▼") : "◆", col = p ? (p.unrealized >= 0 ? "#39ff88" : "#ff3d7f") : color;
    const key = b.symbol + arrow + col; if (key === holoKey) return; holoKey = key;
    const { g, t } = holoTex; g.clearRect(0, 0, 256, 256); g.textAlign = "center"; g.textBaseline = "middle";
    g.shadowColor = col; g.shadowBlur = 18; g.fillStyle = col; g.font = `900 110px ${FONT}`; g.fillText(arrow, 128, 92);
    g.font = `900 64px ${FONT}`; g.fillStyle = "#ffffff"; g.fillText(b.symbol, 128, 200); t.needsUpdate = true;
  }
  // headphones resting on the desk
  { const hp = new THREE.Group(); hp.position.set(-1.0, 0.8, 0.22); hp.rotation.set(-Math.PI / 2 + 0.2, 0, 0.5); scene.add(hp);
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.1, 0.012, 8, 24, Math.PI), std("#1a1840", { metalness: 0.6 })); hp.add(band);
    for (const s of [-1, 1]) { const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.035, 16), std("#1a1840")); cup.rotation.z = Math.PI / 2; cup.position.set(s * 0.1, 0, 0); hp.add(cup);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(0.04, 0.006, 6, 20), acc(1.6)); ring.rotation.y = Math.PI / 2; ring.position.set(s * 0.12, 0, 0); hp.add(ring); } }
  // under-desk glow
  const under = new THREE.PointLight("#7ad7ff", 2, 2.2, 1.5); under.position.set(0.15, 0.45, -0.2); scene.add(under);

  // ---------- dust in the air ----------
  const N = 160, dgeo = new THREE.BufferGeometry(), DP = new Float32Array(N * 3), seeds = [];
  { const r = rng("dust"); for (let i = 0; i < N; i++) { seeds.push([r() * 6 - 2.7, r() * 3.6 + 0.1, r() * 5 - 2, r() * 6.3]); } }
  dgeo.setAttribute("position", new THREE.BufferAttribute(DP, 3));
  const dust = new THREE.Points(dgeo, new THREE.PointsMaterial({ color: "#bcc6ff", size: 0.018, transparent: true, opacity: 0.55, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }));
  scene.add(dust);

  // ---------- api ----------
  let accent = "#7ad7ff", busy = 0.3, lastBot = null;
  return {
    screens: [{ name: "wall", mesh: tvMesh, w: 1.76, h: 0.99, n: new THREE.Vector3(-1, 0, 0), center: tvMesh.position.clone() }],
    setAccent(color, b) {
      accent = color;
      for (const m of accentMats) m.color.set(color).multiplyScalar(m.userData.k);
      cone.material.color.set(color); under.color.set(color); holoKey = "";
      if (b) { drawPoster(b, color); drawRug(color); }
    },
    update(b, state, mood) {
      busy = mood === "sleep" ? 0.15 : mood === "scan" ? 0.6 : 1;
      if (!lastBot || lastBot.strategy !== b.strategy || lastBot.id !== b.id) drawPoster(b, accent);
      lastBot = b;
      const wins = b.wins || 0;
      trophies.forEach((t, k) => (t.visible = k < Math.min(10, wins)));
      const nBars = Math.max(0, Math.min(24, Math.floor((b.total_pnl || 0) / 100)));
      bars.forEach((m, k) => (m.visible = k < nBars));
      const { g, t } = plaque; g.fillStyle = "#1a1458"; g.fillRect(0, 0, 256, 64); g.font = `800 26px ${FONT}`; g.textAlign = "center"; g.textBaseline = "middle";
      g.fillStyle = (b.total_pnl || 0) >= 0 ? "#ffe066" : "#ff7aa8"; g.fillText(`VAULT ${money(b.total_pnl)}`, 128, 33); t.needsUpdate = true;
      drawTV(state); drawTicker(state); drawHolo(b, accent);
      lampLight.intensity = mood === "sleep" ? 1.5 : 3;
    },
    tick(t, reduce) {
      tk.t.offset.x = reduce ? 0 : (t * 0.035) % 1;
      if (!reduce && Math.random() < 0.25 + busy) { const m = leds[(Math.random() * leds.length) | 0]; const r = Math.random(); m.color.set(r < 0.1 ? "#ff3d7f" : r < 0.45 ? accent : "#39ff88"); m.color.multiplyScalar(Math.random() < 0.3 ? 0.15 : 1.8); }
      holoCard.rotation.y = t * 1.2; holoRing.rotation.z = t * 2; cone.material.opacity = 0.1 + 0.05 * Math.sin(t * 3);
      holoCard.position.y = 0.24 + Math.sin(t * 2) * 0.012;
      blobs.forEach((bl, i) => { const e = (Math.sin(t * 0.5 + i * 2.1) + 1) / 2; bl.position.set(2.6 + Math.sin(t + i) * 0.012, 0.6 + e * 0.24, 0.0); bl.scale.setScalar(0.8 + 0.4 * Math.sin(t * 0.7 + i)); });
      if (shelf.userData.globe) shelf.userData.globe.rotation.y = t * 0.3;
      for (let i = 0; i < N; i++) { const s = seeds[i]; DP[i * 3] = s[0] + Math.sin(t * 0.13 + s[3]) * 0.3; DP[i * 3 + 1] = s[1] + Math.sin(t * 0.09 + s[3] * 2) * 0.25; DP[i * 3 + 2] = s[2] + Math.cos(t * 0.11 + s[3]) * 0.3; }
      dgeo.attributes.position.needsUpdate = true;
    },
  };
}
