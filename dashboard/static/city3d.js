// Bot City: a neon city on a round platform. Each bot is a tower on its own block.
//   tower height      = all-time P&L                 light beam color = what the bot is doing
//   beam: green = in a winning trade, pink = in a losing trade, cyan = scanning, amber = paused/stopped, dim = idle
//   floating tag      = name, live status, today's P&L
//   Treasury dome     = whole account (value, today, all-time); the orb above it links to every bot
//   backdrop          = live price chart
// Drag to rotate, scroll to zoom, click a tower to jump to its card.
import * as THREE from "three";
import { OrbitControls } from "./vendor/jsm/controls/OrbitControls.js";
import { EffectComposer } from "./vendor/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "./vendor/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "./vendor/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "./vendor/jsm/postprocessing/OutputPass.js";

const root = document.getElementById("city");
const webglOk = (() => { try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch { return false; } })();

function rng(seed) { let s = 7; for (const c of String(seed)) s = (s * 31 + c.charCodeAt(0)) >>> 0; return () => ((s = (s * 1103515245 + 12345) >>> 0) / 4294967296); }
const money = (n) => (n < 0 ? "-" : n > 0 ? "+" : "") + "$" + Math.abs(n).toLocaleString(undefined, { maximumFractionDigits: 0 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const NEON = { green: "#39ff88", pink: "#ff3d7f", cyan: "#3ad7ff", amber: "#ffb347", dim: "#5866ff", red: "#ff4d5e" };

function statusOf(b) {
  if (b.position) return b.position.unrealized >= 0 ? "win" : "lose";
  if (b.status === "Scanning") return "scan";
  if (b.status === "Error") return "err";
  if (/Paused|cap|Kill|Done/.test(b.status)) return "stop";
  return "idle";
}
const BEAM = { win: NEON.green, lose: NEON.pink, scan: NEON.cyan, stop: NEON.amber, err: NEON.red, idle: NEON.dim };

function statusLine(b) {
  const p = b.position;
  if (!p) return esc(b.status);
  const what = p.kind === "credit_spread" ? (p.direction === "bull" ? "PUT SPREAD" : "CALL SPREAD") : (p.direction === "bull" ? "CALL" : "PUT");
  const arrow = p.direction === "bull" ? "▲" : "▼";
  return `in trade ${arrow} ${what} ${p.return_pct > 0 ? "+" : ""}${p.return_pct}%`;
}

function windowTexture(seed, cols, rows, density) {
  const r = rng(seed), cw = 16, ch = 18;
  const c = document.createElement("canvas"); c.width = cols * cw; c.height = rows * ch;
  const g = c.getContext("2d");
  g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height);
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (r() > density) continue;
    const v = 170 + Math.floor(r() * 85);
    g.fillStyle = `rgb(${v},${v},${Math.min(255, v + 20)})`;
    g.fillRect(x * cw + 4, y * ch + 4, cw - 8, ch - 8);
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}

function neonText(lines, { w = 512, h = 160, border = "#3ad7ff", bg = "rgba(8,10,40,0.92)" } = {}) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const g = c.getContext("2d");
  g.fillStyle = bg; g.fillRect(0, 0, w, h);
  g.strokeStyle = border; g.lineWidth = 8; g.shadowColor = border; g.shadowBlur = 18; g.strokeRect(6, 6, w - 12, h - 12);
  g.textAlign = "center"; g.textBaseline = "middle";
  const step = h / (lines.length + 1);
  lines.forEach((ln, i) => {
    g.font = `800 ${ln.size || 44}px Inter, Segoe UI, Arial, sans-serif`;
    g.fillStyle = ln.color || "#fff"; g.shadowColor = ln.color || "#fff"; g.shadowBlur = 14;
    g.fillText(ln.text, w / 2, step * (i + 1));
  });
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function start() {
  root.innerHTML = "";
  root.classList.add("three");
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  root.appendChild(renderer.domElement);
  const labels = document.createElement("div"); labels.className = "labels3d"; root.appendChild(labels);
  const hint = document.createElement("div"); hint.className = "hint3d"; hint.textContent = "drag to rotate · scroll to zoom · click a tower"; root.appendChild(hint);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#140f5c");
  scene.fog = new THREE.Fog("#1a1470", 160, 420);
  const camera = new THREE.PerspectiveCamera(40, 2, 0.5, 1200);
  const HOME = new THREE.Vector3(0, 88, 205);
  camera.position.copy(HOME);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 26, -25);
  controls.enableDamping = true; controls.dampingFactor = 0.06;
  controls.minDistance = 60; controls.maxDistance = 300; controls.maxPolarAngle = Math.PI * 0.46;
  let userMoved = false, idleTimer;
  controls.addEventListener("start", () => { userMoved = true; clearTimeout(idleTimer); });
  controls.addEventListener("end", () => { idleTimer = setTimeout(() => (userMoved = false), 15000); });

  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(512, 512), 0.6, 0.45, 0.8);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());

  // lights
  scene.add(new THREE.HemisphereLight("#8f8cff", "#1a1660", 1.4));
  const key = new THREE.DirectionalLight("#b8c4ff", 1.2); key.position.set(-60, 120, 80); scene.add(key);

  // ---------- backdrop: skyline + price chart wall ----------
  const sk = rng("skyline");
  const skyTex = windowTexture("sky", 8, 30, 0.35); skyTex.wrapS = skyTex.wrapT = THREE.RepeatWrapping;
  const skyMat = new THREE.MeshStandardMaterial({ color: "#2a2490", emissive: "#9fb6ff", emissiveMap: skyTex, emissiveIntensity: 0.55, roughness: 0.8 });
  const skyInst = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), skyMat, 160), m4 = new THREE.Matrix4();
  for (let i = 0; i < 160; i++) {
    const a = Math.PI * (0.05 + 0.9 * sk()) + Math.PI, R = 170 + sk() * 110;
    const x = Math.cos(a) * R * 1.4, z = Math.sin(a) * R - 20, w = 10 + sk() * 18, h = 20 + sk() * 70;
    m4.compose(new THREE.Vector3(x, h / 2, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(0, sk() * 0.4, 0)), new THREE.Vector3(w, h, w));
    skyInst.setMatrixAt(i, m4);
  }
  scene.add(skyInst);

  const chartCanvas = document.createElement("canvas"); chartCanvas.width = 1600; chartCanvas.height = 480;
  const chartTex = new THREE.CanvasTexture(chartCanvas); chartTex.colorSpace = THREE.SRGBColorSpace;
  const chartWall = new THREE.Mesh(new THREE.PlaneGeometry(330, 99), new THREE.MeshBasicMaterial({ map: chartTex, transparent: true, depthWrite: false, toneMapped: false }));
  chartWall.position.set(0, 56, -150); scene.add(chartWall);
  let chartSym = null;
  function drawChart(state) {
    const syms = Object.keys(state.prices || {});
    if (!syms.length) return;
    chartSym = chartSym && syms.includes(chartSym) ? chartSym : (syms.includes("QQQ") ? "QQQ" : syms[0]);
    const pts = state.prices[chartSym] || [];
    const g = chartCanvas.getContext("2d"), W = chartCanvas.width, H = chartCanvas.height;
    g.clearRect(0, 0, W, H);
    g.fillStyle = "rgba(20,16,90,0.35)"; g.fillRect(0, 0, W, H);
    g.strokeStyle = "rgba(120,140,255,0.35)"; g.lineWidth = 2;
    for (let x = 0; x <= W; x += 80) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); }
    for (let y = 0; y <= H; y += 80) { g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
    if (pts.length > 1) {
      const lo = Math.min(...pts), hi = Math.max(...pts), pad = (hi - lo) * 0.15 || 1;
      const X = (i) => 30 + (i / (pts.length - 1)) * (W - 60), Y = (v) => H - 40 - ((v - lo + pad) / (hi - lo + 2 * pad)) * (H - 90);
      const up = pts[pts.length - 1] >= pts[0];
      g.shadowColor = up ? "#7dffb0" : "#ff7aa8"; g.shadowBlur = 22;
      g.strokeStyle = "#ffffff"; g.lineWidth = 5; g.beginPath();
      pts.forEach((v, i) => (i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v)))); g.stroke();
      g.shadowBlur = 0;
      const chg = pts[pts.length - 1] - pts[0], pct = (chg / pts[0]) * 100;
      g.font = "800 46px Inter, Segoe UI, Arial"; g.fillStyle = up ? "#5dff9b" : "#ff6b9a"; g.textAlign = "left";
      g.fillText(`${chartSym} ${pts[pts.length - 1].toFixed(2)}  ${chg >= 0 ? "+" : ""}${pct.toFixed(2)}%`, 34, 60);
    } else {
      g.font = "700 40px Inter, Segoe UI, Arial"; g.fillStyle = "#aab4ff"; g.fillText(`${chartSym}: chart starts when the market opens`, 34, 60);
    }
    chartTex.needsUpdate = true;
  }
  chartWall.userData.click = () => { const s = Object.keys(window.__lastState?.prices || {}); if (s.length) { chartSym = s[(s.indexOf(chartSym) + 1) % s.length]; drawChart(window.__lastState); } };

  // ---------- platform ----------
  const PR = 105, PC = new THREE.Vector3(0, 0, -15);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(2000, 2000), new THREE.MeshStandardMaterial({ color: "#1b1670", roughness: 1 }));
  ground.rotation.x = -Math.PI / 2; ground.position.y = -6; scene.add(ground);
  const deck = new THREE.Mesh(new THREE.CylinderGeometry(PR, PR + 2, 6, 96), new THREE.MeshStandardMaterial({ color: "#211c86", roughness: 0.55, metalness: 0.25 }));
  deck.position.set(PC.x, -3, PC.z); scene.add(deck);
  const glowMat = (c, o = 1) => new THREE.MeshBasicMaterial({ color: c, transparent: o < 1, opacity: o, toneMapped: false });
  const edge = new THREE.Mesh(new THREE.TorusGeometry(PR + 1, 0.6, 8, 160), glowMat("#6fb6ff"));
  edge.rotation.x = Math.PI / 2; edge.position.set(PC.x, 0.2, PC.z); scene.add(edge);
  // floor rings and spokes
  for (const r of [30, 62, 88]) {
    const ring = new THREE.Mesh(new THREE.RingGeometry(r - 0.25, r + 0.25, 128), glowMat("#7a8dff", 0.55));
    ring.rotation.x = -Math.PI / 2; ring.position.set(PC.x, 0.05, PC.z); scene.add(ring);
  }
  for (let k = 0; k < 12; k++) {
    const a = (k / 12) * Math.PI * 2, len = PR - 30;
    const sp = new THREE.Mesh(new THREE.PlaneGeometry(0.4, len), glowMat("#6a78ff", 0.35));
    sp.rotation.x = -Math.PI / 2; sp.rotation.z = -a;
    sp.position.set(PC.x + Math.sin(a) * (30 + len / 2), 0.06, PC.z + Math.cos(a) * (30 + len / 2)); scene.add(sp);
  }
  // railing with glowing top rail, posts and lamps
  const rail = new THREE.Mesh(new THREE.TorusGeometry(PR - 1, 0.35, 8, 160), glowMat("#bfe3ff"));
  rail.rotation.x = Math.PI / 2; rail.position.set(PC.x, 4.2, PC.z); scene.add(rail);
  const rail2 = rail.clone(); rail2.position.y = 2.2; rail2.scale.setScalar(1); scene.add(rail2);
  const postGeo = new THREE.CylinderGeometry(0.25, 0.25, 4.4, 6), postMat = new THREE.MeshStandardMaterial({ color: "#8fa3ff", metalness: 0.6, roughness: 0.3 });
  const lampGeo = new THREE.SphereGeometry(0.7, 12, 8), lampMat = glowMat("#fff6d8");
  for (let k = 0; k < 72; k++) {
    const a = (k / 72) * Math.PI * 2, x = PC.x + Math.cos(a) * (PR - 1), z = PC.z + Math.sin(a) * (PR - 1);
    const post = new THREE.Mesh(postGeo, postMat); post.position.set(x, 2.2, z); scene.add(post);
    if (k % 4 === 0) {
      const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.2, 9, 6), postMat); pole.position.set(x, 4.5, z); scene.add(pole);
      const lamp = new THREE.Mesh(lampGeo, lampMat); lamp.position.set(x, 9.3, z); scene.add(lamp);
    }
  }
  // neon billboards (dynamic text)
  const boards = [];
  function addBoard(x, z, h, rotY, color) {
    const g = new THREE.Group(); g.position.set(x, 0, z); g.rotation.y = rotY;
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.7, h, 8), postMat); pole.position.y = h / 2; g.add(pole);
    const mat = new THREE.MeshBasicMaterial({ toneMapped: false, transparent: true });
    const panel = new THREE.Mesh(new THREE.PlaneGeometry(36, 11), mat); panel.position.y = h + 5; g.add(panel);
    scene.add(g); boards.push({ mat, color, last: "" });
  }
  addBoard(-118, -70, 62, 0.55, "#39ff88");
  addBoard(118, -70, 62, -0.55, "#ffd84a");
  addBoard(-70, -128, 80, 0.25, "#ff3d7f");
  addBoard(70, -128, 80, -0.25, "#3ad7ff");
  function updateBoards(state) {
    const r = state.risk || {};
    const texts = [
      state.demo ? "DEMO MARKET" : "LIVE MARKET",
      `PAPER $${Math.round(state.equity).toLocaleString()}`,
      r.kill_switch_enabled ? (r.kill_switch_engaged ? "KILL SWITCH ON" : "KILL SWITCH ARMED") : "SAFETY OFF",
      `${state.open_positions} OPEN · ${state.win_rate ?? "–"}% WIN`,
    ];
    boards.forEach((b, i) => {
      if (b.last === texts[i]) return;
      b.last = texts[i]; b.mat.map?.dispose(); b.mat.map = neonText([{ text: texts[i], color: b.color, size: 58 }], { w: 640, h: 196, border: b.color }); b.mat.needsUpdate = true;
    });
  }

  // ---------- treasury dome (whole account) + hub orb ----------
  const TRE = new THREE.Vector3(0, 0, 42);
  const domeBase = new THREE.Mesh(new THREE.CylinderGeometry(15, 16, 2, 48), new THREE.MeshStandardMaterial({ color: "#2b2599", metalness: 0.4, roughness: 0.4 }));
  domeBase.position.set(TRE.x, 1, TRE.z); scene.add(domeBase);
  const pad = new THREE.Mesh(new THREE.RingGeometry(17, 18.2, 64), glowMat("#fff1c2")); pad.rotation.x = -Math.PI / 2; pad.position.set(TRE.x, 0.1, TRE.z); scene.add(pad);
  const drum = new THREE.Mesh(new THREE.CylinderGeometry(11, 11, 9, 48, 1, true), new THREE.MeshStandardMaterial({ color: "#c9774f", emissive: "#ff9b5e", emissiveIntensity: 0.2, side: THREE.DoubleSide }));
  drum.position.set(TRE.x, 6.5, TRE.z); scene.add(drum);
  for (let k = 0; k < 16; k++) {
    const a = (k / 16) * Math.PI * 2;
    const col = new THREE.Mesh(new THREE.BoxGeometry(1.1, 9.4, 1.1), glowMat("#e8d6b8"));
    col.position.set(TRE.x + Math.cos(a) * 11.3, 6.5, TRE.z + Math.sin(a) * 11.3); scene.add(col);
  }
  const domeMat = new THREE.MeshStandardMaterial({ color: "#fff6e6", emissive: "#ffd9a0", emissiveIntensity: 0.4 });
  const dome = new THREE.Mesh(new THREE.SphereGeometry(11.5, 48, 24, 0, Math.PI * 2, 0, Math.PI / 2), domeMat);
  dome.position.set(TRE.x, 11, TRE.z); scene.add(dome);
  const ORB = new THREE.Vector3(0, 92, -10);
  const orb = new THREE.Mesh(new THREE.SphereGeometry(3, 32, 16), glowMat("#ffffff"));
  orb.position.copy(ORB); scene.add(orb);
  const orbRing = new THREE.Mesh(new THREE.TorusGeometry(7.5, 0.25, 8, 64), glowMat("#ffffff"));
  orbRing.position.copy(ORB); orbRing.rotation.x = Math.PI / 2; scene.add(orbRing);
  const orbRing2 = orbRing.clone(); orbRing2.scale.setScalar(1.45); scene.add(orbRing2);
  const hubBeam = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.6, 1, 12, 1, true), new THREE.MeshBasicMaterial({ color: "#fff1c2", transparent: true, opacity: 0.22, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
  { const a = new THREE.Vector3(TRE.x, 20, TRE.z), d = ORB.clone().sub(a); hubBeam.scale.y = d.length(); hubBeam.position.copy(a).addScaledVector(d, 0.5); hubBeam.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize()); scene.add(hubBeam); }
  const treLabel = document.createElement("div"); treLabel.className = "tlabel treasury"; labels.appendChild(treLabel);
  treLabel.onclick = () => document.querySelector(".kpis")?.scrollIntoView({ behavior: "smooth", block: "center" });

  // trees
  const treeGeo = new THREE.ConeGeometry(1.4, 4.5, 8), treeMat = new THREE.MeshStandardMaterial({ color: "#2fd3e6", emissive: "#21b8d0", emissiveIntensity: 0.6 });
  const tr = rng("trees");
  for (let k = 0; k < 28; k++) {
    const a = tr() * Math.PI * 2, r = 20 + tr() * 6;
    const t = new THREE.Mesh(treeGeo, treeMat); t.position.set(TRE.x + Math.cos(a) * r, 2.25, TRE.z + Math.sin(a) * r * 0.8); scene.add(t);
  }

  // ---------- bot towers ----------
  const towers = new Map();
  const links = new THREE.Group(); scene.add(links);
  const pulses = [];

  function slot(i, n) {
    const span = Math.min(150, 34 * (n - 1)) * Math.PI / 180;
    const a = n === 1 ? 0 : -span / 2 + (span * i) / (n - 1);
    const R = 62;
    return new THREE.Vector3(PC.x + Math.sin(a) * R * 1.12, 0, PC.z - Math.cos(a) * R + 18);
  }

  function buildTower(b, i, n, marketOpen) {
    const g = new THREE.Group(); g.position.copy(slot(i, n));
    const r = rng(b.id);
    const H = Math.max(18, Math.min(60, 34 + (b.total_pnl / 2000) * 16));
    const st = statusOf(b), beamColor = new THREE.Color(BEAM[st]);
    // block / plinth
    const plinth = new THREE.Mesh(new THREE.BoxGeometry(28, 2, 24), new THREE.MeshStandardMaterial({ color: "#1d1880", roughness: 0.5, metalness: 0.3 }));
    plinth.position.y = 1; plinth.userData.bot = b.id; g.add(plinth);
    const pe = new THREE.LineSegments(new THREE.EdgesGeometry(plinth.geometry), new THREE.LineBasicMaterial({ color: "#8fb2ff", toneMapped: false }));
    pe.position.copy(plinth.position); g.add(pe);
    const dayCol = b.day_pnl > 0 ? NEON.green : b.day_pnl < 0 ? NEON.pink : "#7f8cff";
    const under = new THREE.Mesh(new THREE.PlaneGeometry(30, 26), glowMat(dayCol, 0.25)); under.rotation.x = -Math.PI / 2; under.position.y = 0.08; g.add(under);
    const lit = marketOpen ? 0.6 : 0.2;
    const winMat = (seed, cols, rows, glass) => new THREE.MeshStandardMaterial({
      color: glass ? "#2a3fb5" : "#1f1a7a", roughness: glass ? 0.25 : 0.6, metalness: glass ? 0.6 : 0.2,
      emissive: "#e9efff", emissiveMap: windowTexture(b.id + seed, cols, rows, lit), emissiveIntensity: 1.25,
    });
    const capMat = new THREE.MeshStandardMaterial({ color: "#2a2496", roughness: 0.5 });
    const box = (w, h, d, x, y, z, seed, glass) => {
      const mat = winMat(seed, Math.max(2, Math.round(w / 1.4)), Math.max(3, Math.round(h / 1.5)), glass);
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), [mat, mat, capMat, capMat, mat, mat]);
      mesh.position.set(x, y + h / 2, z); mesh.userData.bot = b.id; g.add(mesh);
      const cap = new THREE.Mesh(new THREE.BoxGeometry(w * 0.5, 0.8, d * 0.5), new THREE.MeshStandardMaterial({ color: "#3b4fe0", emissive: "#3b4fe0", emissiveIntensity: 0.4 }));
      cap.position.set(x, y + h + 0.4, z); g.add(cap);
      return y + h;
    };
    // little buildings on the block
    for (let k = 0; k < 6; k++) {
      const side = k % 2 ? 1 : -1, w = 3.5 + r() * 2.5, h = 5 + r() * 9;
      box(w, h, w, side * (8.5 + r() * 2.5), 2, -8 + (k >> 1) * 7.5 + r(), "s" + k, false);
    }
    // main tower, shape depends on strategy
    let top;
    if (b.strategy === "credit_spread") {
      top = box(11, H * 0.55, 10, 0, 2, 0, "a");
      top = box(8.5, H * 0.27, 8, 0, top, 0, "b");
      top = box(6, H * 0.18, 5.5, 0, top, 0, "c");
    } else if (b.strategy === "scalp_0dte") {
      top = box(8, H, 8, 0, 2, 0, "a", true);
    } else {
      top = box(9, H * 0.7, 9, 0, 2, 0, "a");
      top = box(6.5, H * 0.3, 6.5, 0, top, 0, "b");
    }
    // nameplate on the tower face
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(9, 3.2), new THREE.MeshBasicMaterial({ toneMapped: false }));
    plate.position.set(0, 7.5, (b.strategy === "credit_spread" ? 5 : b.strategy === "scalp_0dte" ? 4 : 4.5) + 0.05);
    g.add(plate);
    // light beam + halo rings
    const beamH = 110;
    const beamOpacity = st === "idle" ? 0.25 : 0.85;
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.9, 1.3, beamH, 16, 1, true),
      new THREE.MeshBasicMaterial({ color: beamColor, transparent: true, opacity: beamOpacity, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
    beam.position.y = top + beamH / 2; g.add(beam);
    const core = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.4, beamH, 8, 1, true), glowMat("#ffffff", st === "idle" ? 0.1 : 0.45));
    core.position.copy(beam.position); g.add(core);
    const rings = [];
    for (let k = 0; k < 2; k++) {
      const ring = new THREE.Mesh(new THREE.TorusGeometry(4 + k * 1.8, 0.18, 8, 48), glowMat(beamColor));
      ring.rotation.x = Math.PI / 2; ring.position.y = top + 2 + k * 2.5; g.add(ring); rings.push(ring);
    }
    // floating tag
    const el = document.createElement("div"); el.className = "tlabel neon";
    el.style.setProperty("--c", BEAM[st]);
    el.innerHTML = `<div class="n">${esc(b.name)}</div><div class="st"></div><div class="p"></div>`;
    el.onclick = () => focusCard(b.id);
    return { group: g, top, beam, core, rings, plate, label: el, st, pulse: st === "scan" || st === "err", lift: i % 2 ? 30 : 16 };
  }

  function updateTag(t, b) {
    t.label.querySelector(".st").innerHTML = statusLine(b);
    const p = t.label.querySelector(".p");
    p.textContent = `today ${money(b.day_pnl)}`; p.className = "p " + (b.day_pnl > 0 ? "up" : b.day_pnl < 0 ? "down" : "");
    const key = `${b.name}|${Math.round(b.day_pnl)}`;
    if (t.plate.userData.key !== key) {
      t.plate.userData.key = key;
      t.plate.material.map?.dispose();
      t.plate.material.map = neonText([{ text: b.name.toUpperCase(), size: 40, color: "#ffffff" }, { text: money(b.day_pnl), size: 46, color: b.day_pnl > 0 ? NEON.green : b.day_pnl < 0 ? NEON.pink : "#c9d2ff" }], { w: 420, h: 150, border: "#9fb6ff" });
      t.plate.material.needsUpdate = true;
    }
  }

  function rebuildLinks() {
    links.clear(); pulses.length = 0;
    for (const { t } of towers.values()) {
      const end = new THREE.Vector3(0, t.top + 2, 0).add(t.group.position);
      const geo = new THREE.BufferGeometry().setFromPoints([ORB, end]);
      links.add(new THREE.Line(geo, new THREE.LineBasicMaterial({ color: "#d9e4ff", transparent: true, opacity: 0.55, toneMapped: false })));
      for (let k = 0; k < 2; k++) {
        const s = new THREE.Mesh(new THREE.SphereGeometry(0.55, 10, 8), glowMat(BEAM[t.st]));
        links.add(s); pulses.push({ s, a: ORB.clone(), b: end, off: k * 0.5 + Math.random() * 0.2 });
      }
    }
  }

  function dispose(obj) {
    obj.traverse((o) => {
      o.geometry?.dispose?.();
      const ms = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
      ms.forEach((mm) => { mm.emissiveMap?.dispose?.(); mm.map?.dispose?.(); mm.dispose(); });
    });
  }

  function focusCard(id) {
    const card = document.getElementById("bot-" + id);
    if (card) { card.scrollIntoView({ behavior: "smooth", block: "center" }); card.classList.add("flash"); setTimeout(() => card.classList.remove("flash"), 1200); }
  }

  let lastChart = 0;
  window.renderCity = function (state) {
    if (!state) return;
    const n = state.bots.length;
    let changed = false;
    const ids = new Set(state.bots.map((b) => b.id));
    for (const [id, cur] of towers) if (!ids.has(id)) { scene.remove(cur.t.group); dispose(cur.t.group); cur.t.label.remove(); towers.delete(id); changed = true; }
    state.bots.forEach((b, i) => {
      const sig = [b.strategy, statusOf(b), Math.round(b.total_pnl / 100), Math.sign(b.day_pnl), state.market_open, i, n].join("|");
      let cur = towers.get(b.id);
      if (!cur || cur.sig !== sig) {
        if (cur) { scene.remove(cur.t.group); dispose(cur.t.group); cur.t.label.remove(); }
        const t = buildTower(b, i, n, state.market_open);
        scene.add(t.group); labels.appendChild(t.label);
        cur = { sig, t }; towers.set(b.id, cur); changed = true;
      }
      updateTag(cur.t, b);
    });
    if (changed) { scene.updateMatrixWorld(true); rebuildLinks(); }
    // treasury
    const dc = state.day_pnl > 0 ? "up" : state.day_pnl < 0 ? "down" : "";
    treLabel.innerHTML = `<div class="n">TREASURY · ${state.trades} trades</div><div class="big ${state.total_pnl > 0 ? "up" : state.total_pnl < 0 ? "down" : ""}">${money(state.total_pnl)}</div>
      <div class="st">account $${Math.round(state.equity).toLocaleString()} · <span class="${dc}">today ${money(state.day_pnl)}</span></div>`;
    orb.material.color.set(state.day_pnl > 0 ? "#c8ffe0" : state.day_pnl < 0 ? "#ffd0de" : "#ffffff");
    skyMat.emissiveIntensity = state.market_open ? 0.55 : 0.25;
    updateBoards(state);
    if (Date.now() - lastChart > 4000) { lastChart = Date.now(); drawChart(state); }
  };

  // click to focus
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
  let downAt = null;
  renderer.domElement.addEventListener("pointerdown", (e) => (downAt = [e.clientX, e.clientY]));
  renderer.domElement.addEventListener("pointerup", (e) => {
    if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, camera);
    const hits = ray.intersectObjects([chartWall, ...[...towers.values()].map((v) => v.t.group)], true);
    const h = hits.find((x) => x.object.userData.bot || x.object.userData.click);
    if (h?.object.userData.bot) focusCard(h.object.userData.bot); else h?.object.userData.click?.();
  });

  function resize() {
    const w = root.clientWidth, h = root.clientHeight;
    renderer.setSize(w, h, false); composer.setSize(w, h);
    camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(root); resize();

  const clock = new THREE.Clock(), v = new THREE.Vector3();
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  renderer.setAnimationLoop(() => {
    const t = clock.getElapsedTime();
    if (!userMoved && !reduce) {
      // gentle sway around the front view
      const a = Math.sin(t * 0.08) * 0.32, d = Math.hypot(HOME.x, HOME.z);
      camera.position.set(Math.sin(a) * d, HOME.y, Math.cos(a) * d + controls.target.z * 0);
    }
    controls.update();
    orbRing.rotation.z = t * 0.6; orbRing2.rotation.y = t * 0.4; orbRing2.rotation.x = Math.PI / 2 + Math.sin(t * 0.5) * 0.3;
    orb.scale.setScalar(1 + Math.sin(t * 2) * 0.06);
    for (const p of pulses) { const f = ((t * 0.35 + p.off) % 1); p.s.position.lerpVectors(p.a, p.b, f); }
    const w = root.clientWidth, h = root.clientHeight;
    const place = (el, pos) => {
      v.copy(pos).project(camera);
      const vis = v.z < 1 && Math.abs(v.x) < 1.15 && Math.abs(v.y) < 1.15;
      el.style.display = vis ? "" : "none";
      if (vis) { el.style.zIndex = String(1000 - Math.round(v.z * 1000)); el.style.transform = `translate(-50%,-100%) translate(${((v.x + 1) / 2) * w}px,${Math.max(((1 - v.y) / 2) * h, 70)}px)`; }
    };
    for (const { t: tw } of towers.values()) {
      const pulse = tw.pulse && !reduce ? 0.55 + 0.45 * Math.sin(t * 5) : 1;
      tw.beam.material.opacity = (tw.st === "idle" ? 0.25 : 0.85) * pulse;
      tw.rings.forEach((r, k) => { r.position.y = tw.top + 2 + k * 2.5 + Math.sin(t * 1.5 + k) * 0.8; r.scale.setScalar(1 + Math.sin(t * 2 + k) * 0.08); });
      place(tw.label, new THREE.Vector3(0, tw.top + tw.lift, 0).add(tw.group.position));
    }
    place(treLabel, new THREE.Vector3(TRE.x + 34, 16, TRE.z + 4));
    composer.render();
  });

  if (window.__lastState) window.renderCity(window.__lastState);
}

if (root && webglOk) start();
