// Trading room: click a tower in Bot City to step inside and watch that bot work.
//   big centre screen  = the chart it trades (price, its EMAs, VWAP, entry line) and the live P&L
//   left screen        = the scanner: what it's looking for, each entry check (✓/✗) and its own log
//   right screen       = what it has earned and its last trades
//   the robot          = types while scanning, leans in while in a trade, sleeps when the market is closed,
//                        celebrates a win and slumps after a loss
// Click a screen to zoom in on it, drag to look around, Esc or "Back to city" to leave.
import * as THREE from "three";
import { OrbitControls } from "./vendor/jsm/controls/OrbitControls.js";
import { decorate } from "./room_decor.js";

const NEON = { green: "#39ff88", pink: "#ff3d7f", cyan: "#3ad7ff", amber: "#ffb347", dim: "#7f8cff", red: "#ff4d5e", gold: "#ffd84a" };
const ACCENTS = ["#7ad7ff", "#b79cff", "#ffd166", "#7dffb2", "#ff9ad5", "#9be7ff", "#ffb38a"];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const money = (n, d = 0) => (n < 0 ? "-" : n > 0 ? "+" : "") + "$" + Math.abs(n || 0).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
function hash(s) { let h = 7; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }
function rng(seed) { let s = hash(seed); return () => ((s = (s * 1103515245 + 12345) >>> 0) / 4294967296); }
const FONT = "Inter, Segoe UI, Arial, sans-serif";
const MONO = "Consolas, 'Cascadia Mono', Menlo, monospace";

function moodOf(b) {
  if (!b) return "sleep";
  if (b.position) return b.position.unrealized >= 0 ? "win" : "lose";
  if (b.status === "Scanning") return "scan";
  if (b.status === "Error") return "err";
  if (b.status === "Cooling down") return "cool";
  return "sleep";
}
const MOOD_COLOR = { win: NEON.green, lose: NEON.pink, scan: NEON.cyan, cool: NEON.amber, err: NEON.red, sleep: NEON.dim };
const MOOD_TEXT = { win: "in a winning trade", lose: "in a losing trade", scan: "scanning for a setup", cool: "cooling down", err: "has a problem", sleep: "resting" };

function canvasTex(w, h) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return { c, g: c.getContext("2d"), t };
}
function fit(g, text, maxW) {
  let s = String(text);
  if (g.measureText(s).width <= maxW) return s;
  while (s.length > 1 && g.measureText(s + "…").width > maxW) s = s.slice(0, -1);
  return s + "…";
}
function windowsTex(seed, cols, rows, density) {
  const r = rng(seed), cw = 16, ch = 18, { c, g, t } = canvasTex(cols * cw, rows * ch);
  g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height);
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (r() > density) continue;
    g.fillStyle = r() < 0.3 ? "#7fe9ff" : "#ffd98a"; g.fillRect(x * cw + 4, y * ch + 4, cw - 8, ch - 8);
  }
  return t;
}
// a cylinder stretched between two points (arms and legs)
const UP = new THREE.Vector3(0, 1, 0);
function limb(mesh, a, b) {
  const d = b.clone().sub(a), len = d.length();
  mesh.position.copy(a).addScaledVector(d, 0.5);
  mesh.scale.set(1, len, 1);
  mesh.quaternion.setFromUnitVectors(UP, d.normalize());
}

export function createRoom({ renderer, host }) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#120c4a");
  scene.fog = new THREE.Fog("#120c4a", 9, 40);
  const camera = new THREE.PerspectiveCamera(50, 2, 0.05, 200);
  const VIEW = { pos: new THREE.Vector3(1.35, 2.2, 1.95), target: new THREE.Vector3(-0.08, 1.22, -0.42) };
  camera.position.copy(VIEW.pos);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(VIEW.target); controls.enableDamping = true; controls.dampingFactor = 0.08;
  controls.minDistance = 0.8; controls.maxDistance = 6.5; controls.maxPolarAngle = Math.PI * 0.53;
  controls.enabled = false;

  const glow = (c, k = 1) => new THREE.MeshBasicMaterial({ color: new THREE.Color(c).multiplyScalar(k), toneMapped: false });
  scene.add(new THREE.HemisphereLight("#9a95ff", "#1b1458", 1.25));
  const key = new THREE.DirectionalLight("#c7ccff", 0.9); key.position.set(3, 5, 4); scene.add(key);
  const screenLight = new THREE.PointLight("#7fb8ff", 6, 4, 1.6); screenLight.position.set(0, 1.4, -0.1); scene.add(screenLight);
  const moodLight = new THREE.PointLight(NEON.cyan, 5, 6, 1.5); moodLight.position.set(-2, 2.6, 1.5); scene.add(moodLight);

  // ---------- room shell ----------
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(14, 12), new THREE.MeshStandardMaterial({ color: "#0d0a36", roughness: 0.35, metalness: 0.4 }));
  floor.rotation.x = -Math.PI / 2; floor.position.set(0.3, 0, 1.2); scene.add(floor);
  const grid = new THREE.GridHelper(14, 28, "#6d5cff", "#3b2fb8"); grid.position.set(0.3, 0.003, 1.2);
  grid.material.transparent = true; grid.material.opacity = 0.75; grid.material.toneMapped = false; scene.add(grid);
  const rug = new THREE.Mesh(new THREE.RingGeometry(0.95, 1.0, 64), glow(NEON.cyan, 1.6));
  rug.rotation.x = -Math.PI / 2; rug.position.set(0, 0.01, 0.95); scene.add(rug);
  const rugFill = new THREE.Mesh(new THREE.CircleGeometry(0.95, 64), new THREE.MeshBasicMaterial({ color: "#3a2fc2", transparent: true, opacity: 0.35, toneMapped: false }));
  rugFill.rotation.x = -Math.PI / 2; rugFill.position.set(0, 0.008, 0.95); scene.add(rugFill);

  const wallMat = new THREE.MeshStandardMaterial({ color: "#241c86", roughness: 0.85 });
  const BZ = -2.2, WX0 = -2.6, WX1 = 2.9, WY0 = 1.0, WY1 = 3.3, H = 3.9;
  const wallPiece = (w, h, x, y, z, ry = 0) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.12), wallMat); m.position.set(x, y, z); m.rotation.y = ry; scene.add(m); return m; };
  wallPiece(9, WY0, 0.3, WY0 / 2, BZ);                         // under the window
  wallPiece(9, H - WY1, 0.3, (H + WY1) / 2, BZ);               // above
  wallPiece(WX0 + 4.2, WY1 - WY0, (-4.2 + WX0) / 2, (WY0 + WY1) / 2, BZ);
  wallPiece(4.8 - WX1, WY1 - WY0, (WX1 + 4.8) / 2, (WY0 + WY1) / 2, BZ);
  const side = wallPiece(7, H, -3.2, H / 2, 1.2, Math.PI / 2);   // left wall
  side.material = new THREE.MeshStandardMaterial({ color: "#1d1672", roughness: 0.9 });
  // window frame + mullions
  const frameMat = glow("#a99bff", 1.3);
  const bar = (w, h, x, y) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.06), frameMat); m.position.set(x, y, BZ + 0.07); scene.add(m); };
  bar(WX1 - WX0 + 0.08, 0.04, (WX0 + WX1) / 2, WY0); bar(WX1 - WX0 + 0.08, 0.04, (WX0 + WX1) / 2, WY1);
  for (const x of [WX0, (WX0 * 2 + WX1) / 3, (WX0 + WX1 * 2) / 3, WX1]) bar(0.04, WY1 - WY0, x, (WY0 + WY1) / 2);
  // neon strips along the floor edges (colour follows the bot's mood)
  const stripMat = glow(NEON.cyan, 1.8);
  const strip1 = new THREE.Mesh(new THREE.BoxGeometry(9, 0.03, 0.03), stripMat); strip1.position.set(0.3, 0.02, BZ + 0.08); scene.add(strip1);
  const strip2 = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.03, 7), stripMat); strip2.position.set(-3.13, 0.02, 1.2); scene.add(strip2);
  const strip3 = new THREE.Mesh(new THREE.BoxGeometry(9, 0.03, 0.03), stripMat); strip3.position.set(0.3, H - 0.05, BZ + 0.08); scene.add(strip3);

  // outside: night sky, stars and a skyline that is busier when the market is open
  { const { c, g, t } = canvasTex(512, 256);
    const gr = g.createLinearGradient(0, 0, 0, 256); gr.addColorStop(0, "#0b0638"); gr.addColorStop(0.6, "#3b1d9c"); gr.addColorStop(1, "#7a3dd8");
    g.fillStyle = gr; g.fillRect(0, 0, c.width, c.height);
    const r = rng("stars"); for (let i = 0; i < 140; i++) { g.fillStyle = `rgba(255,255,255,${0.4 + r() * 0.6})`; const s = r() < 0.1 ? 2 : 1; g.fillRect(r() * 512, r() * 150, s, s); }
    const sky = new THREE.Mesh(new THREE.PlaneGeometry(70, 30), new THREE.MeshBasicMaterial({ map: t, toneMapped: false, fog: false }));
    sky.position.set(0, 9, -26); scene.add(sky); }
  const outMat = [];
  { const r = rng("outside");
    for (let i = 0; i < 26; i++) {
      const w = 1.4 + r() * 2.4, h = 3 + r() * 10, z = -11 - r() * 12, x = -16 + r() * 32;
      const m = new THREE.MeshStandardMaterial({ color: "#1b1460", emissive: "#ffffff", emissiveMap: windowsTex("o" + i, Math.round(w * 3), Math.round(h * 3), 0.35), emissiveIntensity: 0.9, roughness: 0.8 });
      outMat.push(m);
      const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, w), m); b.position.set(x, h / 2 - 0.5, z); scene.add(b);
    } }
  // something always moving outside: a sky train going past the window
  const skyTrain = new THREE.Group();
  { const carMat = new THREE.MeshStandardMaterial({ color: "#2b2a8f", emissive: "#ffffff", emissiveMap: windowsTex("train", 24, 2, 0.9), emissiveIntensity: 1.2 });
    for (let k = 0; k < 4; k++) { const c = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.45, 0.45), carMat); c.position.x = k * 2.35; skyTrain.add(c); }
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.12, 8, 6), glow("#ffffff", 2)); head.position.set(-1.15, 0, 0); skyTrain.add(head);
    skyTrain.position.set(-30, 4.2, -9); scene.add(skyTrain);
    const track = new THREE.Mesh(new THREE.BoxGeometry(60, 0.06, 0.3), glow("#7f6bff", 1.2)); track.position.set(0, 3.92, -9); scene.add(track); }

  // ---------- clock + neon name sign on the left wall ----------
  const clk = canvasTex(256, 256);
  const clock = new THREE.Mesh(new THREE.CircleGeometry(0.42, 48), new THREE.MeshBasicMaterial({ map: clk.t, transparent: true, toneMapped: false }));
  clock.position.set(-3.12, 2.75, -0.6); clock.rotation.y = Math.PI / 2; scene.add(clock);
  function drawClock(hhmm) {
    const { g } = clk; g.clearRect(0, 0, 256, 256);
    g.strokeStyle = "#6dffc0"; g.lineWidth = 9; g.shadowColor = "#6dffc0"; g.shadowBlur = 16;
    g.beginPath(); g.arc(128, 128, 112, 0, Math.PI * 2); g.stroke();
    for (let i = 0; i < 12; i++) { const a = (i / 12) * Math.PI * 2; g.fillStyle = "#c9ffe8"; g.beginPath(); g.arc(128 + Math.sin(a) * 92, 128 - Math.cos(a) * 92, i % 3 ? 4 : 7, 0, Math.PI * 2); g.fill(); }
    const [h, m] = (hhmm || "00:00").split(":").map(Number);
    const hand = (a, len, w) => { g.lineWidth = w; g.beginPath(); g.moveTo(128, 128); g.lineTo(128 + Math.sin(a) * len, 128 - Math.cos(a) * len); g.stroke(); };
    g.strokeStyle = "#ffffff"; hand(((h % 12) + m / 60) / 12 * Math.PI * 2, 56, 10); g.strokeStyle = "#6dffc0"; hand(m / 60 * Math.PI * 2, 84, 7);
    g.shadowBlur = 0; g.font = `700 22px ${FONT}`; g.fillStyle = "#c9ffe8"; g.textAlign = "center"; g.fillText("NEW YORK", 128, 182);
    clk.t.needsUpdate = true;
  }
  const sign = canvasTex(1024, 256);
  const signMesh = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 0.55), new THREE.MeshBasicMaterial({ map: sign.t, transparent: true, toneMapped: false }));
  signMesh.position.set(-3.12, 2.6, 1.3); signMesh.rotation.y = Math.PI / 2; scene.add(signMesh);
  function drawSign(name, color) {
    const { g } = sign; g.clearRect(0, 0, 1024, 256);
    g.font = `900 120px ${FONT}`; g.textAlign = "center"; g.textBaseline = "middle";
    g.shadowColor = color; g.shadowBlur = 30; g.fillStyle = color; g.fillText(fit(g, name.toUpperCase(), 980), 512, 128);
    g.shadowBlur = 0; g.fillStyle = "#ffffff"; g.globalAlpha = 0.85; g.fillText(fit(g, name.toUpperCase(), 980), 512, 128); g.globalAlpha = 1;
    sign.t.needsUpdate = true;
  }

  // ---------- desk ----------
  const deskMat = new THREE.MeshStandardMaterial({ color: "#2c2a9c", roughness: 0.4, metalness: 0.35 });
  const legMat = new THREE.MeshStandardMaterial({ color: "#3a3ad8", roughness: 0.4, metalness: 0.5, emissive: "#2430ff", emissiveIntensity: 0.25 });
  const desk = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.06, 0.95), deskMat); desk.position.set(0.15, 0.76, -0.2); scene.add(desk);
  const deskEdge = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.015, 0.015), glow("#7fd7ff", 1.6)); deskEdge.position.set(0.15, 0.76, 0.28); scene.add(deskEdge);
  for (const x of [-1.5, 1.8]) for (const z of [-0.6, 0.2]) { const l = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.74, 0.07), legMat); l.position.set(x, 0.37, z); scene.add(l); }
  // keyboard: keys light up as the bot types
  const kb = new THREE.Group(); kb.position.set(0.05, 0.795, 0.08); kb.rotation.x = -0.06; scene.add(kb);
  kb.add(new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.02, 0.2), new THREE.MeshStandardMaterial({ color: "#14123f", roughness: 0.5 })));
  const keyMats = [], keyGeo = new THREE.BoxGeometry(0.035, 0.012, 0.035);
  for (let row = 0; row < 4; row++) for (let col = 0; col < 14; col++) {
    const m = new THREE.MeshBasicMaterial({ color: new THREE.Color("#4a55ff"), toneMapped: false }); keyMats.push(m);
    const k = new THREE.Mesh(keyGeo, m); k.position.set(-0.27 + col * 0.0415, 0.014, -0.07 + row * 0.045); kb.add(k);
  }
  const mouse = new THREE.Mesh(new THREE.CapsuleGeometry(0.03, 0.04, 4, 8), new THREE.MeshStandardMaterial({ color: "#d9dcff", roughness: 0.3 }));
  mouse.rotation.x = Math.PI / 2; mouse.position.set(0.56, 0.8, 0.1); scene.add(mouse);
  // mug with steam, a plant and a desk lamp
  const mug = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.05, 0.12, 20), new THREE.MeshStandardMaterial({ color: "#ffe066", emissive: "#ffcc33", emissiveIntensity: 0.35 }));
  mug.position.set(0.9, 0.85, 0.2); scene.add(mug);
  const steam = [];
  for (let k = 0; k < 4; k++) { const s = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 6), new THREE.MeshBasicMaterial({ color: "#ffffff", transparent: true, opacity: 0.4, depthWrite: false })); scene.add(s); steam.push(s); }
  const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.06, 0.13, 16), new THREE.MeshStandardMaterial({ color: "#ff5c8a", emissive: "#ff3d7f", emissiveIntensity: 0.3 }));
  pot.position.set(-1.38, 0.855, 0.1); scene.add(pot);
  for (let k = 0; k < 6; k++) { const lf = new THREE.Mesh(new THREE.ConeGeometry(0.035, 0.22, 6), new THREE.MeshStandardMaterial({ color: "#39e6a0", emissive: "#1fbf7a", emissiveIntensity: 0.5 }));
    const a = (k / 6) * Math.PI * 2; lf.position.set(-1.38 + Math.cos(a) * 0.04, 1.0, 0.1 + Math.sin(a) * 0.04); lf.rotation.set(Math.sin(a) * 0.5, 0, -Math.cos(a) * 0.5); scene.add(lf); }

  // ---------- monitors ----------
  const screens = [];
  function monitor({ w, h, pos, ry, cw, ch, name }) {
    const g = new THREE.Group(); g.position.copy(pos); g.rotation.y = ry; scene.add(g);
    const bezel = new THREE.Mesh(new THREE.BoxGeometry(w + 0.06, h + 0.06, 0.04), new THREE.MeshStandardMaterial({ color: "#0b0a24", roughness: 0.3, metalness: 0.6 }));
    g.add(bezel);
    const rim = new THREE.Mesh(new THREE.BoxGeometry(w + 0.08, 0.012, 0.045), glow("#6e8bff", 1.4)); rim.position.y = -h / 2 - 0.035; g.add(rim);
    const tex = canvasTex(cw, ch);
    const scr = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: tex.t, color: new THREE.Color(0.86, 0.86, 0.86), toneMapped: false }));
    scr.position.z = 0.021; scr.userData.screen = name; g.add(scr);
    const stand = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.03, pos.y - 0.79 - h / 2 + 0.02, 10), legMat);
    stand.position.set(0, -h / 2 - (pos.y - 0.79 - h / 2) / 2, -0.04); g.add(stand);
    const foot = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.015, 0.18), legMat); foot.position.set(0, 0.79 - pos.y + 0.008, -0.04); g.add(foot);
    // where the camera goes when you click this screen
    const n = new THREE.Vector3(0, 0, 1).applyAxisAngle(UP, ry);
    const s = { name, group: g, mesh: scr, ...tex, w, h, n, center: pos.clone() };
    screens.push(s); return s;
  }
  const MAIN = monitor({ name: "chart", w: 1.62, h: 0.93, pos: new THREE.Vector3(0.15, 1.42, -0.5), ry: 0, cw: 1280, ch: 734 });
  const SCAN = monitor({ name: "scanner", w: 0.84, h: 0.66, pos: new THREE.Vector3(-1.12, 1.28, -0.28), ry: 0.6, cw: 860, ch: 676 });
  const STATS = monitor({ name: "stats", w: 0.8, h: 0.6, pos: new THREE.Vector3(1.42, 1.26, -0.26), ry: -0.6, cw: 860, ch: 646 });

  // ---------- decorations (shelves, trophies, rack, TV, plants, lamps...) ----------
  const decor = decorate(scene, { glow, legMat });
  screens.push(...decor.screens);

  // ---------- chair ----------
  const chair = new THREE.Group(); chair.position.set(0, 0, 0.95); scene.add(chair);
  const chairMat = new THREE.MeshStandardMaterial({ color: "#17143f", roughness: 0.6, metalness: 0.2 });
  const seat = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.08, 0.52), chairMat); seat.position.y = 0.5; chair.add(seat);
  const back = new THREE.Mesh(new THREE.BoxGeometry(0.54, 0.72, 0.07), chairMat); back.position.set(0, 0.92, 0.27); back.rotation.x = -0.08; chair.add(back);
  const backGlow = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.55, 0.012), glow(NEON.cyan, 1.8)); backGlow.position.set(0, 0.92, 0.31); backGlow.rotation.x = -0.08; chair.add(backGlow);
  const post = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 0.42, 10), legMat); post.position.y = 0.25; chair.add(post);
  for (let k = 0; k < 5; k++) { const a = (k / 5) * Math.PI * 2; const sp = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.03, 0.32), legMat);
    sp.position.set(Math.sin(a) * 0.15, 0.05, Math.cos(a) * 0.15); sp.rotation.y = a; chair.add(sp);
    const w = new THREE.Mesh(new THREE.SphereGeometry(0.035, 8, 6), glow("#8f9bff")); w.position.set(Math.sin(a) * 0.3, 0.035, Math.cos(a) * 0.3); chair.add(w); }

  // ---------- the robot (one per bot, colour from its name) ----------
  const bot = new THREE.Group(); bot.position.set(0, 0, 0.95); scene.add(bot);
  const shellMat = new THREE.MeshStandardMaterial({ color: "#7ad7ff", roughness: 0.28, metalness: 0.55 });
  const darkMat = new THREE.MeshStandardMaterial({ color: "#1a1840", roughness: 0.4, metalness: 0.6 });
  const jointMat = new THREE.MeshStandardMaterial({ color: "#e9ecff", roughness: 0.3, metalness: 0.4 });
  const torso = new THREE.Group(); torso.position.set(0, 0.56, 0.05); bot.add(torso);
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.2, 0.26, 6, 20), shellMat); body.position.y = 0.3; body.scale.set(1.05, 1, 0.85); torso.add(body);
  const belly = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.18, 0.08, 20), darkMat); belly.position.y = 0.08; torso.add(belly);
  const chest = canvasTex(128, 64);
  const chestScreen = new THREE.Mesh(new THREE.PlaneGeometry(0.17, 0.085), new THREE.MeshBasicMaterial({ map: chest.t, toneMapped: false }));
  chestScreen.position.set(0, 0.34, -0.175); chestScreen.rotation.y = Math.PI; torso.add(chestScreen);
  const backpack = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.24, 0.08), darkMat); backpack.position.set(0, 0.34, 0.19); torso.add(backpack);
  const packLights = [];
  for (let k = 0; k < 3; k++) { const m = glow(NEON.cyan, 1.6); const l = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.018, 0.01), m); l.position.set(0, 0.28 + k * 0.05, 0.235); torso.add(l); packLights.push(m); }
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.06, 0.08, 12), jointMat); neck.position.y = 0.56; torso.add(neck);
  const head = new THREE.Group(); head.position.y = 0.6; torso.add(head);
  const skull = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.32, 0.36), shellMat); skull.position.y = 0.16; head.add(skull);
  const brow = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.05, 0.38), darkMat); brow.position.y = 0.3; head.add(brow);
  const face = canvasTex(256, 160);
  const facePlate = new THREE.Mesh(new THREE.PlaneGeometry(0.36, 0.22), new THREE.MeshBasicMaterial({ map: face.t, toneMapped: false }));
  facePlate.position.set(0, 0.15, -0.182); facePlate.rotation.y = Math.PI; head.add(facePlate);
  const earMat = glow(NEON.cyan, 1.7);
  for (const s of [-1, 1]) {
    const ear = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.05, 20), darkMat); ear.rotation.z = Math.PI / 2; ear.position.set(s * 0.245, 0.15, 0); head.add(ear);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.055, 0.012, 8, 24), earMat); ring.rotation.y = Math.PI / 2; ring.position.set(s * 0.273, 0.15, 0); head.add(ring);
  }
  const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.16, 6), jointMat); ant.position.set(0.1, 0.4, 0.05); ant.rotation.z = -0.25; head.add(ant);
  const bulbMat = glow(NEON.cyan, 2); const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.03, 12, 8), bulbMat); bulb.position.set(0.12, 0.48, 0.05); head.add(bulb);
  // arms (shoulder -> elbow -> hand), re-solved every frame so the hands can type
  const limbGeo = new THREE.CylinderGeometry(0.045, 0.04, 1, 12);
  const arms = [-1, 1].map((s) => {
    const upper = new THREE.Mesh(limbGeo, shellMat), lower = new THREE.Mesh(limbGeo, shellMat);
    const elbow = new THREE.Mesh(new THREE.SphereGeometry(0.05, 12, 8), jointMat), hand = new THREE.Mesh(new THREE.SphereGeometry(0.055, 12, 8), jointMat);
    const shoulder = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8), jointMat);
    bot.add(upper, lower, elbow, hand, shoulder);
    return { s, upper, lower, elbow, hand, shoulder, h: new THREE.Vector3(), e: new THREE.Vector3() };
  });
  for (const s of [-1, 1]) {   // legs
    const thigh = new THREE.Mesh(limbGeo, shellMat), shin = new THREE.Mesh(limbGeo, shellMat);
    const hip = new THREE.Vector3(s * 0.11, 0.6, 0.05), knee = new THREE.Vector3(s * 0.13, 0.6, -0.32), foot = new THREE.Vector3(s * 0.14, 0.08, -0.36);
    limb(thigh, hip, knee); limb(shin, knee, foot); thigh.scale.x = thigh.scale.z = 1.25;
    const kneeJ = new THREE.Mesh(new THREE.SphereGeometry(0.06, 12, 8), jointMat); kneeJ.position.copy(knee);
    const boot = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.07, 0.2), darkMat); boot.position.set(foot.x, 0.04, foot.z - 0.04);
    bot.add(thigh, shin, kneeJ, boot);
  }
  // little "Zzz" and confetti
  const zTex = canvasTex(128, 128); zTex.g.font = `900 96px ${FONT}`; zTex.g.fillStyle = "#c9d2ff"; zTex.g.textAlign = "center"; zTex.g.fillText("z", 64, 100); zTex.t.needsUpdate = true;
  const zs = [0, 1, 2].map(() => { const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: zTex.t, transparent: true, depthWrite: false })); sp.scale.setScalar(0.12); scene.add(sp); return sp; });
  let confetti = null;

  // ---------- state ----------
  let cur = null, last = null, mood = "sleep", react = null, accent = "#7ad7ff";
  let tween = null, zoomed = null;
  const t0 = performance.now() / 1000;

  function setAccent(id) {
    accent = ACCENTS[hash(id) % ACCENTS.length];
    shellMat.color.set(accent);
  }
  function setMood(m) {
    mood = m;
    const c = new THREE.Color(MOOD_COLOR[m]);
    for (const mat of [stripMat, earMat, bulbMat, rug.material]) mat.color.copy(c).multiplyScalar(1.8);
    backGlow.material.color.copy(c).multiplyScalar(1.8);
    packLights.forEach((p) => p.color.copy(c).multiplyScalar(1.6));
    moodLight.color.copy(c);
    const lit = m === "sleep" ? 0.35 : 0.95;
    outMat.forEach((o) => (o.emissiveIntensity = lit));
  }

  // ---------- screens ----------
  function header(g, W, title, right, color) {
    g.fillStyle = "#070616"; g.fillRect(0, 0, W, 9999);
    g.fillStyle = "rgba(255,255,255,0.04)"; g.fillRect(0, 0, W, 70);
    g.font = `800 34px ${FONT}`; g.textAlign = "left"; g.textBaseline = "middle"; g.fillStyle = color; g.fillText(title, 26, 36);
    if (right) { g.textAlign = "right"; g.fillStyle = "#c9d2ff"; g.font = `700 28px ${FONT}`; g.fillText(right, W - 26, 36); }
  }
  function drawMain(b, state) {
    const { g, c, t } = MAIN, W = c.width, Hh = c.height;
    const r = b.room, ch = r?.chart || {}, close = ch.close || [];
    const time = (state.now || "").slice(11, 16);
    header(g, W, `${b.symbol} · 1-MIN · ${time}`, `${b.strategy_label}${state.market_open ? "" : " · MARKET CLOSED"}`, "#ffffff");
    const p = b.position;
    // big P&L top right of the chart area
    const top = 92, bottom = Hh - 104, left = 26, right = W - 150;
    g.strokeStyle = "rgba(130,140,255,0.16)"; g.lineWidth = 2;
    for (let i = 0; i <= 5; i++) { const y = top + ((bottom - top) * i) / 5; g.beginPath(); g.moveTo(left, y); g.lineTo(right, y); g.stroke(); }
    for (let i = 0; i <= 8; i++) { const x = left + ((right - left) * i) / 8; g.beginPath(); g.moveTo(x, top); g.lineTo(x, bottom); g.stroke(); }
    if (close.length > 1) {
      const all = [...close, ...(ch.ema_fast || []), ...(ch.ema_slow || []), ...(ch.vwap || [])];
      if (p?.underlying_at_entry) all.push(p.underlying_at_entry);
      let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * 0.08 || 0.5; lo -= pad; hi += pad;
      const n = close.length, X = (i) => left + (i / (n - 1)) * (right - left), Y = (v) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
      g.textAlign = "left"; g.font = `600 22px ${MONO}`; g.fillStyle = "#8a93d8";
      for (let i = 0; i <= 5; i++) { const v = hi - ((hi - lo) * i) / 5; g.fillText(v.toFixed(2), right + 12, top + ((bottom - top) * i) / 5); }
      const line = (arr, color, w, dash) => {
        if (!arr || arr.length < 2) return; const off = n - arr.length;
        g.setLineDash(dash || []); g.strokeStyle = color; g.lineWidth = w; g.beginPath();
        arr.forEach((v, i) => (i ? g.lineTo(X(i + off), Y(v)) : g.moveTo(X(i + off), Y(v)))); g.stroke(); g.setLineDash([]);
      };
      if (p?.underlying_at_entry) {
        const y = Y(p.underlying_at_entry), col = p.unrealized >= 0 ? NEON.green : NEON.pink;
        g.fillStyle = p.unrealized >= 0 ? "rgba(57,255,136,0.07)" : "rgba(255,61,127,0.08)";
        const yNow = Y(close[n - 1]); g.fillRect(left, Math.min(y, yNow), right - left, Math.abs(yNow - y));
        g.setLineDash([12, 8]); g.strokeStyle = col; g.lineWidth = 3; g.beginPath(); g.moveTo(left, y); g.lineTo(right, y); g.stroke(); g.setLineDash([]);
        g.font = `800 22px ${FONT}`; g.fillStyle = col; g.textAlign = "left"; g.fillText(`ENTRY ${p.underlying_at_entry.toFixed(2)}`, left + 8, y - 14);
      }
      line(ch.vwap, "#ffd84a", 3, [10, 8]);
      line(ch.ema_slow, "#ff8a3d", 3);
      line(ch.ema_fast, "#b48cff", 3);
      g.shadowColor = "#9fd8ff"; g.shadowBlur = 14; line(close, "#ffffff", 4); g.shadowBlur = 0;
      const lx = X(n - 1), ly = Y(close[n - 1]);
      g.fillStyle = "#ffffff"; g.beginPath(); g.arc(lx, ly, 8, 0, Math.PI * 2); g.fill();
      g.fillStyle = "#ffffff"; g.fillRect(right + 4, ly - 17, 126, 34); g.fillStyle = "#070616"; g.font = `800 22px ${MONO}`; g.fillText(close[n - 1].toFixed(2), right + 10, ly);
      // legend
      g.font = `700 22px ${FONT}`; let lxp = left + 6;
      for (const [txt, col] of [["PRICE", "#ffffff"], [`EMA${ch.fast}`, "#b48cff"], [`EMA${ch.slow}`, "#ff8a3d"], ["VWAP", "#ffd84a"]]) {
        g.fillStyle = col; g.fillRect(lxp, top + 10, 22, 6); g.fillText(txt, lxp + 30, top + 14); lxp += g.measureText(txt).width + 62;
      }
    } else {
      g.font = `700 34px ${FONT}`; g.fillStyle = "#9aa6ff"; g.textAlign = "center"; g.fillText("Chart starts when the market opens", W / 2, Hh / 2);
    }
    // big number: open trade P&L, or today's P&L
    const big = p ? p.unrealized : b.day_pnl, col = big > 0 ? NEON.green : big < 0 ? NEON.pink : "#c9d2ff";
    g.textAlign = "right"; g.font = `900 64px ${FONT}`; g.fillStyle = col; g.shadowColor = col; g.shadowBlur = 18;
    g.fillText(money(big, p ? 2 : 0), right - 12, top + 58); g.shadowBlur = 0;
    g.font = `700 22px ${FONT}`; g.fillStyle = "#c9d2ff"; g.fillText(p ? `OPEN TRADE ${p.return_pct > 0 ? "+" : ""}${p.return_pct}%` : "TODAY", right - 12, top + 104);
    // bottom bar: the trade it's in, or what it's doing
    g.fillStyle = "rgba(255,255,255,0.05)"; g.fillRect(0, Hh - 86, W, 86);
    g.textAlign = "left"; g.font = `800 30px ${FONT}`;
    if (p) {
      const dir = p.direction === "bull" ? "▲" : "▼";
      g.fillStyle = p.direction === "bull" ? NEON.green : NEON.pink; g.fillText(`${dir} ${p.qty}x`, 26, Hh - 54);
      g.fillStyle = "#ffffff"; g.fillText(fit(g, p.description, W - 520), 130, Hh - 54);
      g.textAlign = "right"; g.font = `700 26px ${MONO}`; g.fillStyle = "#c9d2ff"; g.fillText(`${p.entry.toFixed(2)} → ${p.mark.toFixed(2)}`, W - 26, Hh - 54);
      g.textAlign = "left"; g.font = `600 22px ${FONT}`; g.fillStyle = "#8a93d8"; g.fillText(fit(g, "why: " + (p.reason || ""), W - 52), 26, Hh - 22);
    } else {
      g.fillStyle = MOOD_COLOR[moodOf(b)]; g.fillText(fit(g, (b.status || "").toUpperCase(), W - 52), 26, Hh - 54);
      g.font = `600 22px ${FONT}`; g.fillStyle = "#8a93d8"; g.fillText(fit(g, b.last_action || "No trades yet this session", W - 52), 26, Hh - 22);
    }
    t.needsUpdate = true;
  }
  function drawScanner(b) {
    const { g, c, t } = SCAN, W = c.width, Hh = c.height;
    const sc = b.room?.scan || { checks: [] }, m = moodOf(b);
    const inTrade = !!b.position;
    header(g, W, inTrade ? "MANAGING TRADE" : "SIGNAL SCANNER", b.symbol, inTrade ? NEON.green : NEON.cyan);
    let y = 100;
    g.textAlign = "left"; g.font = `600 24px ${FONT}`; g.fillStyle = "#c9d2ff";
    if (inTrade) {
      g.fillText(fit(g, "Entered because: " + (b.position.reason || "-"), W - 52), 26, y); y += 40;
      g.fillStyle = "#8a93d8"; g.fillText("Watching its exits: profit target, stop, time stop, trend flip", 26, y); y += 30;
    } else {
      g.fillText(fit(g, "Looking for " + (sc.looking_for || "a setup"), W - 52), 26, y); y += 42;
      // readiness bar
      const ready = sc.ready || 0, side = sc.side === "bull" ? "CALL ▲" : sc.side === "bear" ? "PUT ▼" : "-";
      g.fillStyle = "rgba(255,255,255,0.08)"; g.fillRect(26, y - 16, W - 52, 34);
      const bc = ready >= 80 ? NEON.green : ready >= 50 ? NEON.amber : NEON.pink;
      g.fillStyle = bc; g.fillRect(26, y - 16, (W - 52) * ready / 100, 34);
      g.fillStyle = "#070616"; g.font = `900 22px ${FONT}`; g.fillText(`${ready}% READY · ${side} SETUP`, 36, y + 2); y += 44;
    }
    g.font = `600 24px ${MONO}`;
    for (const ck of (sc.checks || []).slice(0, 6)) {
      g.fillStyle = ck.ok ? NEON.green : "#ff6b9a"; g.fillText(ck.ok ? "✓" : "✗", 30, y);
      g.fillStyle = ck.ok ? "#e7ffef" : "#c9c4e8"; g.fillText(fit(g, ck.t, W - 100), 64, y); y += 34;
    }
    y += 8; g.fillStyle = "rgba(255,255,255,0.12)"; g.fillRect(26, y - 10, W - 52, 2); y += 22;
    g.font = `800 22px ${FONT}`; g.fillStyle = "#b8a6ff"; g.fillText("BOT LOG", 26, y); y += 34;
    g.font = `500 22px ${MONO}`;
    const KC = { open: NEON.cyan, win: NEON.green, loss: NEON.pink, scan: "#9aa6ff", status: "#ffd98a", info: "#c9d2ff" };
    for (const th of (b.room?.thoughts || [])) {
      if (y > Hh - 14) break;
      g.fillStyle = "#6f78c8"; g.fillText(th.ts, 26, y);
      g.fillStyle = KC[th.kind] || "#c9d2ff"; g.fillText(fit(g, th.msg, W - 130), 108, y); y += 30;
    }
    t.needsUpdate = true;
  }
  function drawStats(b) {
    const { g, c, t } = STATS, W = c.width, Hh = c.height;
    header(g, W, "EARNED · ALL-TIME", `${b.trades} trades`, NEON.gold);
    const tot = b.total_pnl, col = tot > 0 ? NEON.green : tot < 0 ? NEON.pink : "#ffffff";
    g.textAlign = "left"; g.font = `900 86px ${FONT}`; g.fillStyle = col; g.shadowColor = col; g.shadowBlur = 20; g.fillText(money(tot), 26, 150); g.shadowBlur = 0;
    g.font = `700 26px ${FONT}`; g.fillStyle = "#c9d2ff";
    g.fillText(`today ${money(b.day_pnl)} · ${b.wins} wins · ${b.win_rate ?? "–"}% win rate`, 26, 214);
    g.font = `800 22px ${FONT}`; g.fillStyle = "#b8a6ff"; g.fillText("LAST TRADES", 26, 270);
    let y = 310; g.font = `600 23px ${MONO}`;
    const rec = b.recent || [];
    if (!rec.length) { g.fillStyle = "#8a93d8"; g.fillText("none yet", 26, y); }
    for (const tr of rec) {
      g.fillStyle = "#6f78c8"; g.fillText((tr.closed_at || "").slice(11, 16), 26, y);
      g.fillStyle = tr.dir === "bull" ? NEON.green : NEON.pink; g.fillText(tr.dir === "bull" ? "▲" : "▼", 108, y);
      g.fillStyle = "#dfe3ff"; g.fillText(fit(g, `${tr.qty}x ${tr.desc.replace(/ exp .*/, "")}`, W - 330), 140, y);
      g.textAlign = "right"; g.fillStyle = tr.pnl >= 0 ? NEON.green : NEON.pink; g.fillText(money(tr.pnl), W - 26, y); g.textAlign = "left";
      g.font = `500 19px ${FONT}`; g.fillStyle = "#7d86c9"; g.fillText(fit(g, tr.reason || "", W - 180), 140, y + 26); g.font = `600 23px ${MONO}`;
      y += 62;
    }
    t.needsUpdate = true;
  }
  function drawFace(m, blink) {
    const { g } = face; g.fillStyle = "#06051a"; g.fillRect(0, 0, 256, 160);
    const col = MOOD_COLOR[m]; g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 12; g.lineCap = "round"; g.shadowColor = col; g.shadowBlur = 14;
    for (const x of [80, 176]) {
      g.beginPath();
      if (m === "sleep" || blink) { g.moveTo(x - 24, 76); g.lineTo(x + 24, 76); g.stroke(); }
      else if (m === "win") { g.arc(x, 90, 24, Math.PI * 1.1, Math.PI * 1.9); g.stroke(); }
      else if (m === "lose") { g.arc(x, 70, 20, Math.PI * 0.15, Math.PI * 0.85); g.stroke(); g.beginPath(); g.moveTo(x - 24, 40 + (x < 128 ? 12 : 0)); g.lineTo(x + 24, 40 + (x < 128 ? 0 : 12)); g.stroke(); }
      else { g.ellipse(x, 76, 18, 24, 0, 0, Math.PI * 2); g.fill(); }
    }
    g.shadowBlur = 0; face.t.needsUpdate = true;
  }
  function drawChest(m, b) {
    const { g } = chest; g.fillStyle = "#06051a"; g.fillRect(0, 0, 128, 64);
    g.fillStyle = MOOD_COLOR[m]; g.font = `900 30px ${FONT}`; g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(b?.position ? (b.position.return_pct > 0 ? "+" : "") + b.position.return_pct + "%" : m === "sleep" ? "zzz" : "···", 64, 34); chest.t.needsUpdate = true;
  }

  // ---------- HUD ----------
  const hud = document.createElement("div"); hud.className = "roomhud"; hud.hidden = true;
  hud.innerHTML = `<div class="rh-top"><button class="btn rh-back">◂ Back to city</button>
      <div class="rh-title"><b class="rh-name"></b><span class="rh-sub"></span></div>
      <div class="rh-nav"><button class="btn rh-prev" title="Previous bot">◂</button><button class="btn rh-next" title="Next bot">▸</button><button class="btn rh-card">Bot card ↓</button></div></div>
    <div class="rh-views"><button class="btn" data-v="desk">Desk</button><button class="btn" data-v="shelf">Trophy shelf</button><button class="btn" data-v="lounge">Lounge</button></div>
    <div class="rh-hint">drag to look around · scroll to zoom · click a screen to read it up close · Esc to leave</div>`;
  host.appendChild(hud);
  const api = { active: false, scene, camera, controls };

  function botList() { return window.__lastState?.bots || []; }
  function show(id) {
    const b = botList().find((x) => x.id === id); if (!b) return;
    cur = id; last = null; zoomed = null; react = null;
    setAccent(id);
    decor.setAccent(accent, b);
    drawSign(b.name, accent);
    update(window.__lastState, true);
    flyTo(VIEW, 0.9, true);
  }
  function update(state, force) {
    if (!api.active || !state || !cur) return;
    const b = state.bots.find((x) => x.id === cur); if (!b) { api.close(); return; }
    const m = moodOf(b);
    if (m !== mood || force) setMood(m);
    hud.querySelector(".rh-name").textContent = b.name;
    hud.querySelector(".rh-sub").innerHTML = ` · ${esc(b.symbol)} · ${esc(b.strategy_label)} · <span style="color:${MOOD_COLOR[m]}">${MOOD_TEXT[m]}</span>`;
    drawMain(b, state); drawScanner(b); drawStats(b); drawClock((state.now || "").slice(11, 16)); drawChest(m, b);
    decor.update(b, state, m);
    last = b;
  }
  api.event = (kind, id, pnl) => {
    if (!api.active || id !== cur) return;
    if (kind === "close") { react = { kind: pnl >= 0 ? "win" : "loss", t: now() }; if (pnl >= 0) popConfetti(); }
    if (kind === "open") react = { kind: "open", t: now() };
  };
  function popConfetti() {
    const N = 160, geo = new THREE.BufferGeometry(), P = new Float32Array(N * 3), C = new Float32Array(N * 3), V = [];
    const pal = ["#39ff88", "#ffe066", "#3ad7ff", "#ff9ad5", "#ffffff"].map((c) => new THREE.Color(c));
    for (let i = 0; i < N; i++) { P.set([0, 1.9, 0.9], i * 3); const c = pal[i % pal.length]; C.set([c.r, c.g, c.b], i * 3);
      V.push(new THREE.Vector3((Math.random() - 0.5) * 3, 2 + Math.random() * 2.5, (Math.random() - 0.5) * 3)); }
    geo.setAttribute("position", new THREE.BufferAttribute(P, 3)); geo.setAttribute("color", new THREE.BufferAttribute(C, 3));
    if (confetti) { scene.remove(confetti.pts); confetti.pts.geometry.dispose(); }
    confetti = { pts: new THREE.Points(geo, new THREE.PointsMaterial({ size: 0.05, vertexColors: true, transparent: true, toneMapped: false })), V, P, t: now() };
    scene.add(confetti.pts);
  }
  function flyTo(v, dur = 0.8, instant) {
    if (instant) { camera.position.copy(v.pos).add(new THREE.Vector3(1.2, 0.6, 1.6)); controls.target.copy(v.target); }
    // let you look around this spot, but not swing round behind the desk or through a wall
    const az = Math.atan2(v.pos.x - v.target.x, v.pos.z - v.target.z), spread = v.spread ?? 0.75;
    controls.minAzimuthAngle = -Infinity; controls.maxAzimuthAngle = Infinity;
    tween = { az: [az - spread, az + spread], fromP: camera.position.clone(), fromT: controls.target.clone(), toP: v.pos.clone(), toT: v.target.clone(), t: now(), dur };
  }
  const now = () => performance.now() / 1000 - t0;

  api.open = (id) => {
    api.active = true; hud.hidden = false; controls.enabled = true;
    host.classList.add("inroom");
    show(id);
  };
  api.close = () => {
    api.active = false; hud.hidden = true; controls.enabled = false; cur = null;
    host.classList.remove("inroom");
    api.onclose?.();
  };
  api.update = (state) => update(state);
  const step = (d) => { const l = botList(); if (!l.length) return; const i = l.findIndex((b) => b.id === cur); show(l[(i + d + l.length) % l.length].id); };
  const VIEWS = {
    desk: VIEW,
    shelf: { pos: new THREE.Vector3(0.7, 1.75, 1.9), target: new THREE.Vector3(-3.0, 1.25, 0.6), spread: 0.6 },
    lounge: { pos: new THREE.Vector3(-0.6, 1.85, 3.2), target: new THREE.Vector3(3.0, 1.2, -0.2), spread: 0.6 },
  };
  hud.querySelectorAll(".rh-views .btn").forEach((el) => (el.onclick = () => { zoomed = null; flyTo(VIEWS[el.dataset.v]); }));
  hud.querySelector(".rh-back").onclick = () => api.close();
  hud.querySelector(".rh-prev").onclick = () => step(-1);
  hud.querySelector(".rh-next").onclick = () => step(1);
  hud.querySelector(".rh-card").onclick = () => { const id = cur; api.close(); api.oncard?.(id); };
  addEventListener("keydown", (e) => {
    if (!api.active) return;
    if (e.key === "Escape") { if (zoomed) { zoomed = null; flyTo(VIEW); } else api.close(); }
    if (e.key === "ArrowRight") step(1);
    if (e.key === "ArrowLeft") step(-1);
  });
  api.click = (ray) => {
    const hit = ray.intersectObjects(screens.map((s) => s.mesh))[0];
    const s = hit && screens.find((x) => x.mesh === hit.object);
    if (s && zoomed !== s.name) {
      // stand just far enough back that the whole screen fills the view
      const d = 1.28 * Math.max(s.h, s.w / camera.aspect) / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
      zoomed = s.name; flyTo({ pos: s.center.clone().addScaledVector(s.n, d), target: s.center.clone() });
    }
    else if (zoomed) { zoomed = null; flyTo(VIEW); }
  };
  api.resize = (w, h) => { camera.aspect = w / h; camera.updateProjectionMatrix(); };

  // ---------- animation ----------
  const tmpA = new THREE.Vector3(), tmpB = new THREE.Vector3();
  let lastBlink = 0, blinkOn = false, lastFace = "";
  api.tick = (reduce) => {
    const t = now();
    if (tween) {
      const e = Math.min(1, (t - tween.t) / tween.dur), k = 1 - (1 - e) ** 3;
      camera.position.lerpVectors(tween.fromP, tween.toP, k); controls.target.lerpVectors(tween.fromT, tween.toT, k);
      camera.lookAt(controls.target);
      if (e >= 1) { controls.minAzimuthAngle = tween.az[0]; controls.maxAzimuthAngle = tween.az[1]; tween = null; controls.update(); }
    } else controls.update();
    // keep the camera inside the room
    const cp = camera.position, cx = THREE.MathUtils.clamp(cp.x, -2.9, 3.45), cy = THREE.MathUtils.clamp(cp.y, 0.35, 3.65), cz = THREE.MathUtils.clamp(cp.z, -1.95, 4.1);
    if (cx !== cp.x || cy !== cp.y || cz !== cp.z) cp.set(cx, cy, cz);
    const b = last, m = mood;
    const R = react && t - react.t < 2.6 ? react : null;
    // where the robot looks: scanner while scanning, chart while in a trade, down while asleep
    let yaw = 0, pitch = 0, lean = 0;
    if (m === "scan") { yaw = Math.sin(t * 0.45) > 0.1 ? 0.55 : 0.02; pitch = -0.05; }
    else if (m === "win" || m === "lose") { yaw = Math.sin(t * 0.3) > 0.7 ? -0.5 : 0; pitch = -0.02; lean = 0.12; }
    else if (m === "sleep") { pitch = 0.32; lean = -0.12; }
    else if (m === "cool") { yaw = -0.5; pitch = 0.05; lean = -0.06; }
    if (R?.kind === "loss") { yaw = Math.sin(t * 14) * 0.35; pitch = 0.25; lean = -0.05; }
    if (R?.kind === "win") { pitch = -0.25; lean = -0.15; }
    if (reduce) yaw = 0;
    head.rotation.y += (yaw - head.rotation.y) * 0.08; head.rotation.x += (pitch - head.rotation.x) * 0.08;
    torso.rotation.x += (lean - torso.rotation.x) * 0.06;
    const breathe = Math.sin(t * (m === "sleep" ? 1.2 : 2)) * 0.008;
    torso.position.y = 0.56 + breathe + (R?.kind === "win" ? Math.abs(Math.sin((t - R.t) * 9)) * 0.08 : 0);
    torso.updateMatrix();
    // arms
    const typing = (m === "scan" || m === "win" || m === "lose") && !R;
    for (const a of arms) {
      tmpA.set(a.s * 0.25, 0.47, -0.02).applyMatrix4(torso.matrix); // shoulder, in the robot's own space
      if (R?.kind === "win") a.h.set(a.s * 0.42, 1.65 + Math.sin((t - R.t) * 9 + a.s) * 0.06, 0.0);
      else if (m === "sleep" || R?.kind === "loss") a.h.set(a.s * 0.17, 0.66, -0.2);
      else if (typing) {
        const speed = m === "scan" ? 13 : 7, tap = Math.max(0, Math.sin(t * speed + (a.s > 0 ? 0 : 1.7)));
        a.h.set(a.s * 0.15 + Math.sin(t * 2.3 + a.s) * 0.04, 0.85 + tap * 0.035, -0.82);
      } else a.h.set(a.s * 0.2, 0.83, -0.7);
      // elbow: out and down between shoulder and hand
      a.e.copy(tmpA).lerp(a.h, 0.5); a.e.x += a.s * 0.14; a.e.y -= R?.kind === "win" ? -0.05 : 0.16;
      a.shoulder.position.copy(tmpA); a.elbow.position.copy(a.e); a.hand.position.copy(a.h);
      limb(a.upper, tmpA, a.e); limb(a.lower, a.e, a.h);
    }
    // keyboard lights while typing
    if (typing && !reduce && Math.random() < 0.6) { const k = keyMats[(Math.random() * keyMats.length) | 0]; k.color.set(m === "scan" ? NEON.cyan : MOOD_COLOR[m]).multiplyScalar(2); k.userData.t = t; }
    for (const k of keyMats) if (k.userData.t && t - k.userData.t > 0.15) { k.color.set("#4a55ff"); k.userData.t = 0; }
    // antenna blink, face, Zzz, steam, train outside
    bulb.scale.setScalar(m === "sleep" ? 0.8 : 1 + 0.35 * Math.max(0, Math.sin(t * 6)));
    if (t - lastBlink > 3.4) { blinkOn = true; lastBlink = t; } if (blinkOn && t - lastBlink > 0.14) blinkOn = false;
    const fm = R ? (R.kind === "win" ? "win" : R.kind === "loss" ? "lose" : m) : m, fk = fm + blinkOn;
    if (fk !== lastFace) { drawFace(fm, blinkOn); lastFace = fk; }
    zs.forEach((z, i) => {
      const e = ((t * 0.35 + i / 3) % 1); z.visible = m === "sleep";
      head.getWorldPosition(tmpB); z.position.set(tmpB.x + 0.05 + e * 0.2, tmpB.y + 0.45 + e * 0.45, tmpB.z + 0.25); z.material.opacity = 0.9 * (1 - e); z.scale.setScalar(0.05 + e * 0.07);
    });
    steam.forEach((s, i) => { const e = ((t * 0.4 + i / 4) % 1); s.position.set(0.9 + Math.sin(t * 2 + i) * 0.02, 0.93 + e * 0.22, 0.2); s.material.opacity = 0.35 * (1 - e); s.scale.setScalar(0.6 + e * 1.4); });
    if (!reduce) { skyTrain.position.x += (b && b.position ? 0.11 : 0.06); if (skyTrain.position.x > 30) skyTrain.position.x = -40; }
    if (confetti) {
      const e = t - confetti.t;
      if (e > 2.6) { scene.remove(confetti.pts); confetti.pts.geometry.dispose(); confetti = null; }
      else { for (let i = 0; i < confetti.V.length; i++) { const v = confetti.V[i]; v.y -= 6 * 0.016; confetti.P[i * 3] += v.x * 0.016; confetti.P[i * 3 + 1] = Math.max(0.02, confetti.P[i * 3 + 1] + v.y * 0.016); confetti.P[i * 3 + 2] += v.z * 0.016; }
        confetti.pts.geometry.attributes.position.needsUpdate = true; confetti.pts.material.opacity = 1 - e / 2.6; }
    }
    screenLight.intensity = m === "sleep" ? 2.5 : 6;
    decor.tick(t, reduce);
  };

  return api;
}
