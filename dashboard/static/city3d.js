// Bot City: a neon city on a round platform. Each bot is a tower on its own block.
//   tower height      = all-time P&L                 light beam color = what the bot is doing
//   beam: green = in a winning trade, pink = in a losing trade, cyan = scanning, amber = paused/stopped, dim = idle
//   floating tag      = name, live status, today's P&L
//   Treasury dome     = whole account (value, today, all-time); the orb above it links to every bot
//   backdrop          = live price chart
//   traffic           = cars on the ring road, an elevated train and a highway; busier when bots are working.
//                       a gold truck carries each win from the tower to the Treasury (red for a loss)
// Drag to rotate, scroll to zoom, click a tower to step inside its trading room (room3d.js).
import * as THREE from "three";
import { OrbitControls } from "./vendor/jsm/controls/OrbitControls.js";
import { EffectComposer } from "./vendor/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "./vendor/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "./vendor/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "./vendor/jsm/postprocessing/OutputPass.js";
import { createRoom } from "./room3d.js";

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

function remember(list, m) { list.push(m); return m; }

function start() {
  root.innerHTML = "";
  root.classList.add("three");
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  root.appendChild(renderer.domElement);
  const labels = document.createElement("div"); labels.className = "labels3d"; root.appendChild(labels);
  const hint = document.createElement("div"); hint.className = "hint3d"; hint.textContent = "drag to rotate · scroll to zoom · click a tower to go inside"; root.appendChild(hint);

  const clock = new THREE.Clock();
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
  const renderPass = new RenderPass(scene, camera);
  composer.addPass(renderPass);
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
      state.replay ? "REPLAY" : state.demo ? "PRACTICE" : "LIVE MARKET",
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
    const mats = [];
    const winMat = (seed, cols, rows, glass) => remember(mats, new THREE.MeshStandardMaterial({
      color: glass ? "#2a3fb5" : "#1f1a7a", roughness: glass ? 0.25 : 0.6, metalness: glass ? 0.6 : 0.2,
      emissive: "#e9efff", emissiveMap: windowTexture(b.id + seed, cols, rows, lit), emissiveIntensity: 1.25,
    }));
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
    if (String(b.strategy).startsWith("credit_spread")) {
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
    plate.position.set(0, 7.5, (String(b.strategy).startsWith("credit_spread") ? 5 : b.strategy === "scalp_0dte" ? 4 : 4.5) + 0.05);
    g.add(plate);
    // light beam + halo rings
    const beamH = 110;
    const beamOpacity = st === "idle" ? 0.25 : 0.85;
    const beamGeo = new THREE.CylinderGeometry(0.9, 1.3, beamH, 16, 1, true); beamGeo.translate(0, beamH / 2, 0);
    const beam = new THREE.Mesh(beamGeo,
      new THREE.MeshBasicMaterial({ color: beamColor, transparent: true, opacity: beamOpacity, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
    beam.position.y = top; g.add(beam);
    const coreGeo = new THREE.CylinderGeometry(0.3, 0.4, beamH, 8, 1, true); coreGeo.translate(0, beamH / 2, 0);
    const core = new THREE.Mesh(coreGeo, glowMat("#ffffff", st === "idle" ? 0.1 : 0.45));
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
    el.onclick = () => enterRoom(b.id);
    return { id: b.id, group: g, top, beam, core, rings, plate, label: el, st, mats, beamColor, under, pulse: st === "scan" || st === "err", lift: i % 2 ? 30 : 16 };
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
    const happened = [];
    for (const b of state.bots) {
      const p = prev.get(b.id);
      if (p) {
        if (b.last_trade && b.last_trade.id !== p.lastId) happened.push(["close", b.id, b.last_trade.pnl]);
        else if (b.position && !p.hadPos) happened.push(["open", b.id]);
      }
      prev.set(b.id, { lastId: b.last_trade?.id, hadPos: !!b.position });
    }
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
    for (const [kind, id, pnl] of happened) { const tw = towers.get(id)?.t; if (tw) (kind === "close" ? onClose(tw, pnl) : onOpen(tw)); room.event(kind, id, pnl); }
    room.update(state);
    activity = state.market_open ? 0.45 + 0.75 * state.bots.filter((b) => b.position || b.status === "Scanning").length / Math.max(1, n) : 0.3;
    botMood = state.bots.map((b) => statusOf(b));
    updateTicker(state);
    // treasury
    const dc = state.day_pnl > 0 ? "up" : state.day_pnl < 0 ? "down" : "";
    treLabel.innerHTML = `<div class="n">TREASURY · ${state.trades} trades</div><div class="big ${state.total_pnl > 0 ? "up" : state.total_pnl < 0 ? "down" : ""}">${money(state.total_pnl)}</div>
      <div class="st">account $${Math.round(state.equity).toLocaleString()} · <span class="${dc}">today ${money(state.day_pnl)}</span></div>`;
    orb.material.color.set(state.day_pnl > 0 ? "#c8ffe0" : state.day_pnl < 0 ? "#ffd0de" : "#ffffff");
    skyMat.emissiveIntensity = state.market_open ? 0.55 : 0.25;
    updateBoards(state);
    if (Date.now() - lastChart > 4000) { lastChart = Date.now(); drawChart(state); }
  };

  // ---------- effects ----------
  const prev = new Map(), flash = new Map(), ignite = new Map(), fx = [];
  let domeFlash = null;
  const WHITE = new THREE.Color("#e9efff");
  const now = () => clock.getElapsedTime();
  function addFx(dur, upd, obj, el) { fx.push({ t0: now(), dur, upd, obj, el }); if (obj) scene.add(obj); if (el) labels.appendChild(el); }
  function worldTop(tw, extra = 0) { return new THREE.Vector3(0, tw.top + extra, 0).add(tw.group.position); }

  function shockwave(pos, color, maxR = 24, y = 0.4) {
    const m = new THREE.Mesh(new THREE.RingGeometry(0.8, 1.7, 72), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }));
    m.rotation.x = -Math.PI / 2; m.position.set(pos.x, y, pos.z);
    addFx(1.5, (e) => { m.scale.setScalar(1 + e * maxR); m.material.opacity = 0.95 * (1 - e) ** 1.5; }, m);
  }
  function burst(pos, win) {
    const N = win ? 260 : 150, geo = new THREE.BufferGeometry(), P = new Float32Array(N * 3), C = new Float32Array(N * 3), V = [];
    const palette = (win ? ["#39ff88", "#b6ff6b", "#ffe066", "#3ad7ff", "#ffffff"] : ["#ff2d55", "#ff6a3d", "#ff9e7a"]).map((c) => new THREE.Color(c));
    for (let i = 0; i < N; i++) {
      P.set([pos.x, pos.y, pos.z], i * 3);
      const c = palette[i % palette.length]; C.set([c.r, c.g, c.b], i * 3);
      const th = Math.random() * Math.PI * 2, ph = Math.acos(2 * Math.random() - 1), sp = win ? 14 + Math.random() * 16 : 6 + Math.random() * 10;
      V.push(new THREE.Vector3(Math.sin(ph) * Math.cos(th) * sp, Math.cos(ph) * sp * (win ? 1 : 0.4) + (win ? 4 : -2), Math.sin(ph) * Math.sin(th) * sp));
    }
    geo.setAttribute("position", new THREE.BufferAttribute(P, 3)); geo.setAttribute("color", new THREE.BufferAttribute(C, 3));
    const mat = new THREE.PointsMaterial({ size: win ? 1.3 : 1.0, vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false });
    const pts = new THREE.Points(geo, mat);
    let last = 0;
    addFx(win ? 2.4 : 1.8, (e, el) => {
      const dt = el - last; last = el;
      for (let i = 0; i < N; i++) { const v = V[i]; v.y -= (win ? 9 : 22) * dt; v.multiplyScalar(1 - 0.9 * dt); P[i * 3] += v.x * dt; P[i * 3 + 1] += v.y * dt; P[i * 3 + 2] += v.z * dt; }
      geo.attributes.position.needsUpdate = true; mat.opacity = 1 - e * e;
    }, pts);
  }
  function popText(tw, text, win) {
    const el = document.createElement("div"); el.className = "pop " + (win ? "win" : "lose"); el.textContent = text;
    const base = worldTop(tw, -tw.top * 0.45);
    addFx(2.8, (e) => { place(el, base.clone().setY(base.y + e * 14)); el.style.zIndex = "3000"; el.style.opacity = String(e < 0.75 ? 1 : 1 - (e - 0.75) / 0.25); }, null, el);
  }
  function onClose(tw, pnl) {
    const win = pnl >= 0, color = new THREE.Color(win ? "#39ff88" : "#ff2d55");
    flash.set(tw.id, { color, t0: now() });
    domeFlash = { color, t0: now() };
    shockwave(tw.group.position, color, 26);
    burst(worldTop(tw, win ? 34 : 6), win);
    popText(tw, (win ? "+" : "-") + "$" + Math.abs(pnl).toLocaleString(undefined, { maximumFractionDigits: 0 }), win);
    sendTruck(tw, win);
  }
  function onOpen(tw) {
    ignite.set(tw.id, now());
    shockwave(worldTop(tw, 0.5), tw.beamColor, 9, tw.top + 0.5);
  }
  function animateFx(t) {
    for (let i = fx.length - 1; i >= 0; i--) {
      const f = fx[i], el = t - f.t0, e = el / f.dur;
      if (e >= 1) { if (f.obj) { scene.remove(f.obj); dispose(f.obj); } f.el?.remove(); fx.splice(i, 1); continue; }
      f.upd(e, el);
    }
    for (const { t: tw } of towers.values()) {
      const fl = flash.get(tw.id);
      if (fl) {
        const e = (t - fl.t0) / 2.6;
        if (e >= 1) { flash.delete(tw.id); tw.mats.forEach((m) => { m.emissive.copy(WHITE); m.emissiveIntensity = 1.25; }); tw.beam.material.color.copy(tw.beamColor); }
        else {
          const k = (0.5 + 0.5 * Math.cos(e * Math.PI * 2 * 2.5)) * (1 - e);
          tw.mats.forEach((m) => { m.emissive.copy(WHITE).lerp(fl.color, 0.9); m.emissiveIntensity = 1.3 + 3 * k; });
          tw.beam.material.color.copy(fl.color); tw.beam.material.opacity = 0.6 + 0.4 * k;
          tw.under.material.color.copy(fl.color); tw.under.material.opacity = 0.25 + 0.5 * k;
        }
      }
      const ig = ignite.get(tw.id);
      if (ig !== undefined) {
        const e = Math.min(1, (t - ig) / 0.9);
        tw.beam.scale.y = tw.core.scale.y = 0.02 + 0.98 * (1 - (1 - e) ** 3);
        if (e >= 1) ignite.delete(tw.id);
      }
    }
    if (domeFlash) {
      const e = (t - domeFlash.t0) / 2.2;
      if (e >= 1) { domeMat.emissive.set("#ffd9a0"); domeMat.emissiveIntensity = 0.4; domeFlash = null; }
      else { domeMat.emissive.copy(domeFlash.color); domeMat.emissiveIntensity = 0.4 + 1.6 * (0.5 + 0.5 * Math.cos(e * Math.PI * 5)) * (1 - e); }
    }
  }

  // drones circling the city, with light trails
  const drones = [], dr = rng("drones");
  for (let k = 0; k < 9; k++) {
    const color = ["#3ad7ff", "#ff3d7f", "#ffe066", "#39ff88"][k % 4];
    const body = new THREE.Mesh(new THREE.SphereGeometry(0.7, 10, 8), glowMat(color));
    const TL = 28, tp = new Float32Array(TL * 3), tgeo = new THREE.BufferGeometry(); tgeo.setAttribute("position", new THREE.BufferAttribute(tp, 3));
    const trail = new THREE.Line(tgeo, new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending, toneMapped: false }));
    scene.add(body, trail);
    drones.push({ body, tp, tgeo, TL, r: 45 + dr() * 55, h: 28 + dr() * 40, sp: (0.12 + dr() * 0.2) * (k % 2 ? 1 : -1), ph: dr() * 6.3, bob: dr() * 6, init: false });
  }
  function animateDrones(t) {
    for (const d of drones) {
      const a = d.ph + t * d.sp, x = PC.x + Math.cos(a) * d.r, z = PC.z + Math.sin(a) * d.r * 0.8, y = d.h + Math.sin(t * 0.7 + d.bob) * 4;
      d.body.position.set(x, y, z);
      if (!d.init) { for (let i = 0; i < d.TL; i++) d.tp.set([x, y, z], i * 3); d.init = true; }
      d.tp.copyWithin(3, 0, (d.TL - 1) * 3); d.tp.set([x, y, z], 0); d.tgeo.attributes.position.needsUpdate = true;
    }
  }

  // ---------- traffic: ring road, elevated train, distant highway, money trucks ----------
  let activity = 0.5, botMood = [];
  const ROAD_R = 95;
  { const road = new THREE.Mesh(new THREE.RingGeometry(ROAD_R - 4, ROAD_R + 4, 160), new THREE.MeshStandardMaterial({ color: "#151150", roughness: 0.9 }));
    road.rotation.x = -Math.PI / 2; road.position.set(PC.x, 0.04, PC.z); scene.add(road);
    for (const r of [ROAD_R - 4, ROAD_R + 4]) { const e = new THREE.Mesh(new THREE.RingGeometry(r - 0.15, r + 0.15, 160), glowMat("#5d6cff", 0.8)); e.rotation.x = -Math.PI / 2; e.position.set(PC.x, 0.07, PC.z); scene.add(e); }
    const dash = new THREE.InstancedMesh(new THREE.PlaneGeometry(0.35, 2.4), glowMat("#ffe9a8", 0.75), 90);
    for (let k = 0; k < 90; k++) { const a = (k / 90) * Math.PI * 2; m4.compose(new THREE.Vector3(PC.x + Math.cos(a) * ROAD_R, 0.08, PC.z + Math.sin(a) * ROAD_R), new THREE.Quaternion().setFromEuler(new THREE.Euler(-Math.PI / 2, 0, -a, "YXZ")), new THREE.Vector3(1, 1, 1)); dash.setMatrixAt(k, m4); }
    scene.add(dash); }
  function makeCar(color, truck) {
    const g = new THREE.Group();
    const L = truck ? 5.2 : 3.6, W = truck ? 2.2 : 1.8;
    const body = new THREE.Mesh(new THREE.BoxGeometry(L, truck ? 1.6 : 0.8, W), new THREE.MeshStandardMaterial({ color, metalness: 0.6, roughness: 0.3, emissive: color, emissiveIntensity: 0.35 }));
    body.position.y = truck ? 1.2 : 0.7; g.add(body);
    if (!truck) { const cab = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.6, 1.5), new THREE.MeshStandardMaterial({ color: "#0c0b2a", metalness: 0.8, roughness: 0.2 })); cab.position.set(-0.2, 1.35, 0); g.add(cab); }
    for (const z of [-W / 2 + 0.35, W / 2 - 0.35]) {
      const hl = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.22, 0.4), glowMat("#ffffff")); hl.position.set(L / 2, 0.75, z); g.add(hl);
      const tl = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.2, 0.4), glowMat("#ff2848")); tl.position.set(-L / 2, 0.75, z); g.add(tl);
    }
    const under = new THREE.Mesh(new THREE.PlaneGeometry(L + 1, W + 0.6), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.45, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
    under.rotation.x = -Math.PI / 2; under.position.y = 0.1; g.add(under);
    g.scale.setScalar(1.5); scene.add(g); return { g, body, under };
  }
  const cars = [], cr = rng("cars");
  for (let k = 0; k < 22; k++) {
    const lane = k % 2, c = makeCar("#3ad7ff");
    cars.push({ ...c, lane, r: ROAD_R + (lane ? 2.2 : -2.2), dir: lane ? 1 : -1, a: cr() * Math.PI * 2, sp: 0.6 + cr() * 0.5, bot: k % 5 });
  }
  function animateCars(dt) {
    for (const c of cars) {
      const st = botMood[c.bot % Math.max(1, botMood.length)] || "idle";
      const want = BEAM[st];
      if (c.col !== want) { c.col = want; c.body.material.color.set(want); c.body.material.emissive.set(want); c.under.material.color.set(want); }
      const boost = st === "win" || st === "lose" ? 1.5 : st === "scan" ? 1.1 : 0.55;
      c.a += (c.dir * c.sp * activity * boost * 14 * dt) / c.r;
      const x = PC.x + Math.cos(c.a) * c.r, z = PC.z + Math.sin(c.a) * c.r;
      c.g.position.set(x, 0, z); c.g.rotation.y = -c.a - (c.dir > 0 ? Math.PI / 2 : -Math.PI / 2);
    }
  }
  // elevated train loop on pillars
  const TR_R = 88, TR_Y = 20;
  { const railMat = glowMat("#9fb6ff");
    for (const dr of [-1, 1]) { const rl = new THREE.Mesh(new THREE.TorusGeometry(TR_R + dr * 0.9, 0.18, 6, 200), railMat); rl.rotation.x = Math.PI / 2; rl.position.set(PC.x, TR_Y, PC.z); scene.add(rl); }
    const bed = new THREE.Mesh(new THREE.RingGeometry(TR_R - 1.6, TR_R + 1.6, 200), new THREE.MeshStandardMaterial({ color: "#2a2496", side: THREE.DoubleSide, roughness: 0.6 }));
    bed.rotation.x = -Math.PI / 2; bed.position.set(PC.x, TR_Y - 0.3, PC.z); scene.add(bed);
    const pil = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.6, 0.8, TR_Y, 8), postMat, 24);
    for (let k = 0; k < 24; k++) { const a = (k / 24) * Math.PI * 2; m4.makeTranslation(PC.x + Math.cos(a) * TR_R, TR_Y / 2 - 0.3, PC.z + Math.sin(a) * TR_R); pil.setMatrixAt(k, m4); }
    scene.add(pil); }
  const trainTex = windowTexture("train", 14, 2, 0.95);
  const trains = [0, Math.PI].map((a0, ti) => {
    const color = ti ? "#ff5ca8" : "#4de1ff";
    const carMat = new THREE.MeshStandardMaterial({ color: "#1d1a6e", metalness: 0.5, roughness: 0.3, emissive: "#ffffff", emissiveMap: trainTex, emissiveIntensity: 1.6 });
    const stripe = glowMat(color);
    const cs = [];
    for (let k = 0; k < 5; k++) {
      const g = new THREE.Group();
      const body = new THREE.Mesh(new THREE.BoxGeometry(8.5, 2.6, 2.6), [carMat, carMat, new THREE.MeshStandardMaterial({ color: "#2b2799" }), carMat, carMat, carMat]);
      body.position.y = 1.4; g.add(body);
      const st = new THREE.Mesh(new THREE.BoxGeometry(8.6, 0.25, 2.7), stripe); st.position.y = 0.35; g.add(st);
      if (k === 0) { const nose = new THREE.Mesh(new THREE.SphereGeometry(0.45, 10, 8), glowMat("#ffffff")); nose.position.set(4.3, 1.2, 0); g.add(nose); }
      scene.add(g); cs.push(g);
    }
    return { a: a0, cars: cs, dir: ti ? -1 : 1 };
  });
  function animateTrains(dt) {
    for (const tr of trains) {
      tr.a += tr.dir * (0.05 + 0.09 * activity) * dt;
      tr.cars.forEach((g, k) => {
        const a = tr.a - tr.dir * k * (9 / TR_R);
        g.position.set(PC.x + Math.cos(a) * TR_R, TR_Y, PC.z + Math.sin(a) * TR_R);
        g.rotation.y = -a - (tr.dir > 0 ? Math.PI / 2 : -Math.PI / 2);
      });
    }
  }
  // distant highway: streams of headlights and taillights around the skyline
  const HW = (() => {
    const N = 420, R = 240, geo = new THREE.BufferGeometry(), P = new Float32Array(N * 3), C = new Float32Array(N * 3), A = [];
    const w = new THREE.Color("#fff3d6"), r = new THREE.Color("#ff3048"), hr = rng("hw");
    for (let i = 0; i < N; i++) { const out = i % 2; A.push({ a: hr() * Math.PI * 2, r: R + (out ? 3 : -3), d: out ? 1 : -1, s: 0.8 + hr() * 0.6 }); const c = out ? w : r; C.set([c.r, c.g, c.b], i * 3); }
    geo.setAttribute("position", new THREE.BufferAttribute(P, 3)); geo.setAttribute("color", new THREE.BufferAttribute(C, 3));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({ size: 2.2, vertexColors: true, transparent: true, opacity: 0.95, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false, fog: false }));
    scene.add(pts);
    const lane = new THREE.Mesh(new THREE.RingGeometry(R - 6, R + 6, 200), new THREE.MeshStandardMaterial({ color: "#100c40", roughness: 1 }));
    lane.rotation.x = -Math.PI / 2; lane.position.set(PC.x, -5.9, PC.z); scene.add(lane);
    return (dt) => { for (let i = 0; i < N; i++) { const o = A[i]; o.a += o.d * o.s * (0.03 + 0.05 * activity) * dt; P.set([PC.x + Math.cos(o.a) * o.r * 1.15, -4.8, PC.z + Math.sin(o.a) * o.r], i * 3); } geo.attributes.position.needsUpdate = true; };
  })();
  // money trucks: a win drives from the tower to the Treasury, a loss from the Treasury to the tower
  const trucks = [];
  function sendTruck(tw, win) {
    const c = makeCar(win ? "#ffd84a" : "#ff2d55", true);
    const from = tw.group.position.clone().setY(0), to = new THREE.Vector3(TRE.x, 0, TRE.z);
    const d = to.clone().sub(from); const len = d.length(); d.normalize();
    const a = from.clone().addScaledVector(d, 14), b = to.clone().addScaledVector(d, -27);
    trucks.push({ ...c, p0: win ? a : b, p1: win ? b : a, t0: clock.getElapsedTime(), dur: 4.5 });
  }
  function animateTrucks(t) {
    for (let i = trucks.length - 1; i >= 0; i--) {
      const k = trucks[i], e = (t - k.t0) / k.dur;
      if (e >= 1) { scene.remove(k.g); dispose(k.g); trucks.splice(i, 1); continue; }
      const s = e < 0.5 ? 2 * e * e : 1 - (-2 * e + 2) ** 2 / 2;
      k.g.position.lerpVectors(k.p0, k.p1, s);
      const d = k.p1.clone().sub(k.p0); k.g.rotation.y = Math.atan2(-d.z, d.x);
      k.g.scale.setScalar(e < 0.08 ? e / 0.08 : e > 0.92 ? (1 - e) / 0.08 : 1);
    }
  }

  // ---------- trading rooms (inside each tower) ----------
  const room = createRoom({ renderer, host: root });
  function enterRoom(id) { room.open(id); room.resize(root.clientWidth, root.clientHeight); controls.enabled = false; bloom.strength = 0.45; bloom.threshold = 0.92; renderPass.scene = room.scene; renderPass.camera = room.camera; }
  room.onclose = () => { controls.enabled = true; bloom.strength = 0.6; bloom.threshold = 0.8; renderPass.scene = scene; renderPass.camera = camera; };
  room.oncard = (id) => focusCard(id);

  // live trade ticker along the bottom of the city
  const ticker = document.createElement("div"); ticker.className = "ticker3d"; root.appendChild(ticker);
  let lastEv = "";
  function updateTicker(state) {
    const evs = (state.events || []).filter((e) => /OPEN|CLOSE/.test(e.msg)).slice(0, 6);
    const key = evs.map((e) => e.ts + e.msg).join("|");
    if (key === lastEv) return;
    const fresh = lastEv !== "" ;
    lastEv = key;
    ticker.innerHTML = evs.map((e, i) => {
      const m = e.msg.match(/^(OPEN|CLOSE)\s+(.*?)(?:\. Why:.*)?$/);
      const cls = e.level === "win" ? "win" : e.level === "loss" ? "lose" : "open";
      return `<span class="tk ${cls} ${fresh && i === 0 ? "new" : ""}"><b>${esc(e.bot)}</b> ${esc(m ? m[1] + " " + m[2] : e.msg)}</span>`;
    }).join("") || `<span class="tk">Waiting for the first trade…</span>`;
  }

  // click to focus
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
  let downAt = null;
  renderer.domElement.addEventListener("pointerdown", (e) => (downAt = [e.clientX, e.clientY]));
  renderer.domElement.addEventListener("pointerup", (e) => {
    if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 5) return;
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    if (room.active) { ray.setFromCamera(mouse, room.camera); room.click(ray); return; }
    ray.setFromCamera(mouse, camera);
    const hits = ray.intersectObjects([chartWall, ...[...towers.values()].map((v) => v.t.group)], true);
    const h = hits.find((x) => x.object.userData.bot || x.object.userData.click);
    if (h?.object.userData.bot) enterRoom(h.object.userData.bot); else h?.object.userData.click?.();
  });

  function resize() {
    const w = root.clientWidth, h = root.clientHeight;
    renderer.setSize(w, h, false); composer.setSize(w, h);
    camera.aspect = w / h; camera.updateProjectionMatrix();
    room.resize(w, h);
  }
  new ResizeObserver(resize).observe(root); resize();

  const v = new THREE.Vector3();
  let place = () => {};
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let lastT = 0;
  renderer.setAnimationLoop(() => {
    const t = clock.getElapsedTime(), dt = Math.min(0.1, t - lastT); lastT = t;
    if (room.active) { room.tick(reduce); composer.render(); return; }
    if (!userMoved && !reduce) {
      // gentle sway around the front view
      const a = Math.sin(t * 0.08) * 0.32, d = Math.hypot(HOME.x, HOME.z);
      camera.position.set(Math.sin(a) * d, HOME.y, Math.cos(a) * d + controls.target.z * 0);
    }
    controls.update();
    orbRing.rotation.z = t * 0.6; orbRing2.rotation.y = t * 0.4; orbRing2.rotation.x = Math.PI / 2 + Math.sin(t * 0.5) * 0.3;
    orb.scale.setScalar(1 + Math.sin(t * 2) * 0.06);
    for (const p of pulses) { const f = ((t * 0.35 + p.off) % 1); p.s.position.lerpVectors(p.a, p.b, f); }
    animateFx(t);
    if (!reduce) { animateDrones(t); animateCars(dt); animateTrains(dt); HW(dt); }
    animateTrucks(t);
    for (const { t: tw } of towers.values()) {
      if (flash.has(tw.id)) continue;
      const pulse = tw.pulse && !reduce ? 0.55 + 0.45 * Math.sin(t * 5) : 1;
      tw.beam.material.opacity = (tw.st === "idle" ? 0.25 : 0.85) * pulse;
    }
    const w = root.clientWidth, h = root.clientHeight;
    place = (el, pos) => {
      v.copy(pos).project(camera);
      const vis = v.z < 1 && Math.abs(v.x) < 1.15 && Math.abs(v.y) < 1.15;
      el.style.display = vis ? "" : "none";
      if (vis) { el.style.zIndex = String(1000 - Math.round(v.z * 1000)); el.style.transform = `translate(-50%,-100%) translate(${((v.x + 1) / 2) * w}px,${Math.max(((1 - v.y) / 2) * h, 70)}px)`; }
    };
    for (const { t: tw } of towers.values()) {
      tw.rings.forEach((r, k) => { r.position.y = tw.top + 2 + k * 2.5 + Math.sin(t * 1.5 + k) * 0.8; r.scale.setScalar(1 + Math.sin(t * 2 + k) * 0.08); });
      place(tw.label, new THREE.Vector3(0, tw.top + tw.lift, 0).add(tw.group.position));
    }
    place(treLabel, new THREE.Vector3(TRE.x + 34, 16, TRE.z + 4));
    composer.render();
  });

  if (window.__lastState) window.renderCity(window.__lastState);
}

function showProblem(msg) {
  if (!root) return;
  root.classList.add("three");
  root.innerHTML = `<div class="nogl"><b>The 3D city couldn't start.</b><br>${esc(msg)}<br><br>Try updating your graphics driver, or make sure hardware acceleration is on. The bots keep trading normally.</div>`;
}
if (root) {
  if (!webglOk) showProblem("This computer's graphics (WebGL) aren't available to the app.");
  else { try { start(); } catch (e) { console.error(e); showProblem(String(e && e.message || e)); } }
}
