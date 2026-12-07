// Bot City 3D: a night city where each bot is a skyscraper.
//   height          = all-time P&L          window glow color = today's P&L (green up / red down / warm flat)
//   window brightness = how busy the bot is  rooftop beacon    = status (blue blink scanning, green in trade, amber stopped, red error)
//   searchlights    = a trade is open        building shape    = strategy
// Drag to rotate, scroll to zoom, click a tower to jump to its card.
import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";

const root = document.getElementById("city");
const canvasOk = (() => { try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch { return false; } })();


function rng(seed) { let s = 0; for (const c of String(seed)) s = (s * 31 + c.charCodeAt(0)) >>> 0; return () => ((s = (s * 1103515245 + 12345) >>> 0) / 4294967296); }
const money = (n) => (n < 0 ? "-" : n > 0 ? "+" : "") + "$" + Math.abs(n).toLocaleString(undefined, { maximumFractionDigits: 0 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function windowTexture(seed, cols, rows, density) {
  const r = rng(seed), cw = 16, ch = 20;
  const c = document.createElement("canvas"); c.width = cols * cw; c.height = rows * ch;
  const g = c.getContext("2d");
  g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height);
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (r() > density) continue;
    const v = 150 + Math.floor(r() * 105);
    g.fillStyle = `rgb(${v},${v},${v})`;
    g.fillRect(x * cw + 4, y * ch + 5, cw - 8, ch - 9);
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}

function start() {
  root.innerHTML = "";
  root.classList.add("three");
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;
  root.appendChild(renderer.domElement);
  const labels = document.createElement("div"); labels.className = "labels3d"; root.appendChild(labels);
  const hint = document.createElement("div"); hint.className = "hint3d"; hint.textContent = "drag to rotate · scroll to zoom · click a tower"; root.appendChild(hint);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#060a14");
  scene.fog = new THREE.FogExp2("#0a1022", 0.0065);
  const camera = new THREE.PerspectiveCamera(42, 2, 0.5, 900);
  camera.position.set(70, 56, 118);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 20, 0);
  controls.enableDamping = true; controls.dampingFactor = 0.06;
  controls.autoRotate = true; controls.autoRotateSpeed = 0.35;
  controls.minDistance = 40; controls.maxDistance = 230; controls.maxPolarAngle = Math.PI * 0.47;
  let idleTimer; controls.addEventListener("start", () => { controls.autoRotate = false; clearTimeout(idleTimer); });
  controls.addEventListener("end", () => { idleTimer = setTimeout(() => (controls.autoRotate = true), 8000); });

  // lights
  scene.add(new THREE.HemisphereLight("#5470b8", "#0b0f18", 0.55));
  const moon = new THREE.DirectionalLight("#b9c8ff", 0.9); moon.position.set(-80, 120, -60); scene.add(moon);

  // sky: stars + moon
  const starGeo = new THREE.BufferGeometry(), sp = [], sr = rng("stars");
  for (let i = 0; i < 1400; i++) {
    const th = sr() * Math.PI * 2, ph = sr() * Math.PI * 0.42, R = 600;
    sp.push(R * Math.sin(ph) * Math.cos(th), R * Math.cos(ph) * 0.9 + 20, R * Math.sin(ph) * Math.sin(th));
  }
  starGeo.setAttribute("position", new THREE.Float32BufferAttribute(sp, 3));
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({ color: "#dbe4ff", size: 1.6, sizeAttenuation: false, fog: false }));
  scene.add(stars);
  const moonMesh = new THREE.Mesh(new THREE.SphereGeometry(14, 32, 16), new THREE.MeshBasicMaterial({ color: "#f3efe0", fog: false }));
  moonMesh.position.set(-260, 230, -420); scene.add(moonMesh);

  // ground, roads, plaza
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200), new THREE.MeshStandardMaterial({ color: "#0a0e17", roughness: 0.95 }));
  ground.rotation.x = -Math.PI / 2; scene.add(ground);
  const grid = new THREE.GridHelper(600, 60, "#1b2540", "#121a2e"); grid.position.y = 0.02; scene.add(grid);
  const roadMat = new THREE.MeshStandardMaterial({ color: "#151b28", roughness: 0.8 });
  for (const [w, d, x, z] of [[600, 10, 0, 22], [600, 10, 0, -22], [10, 600, -55, 0], [10, 600, 55, 0]]) {
    const road = new THREE.Mesh(new THREE.PlaneGeometry(w, d), roadMat); road.rotation.x = -Math.PI / 2; road.position.set(x, 0.04, z); scene.add(road);
  }
  const plaza = new THREE.Mesh(new THREE.CircleGeometry(70, 64), new THREE.MeshStandardMaterial({ color: "#111829", roughness: 0.6, metalness: 0.2 }));
  plaza.rotation.x = -Math.PI / 2; plaza.position.y = 0.05; scene.add(plaza);

  // filler city
  const fr = rng("city"), fillers = [];
  const fillTex = windowTexture("fill", 8, 24, 0.13);
  fillTex.wrapS = fillTex.wrapT = THREE.RepeatWrapping;
  const fillMat = new THREE.MeshStandardMaterial({ color: "#121826", roughness: 0.85, emissive: "#ffcf7a", emissiveMap: fillTex, emissiveIntensity: 0.55 });
  const fillGeo = new THREE.BoxGeometry(1, 1, 1);
  const N = 260, inst = new THREE.InstancedMesh(fillGeo, fillMat, N), m = new THREE.Matrix4();
  let k = 0;
  while (k < N) {
    const x = (fr() - 0.5) * 520, z = (fr() - 0.5) * 520;
    if (Math.hypot(x, z) < 95 || Math.abs(z - 22) < 9 || Math.abs(z + 22) < 9 || Math.abs(x - 55) < 9 || Math.abs(x + 55) < 9) continue;
    const w = 6 + fr() * 10, d = 6 + fr() * 10, h = 5 + fr() * (Math.hypot(x, z) < 170 ? 16 : 30);
    m.compose(new THREE.Vector3(x, h / 2, z), new THREE.Quaternion(), new THREE.Vector3(w, h, d));
    inst.setMatrixAt(k++, m);
  }
  scene.add(inst);

  // traffic
  const cars = [], cr = rng("cars");
  for (let i = 0; i < 40; i++) {
    const horiz = i % 2 === 0, lane = (cr() < 0.5 ? -1 : 1);
    const color = lane > 0 ? "#ffe9a8" : "#ff5a4f";
    const car = new THREE.Mesh(new THREE.BoxGeometry(horiz ? 2.2 : 0.9, 0.5, horiz ? 0.9 : 2.2), new THREE.MeshBasicMaterial({ color }));
    const road = [22, -22, -55, 55][i % 4];
    car.userData = { horiz: i % 4 < 2, road, lane, speed: (12 + cr() * 14) * lane, t: (cr() - 0.5) * 600 };
    car.position.y = 0.4; scene.add(car); cars.push(car);
  }

  // bot towers
  const towers = new Map();
  const STATUS = { trade: "#22c55e", scan: "#5b8cff", stop: "#f59e0b", err: "#ef4444", idle: "#64748b" };
  const statusOf = (b) => b.position ? "trade" : b.status === "Scanning" ? "scan" : b.status === "Error" ? "err" : /Paused|cap|Kill|Done/.test(b.status) ? "stop" : "idle";

  function buildTower(b, i, n, marketOpen) {
    const g = new THREE.Group();
    const spacing = 25, x = (i - (n - 1) / 2) * spacing, z = (i % 2 ? -10 : 10);
    g.position.set(x, 0, z);
    const H = Math.max(16, Math.min(56, 32 + (b.total_pnl / 2000) * 16));
    const glow = new THREE.Color(b.day_pnl > 0 ? "#4ade80" : b.day_pnl < 0 ? "#f87171" : "#ffd27a");
    const st = statusOf(b);
    const busy = st === "trade" ? 1 : st === "scan" ? 0.8 : 0.45;
    const intensity = (marketOpen ? 1.0 : 0.35) * busy * 1.6;
    const shape = b.strategy;
    const add = (w, h, d, y, glass, seed) => {
      const cols = Math.max(3, Math.round(w / 1.6)), rows = Math.max(4, Math.round(h / 1.7));
      const tex = windowTexture(b.id + seed, cols, rows, marketOpen ? 0.62 : 0.18);
      const mat = new THREE.MeshStandardMaterial({
        color: glass ? "#1d2b4a" : "#171d2b", roughness: glass ? 0.25 : 0.75, metalness: glass ? 0.7 : 0.15,
        emissive: glow, emissiveMap: tex, emissiveIntensity: intensity,
      });
      const capMat = new THREE.MeshStandardMaterial({ color: glass ? "#24365c" : "#1c2232", roughness: 0.6, metalness: 0.3 });
      // windows only on the 4 sides; plain top/bottom
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), [mat, mat, capMat, capMat, mat, mat]);
      mesh.position.y = y + h / 2; mesh.userData.bot = b.id; g.add(mesh);
      // edge trim
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry), new THREE.LineBasicMaterial({ color: glass ? "#4f74c4" : "#2c3650", transparent: true, opacity: 0.8 }));
      edges.position.copy(mesh.position); g.add(edges);
      return y + h;
    };
    let top;
    if (shape === "credit_spread") {
      top = add(13, H * 0.62, 13, 0, false, "a");
      top = add(10, H * 0.24, 10, top, false, "b");
      top = add(6.5, H * 0.14, 6.5, top, false, "c");
    } else if (shape === "scalp_0dte") {
      top = add(9, H, 9, 0, true, "a");
      const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.25, 9, 8), new THREE.MeshStandardMaterial({ color: "#9aa8c0", metalness: 0.8, roughness: 0.3 }));
      ant.position.y = top + 4.5; g.add(ant); top += 9;
    } else {
      top = add(8.5, H, 8.5, 0, false, "a");
      const cap = new THREE.Mesh(new THREE.ConeGeometry(6.1, 6, 4), new THREE.MeshStandardMaterial({ color: "#222a3c", metalness: 0.5, roughness: 0.4 }));
      cap.rotation.y = Math.PI / 4; cap.position.y = top + 3; cap.userData.bot = b.id; g.add(cap);
      const spire = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.35, 10, 8), new THREE.MeshStandardMaterial({ color: "#b8c4da", metalness: 0.9, roughness: 0.2 }));
      spire.position.y = top + 6 + 5; g.add(spire); top += 16;
    }
    // beacon
    const bc = new THREE.Color(STATUS[st]);
    const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.75, 16, 12), new THREE.MeshBasicMaterial({ color: bc }));
    beacon.position.y = top + 0.8; g.add(beacon);
    const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: haloTex, color: bc, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    halo.scale.set(7, 7, 1); halo.position.copy(beacon.position); g.add(halo);
    const light = new THREE.PointLight(bc, 30, 40, 2); light.position.copy(beacon.position); g.add(light);
    // ground ring in today's color
    const ring = new THREE.Mesh(new THREE.RingGeometry(9.5, 10.5, 48), new THREE.MeshBasicMaterial({ color: glow, transparent: true, opacity: 0.55 }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.08; g.add(ring);
    // searchlights when a trade is open
    const beams = [];
    if (b.position) {
      for (let j = 0; j < 2; j++) {
        const geo = new THREE.ConeGeometry(5, 90, 24, 1, true); geo.translate(0, -45, 0); geo.rotateX(Math.PI);
        const beam = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: "#9ec5ff", transparent: true, opacity: 0.09, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
        beam.position.y = top - 2; beam.userData.phase = j * Math.PI; g.add(beam); beams.push(beam);
      }
    }
    // label
    const el = document.createElement("div"); el.className = "tlabel";
    const dayCls = b.day_pnl > 0 ? "up" : b.day_pnl < 0 ? "down" : "";
    el.innerHTML = `<div class="n"><span class="d" style="background:${STATUS[st]}"></span>${esc(b.name)}</div>
      <div class="s">${esc(b.strategy_label)} · ${esc(b.symbol)}</div>
      <div><span class="p ${dayCls}">${money(b.day_pnl)} today</span> <span class="s">· win ${b.win_rate ?? "–"}%</span></div>`;
    el.onclick = () => focusCard(b.id);
    return { group: g, beacon, halo, light, beams, blink: st === "scan" || st === "err", top, label: el };
  }

  const haloTex = (() => {
    const c = document.createElement("canvas"); c.width = c.height = 64; const g = c.getContext("2d");
    const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, "rgba(255,255,255,1)"); gr.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c);
  })();

  function dispose(obj) { obj.traverse((o) => { o.geometry?.dispose?.(); const ms = Array.isArray(o.material) ? o.material : o.material ? [o.material] : []; ms.forEach((mm) => { mm.emissiveMap?.dispose?.(); mm.dispose(); }); }); }

  function focusCard(id) {
    const card = document.getElementById("bot-" + id);
    if (card) { card.scrollIntoView({ behavior: "smooth", block: "center" }); card.classList.add("flash"); setTimeout(() => card.classList.remove("flash"), 1200); }
  }

  window.renderCity = function (state) {
    if (!state) return;
    const n = state.bots.length;
    state.bots.forEach((b, i) => {
      const sig = [b.strategy, statusOf(b), !!b.position, Math.round(b.total_pnl / 100), Math.sign(b.day_pnl), state.market_open, i, n].join("|");
      const cur = towers.get(b.id);
      const dayCls = b.day_pnl > 0 ? "up" : b.day_pnl < 0 ? "down" : "";
      if (cur && cur.sig === sig) {
        const p = cur.t.label.querySelector(".p"); p.textContent = money(b.day_pnl) + " today"; p.className = "p " + dayCls;
        cur.t.label.querySelectorAll(".s")[1].textContent = `· win ${b.win_rate ?? "–"}%`;
        return;
      }
      if (cur) { scene.remove(cur.t.group); dispose(cur.t.group); cur.t.label.remove(); }
      const t = buildTower(b, i, n, state.market_open);
      scene.add(t.group); labels.appendChild(t.label);
      towers.set(b.id, { sig, t });
    });
    fillMat.emissiveIntensity = state.market_open ? 0.55 : 0.25;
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
    const hit = ray.intersectObjects([...towers.values()].map((v) => v.t.group), true).find((h) => h.object.userData.bot);
    if (hit) focusCard(hit.object.userData.bot);
  });

  function resize() {
    const w = root.clientWidth, h = root.clientHeight;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(root); resize();

  const clock = new THREE.Clock(), v = new THREE.Vector3();
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) controls.autoRotate = false;
  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
    controls.update();
    if (!reduce) for (const c of cars) {
      const u = c.userData; u.t += u.speed * dt; if (u.t > 300) u.t -= 600; if (u.t < -300) u.t += 600;
      if (u.horiz) c.position.set(u.t, 0.4, u.road + u.lane * 2.2); else c.position.set(u.road + u.lane * 2.2, 0.4, u.t);
    }
    const w = root.clientWidth, h = root.clientHeight;
    for (const { t: tw } of towers.values()) {
      const on = !tw.blink || reduce || Math.sin(t * 4.5) > -0.2;
      tw.beacon.visible = on; tw.halo.visible = on; tw.light.intensity = on ? 30 : 0;
      tw.beams.forEach((bm) => { bm.rotation.z = Math.sin(t * 0.6 + bm.userData.phase) * 0.35; bm.rotation.x = Math.cos(t * 0.5 + bm.userData.phase) * 0.25; });
      v.set(0, tw.top + 4, 0).applyMatrix4(tw.group.matrixWorld).project(camera);
      const vis = v.z < 1 && Math.abs(v.x) < 1.2 && Math.abs(v.y) < 1.2;
      tw.label.style.display = vis ? "" : "none";
      if (vis) tw.label.style.zIndex = String(1000 - Math.round(v.z * 1000));
      if (vis) tw.label.style.transform = `translate(-50%,-100%) translate(${((v.x + 1) / 2) * w}px,${Math.max(((1 - v.y) / 2) * h, 86)}px)`;
    }
    renderer.render(scene, camera);
  });

  if (window.__lastState) window.renderCity(window.__lastState);
}

if (root && canvasOk) start();
