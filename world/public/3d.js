/* Fable Bot 3D world: open-plan apartment + social studio annex, two Mixamo characters (trader driven by /api/state,
   social worker driven by /api/social), live data on in-scene screens. Rendering is entirely client-side; the bot only serves JSON. */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';

const $ = id => document.getElementById(id);
const KIT = '/assets/3d/kit/';
const isMobile = /Android|iPhone|iPad|Mobi/i.test(navigator.userAgent) || window.innerWidth < 720;

// ---------------------------------------------------------------- renderer / scene
const renderer = new THREE.WebGLRenderer({ canvas: $('c'), antialias: !isMobile, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, isMobile ? 1.5 : 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
const labels = new CSS2DRenderer({ element: $('labels') });
labels.setSize(window.innerWidth, window.innerHeight);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0b0e11);
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.35;

const camera = new THREE.PerspectiveCamera(50, window.innerWidth / window.innerHeight, 0.05, 80);
camera.position.set(1.8, 2.1, 2.2);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.dampingFactor = 0.08;
controls.minDistance = 0.8; controls.maxDistance = 7;
controls.maxPolarAngle = Math.PI * 0.49; controls.enablePan = false;
controls.target.set(0, 1.2, 0.4);

// lights: soft daylight from the windows + warm interior lamps
scene.add(new THREE.HemisphereLight(0xbfd4ff, 0x2a2622, 0.55));
const sun = new THREE.DirectionalLight(0xfff1dc, 2.2);
sun.position.set(-6, 9, -3); sun.castShadow = true;
sun.shadow.mapSize.set(isMobile ? 1024 : 2048, isMobile ? 1024 : 2048);
sun.shadow.camera.left = -13; sun.shadow.camera.right = 9; sun.shadow.camera.top = 9; sun.shadow.camera.bottom = -9;
sun.shadow.camera.near = 1; sun.shadow.camera.far = 30; sun.shadow.bias = -0.0005; sun.shadow.normalBias = 0.02;
scene.add(sun);
function lamp(x, y, z, color = 0xffd9a0, intensity = 6, dist = 7) {
  const l = new THREE.PointLight(color, intensity, dist, 2); l.position.set(x, y, z); scene.add(l); return l;
}
lamp(-4.4, 2.5, -2.5); lamp(4.2, 2.5, -2.5, 0xfff4e6, 5); lamp(-4.4, 2.5, 2.5, 0xffe0b8, 5); lamp(4.4, 2.5, 2.5, 0xbcd8ff, 5, 6);
lamp(-8.5, 2.5, 1.5, 0xffe6c8, 6, 7);                           // social studio

// ---------------------------------------------------------------- apartment shell (+ studio annex on the left)
const W = 12, D = 9, H = 2.8;
const AX = -8.5, AW = 5, AZ0 = -1.5, AZ1 = 4.5;                   // annex: x in [-11, -6], z in [-1.5, 4.5]
const mat = {
  floor: new THREE.MeshStandardMaterial({ color: 0x6b4f3a, roughness: 0.55, metalness: 0.05 }),
  wall: new THREE.MeshStandardMaterial({ color: 0xd9d5cc, roughness: 0.92 }),
  wall2: new THREE.MeshStandardMaterial({ color: 0xcfd8d3, roughness: 0.92 }),
  accent: new THREE.MeshStandardMaterial({ color: 0x2b3440, roughness: 0.85 }),
  ceiling: new THREE.MeshStandardMaterial({ color: 0xf2f0ea, roughness: 1, side: THREE.BackSide }),
  glass: new THREE.MeshPhysicalMaterial({ color: 0x9fc9ff, transmission: 0.9, roughness: 0.05, thickness: 0.02, transparent: true, opacity: 0.35 }),
  dark: new THREE.MeshStandardMaterial({ color: 0x14171d, roughness: 0.4, metalness: 0.3 }),
};
// wood-plank floor texture drawn procedurally (no download)
{
  const c = document.createElement('canvas'); c.width = c.height = 512; const g = c.getContext('2d');
  g.fillStyle = '#7a5a41'; g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 8; i++) { const y = i * 64; g.fillStyle = `hsl(${22 + Math.random() * 8},${38 + Math.random() * 10}%,${30 + Math.random() * 10}%)`; g.fillRect(0, y, 512, 62);
    for (let k = 0; k < 40; k++) { g.fillStyle = `rgba(0,0,0,${0.03 + Math.random() * 0.06})`; g.fillRect(Math.random() * 512, y + Math.random() * 62, 60 + Math.random() * 120, 1); }
    g.fillStyle = 'rgba(0,0,0,.35)'; g.fillRect(0, y + 62, 512, 2); g.fillRect((i % 2) * 256, y, 2, 64); }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(W / 2, D / 2); t.colorSpace = THREE.SRGBColorSpace;
  mat.floor.map = t; mat.floor.color.set(0xffffff);
}
function slab(w, d, x, z, m, y = 0, flip = false) {
  const p = new THREE.Mesh(new THREE.PlaneGeometry(w, d), m); p.rotation.x = flip ? Math.PI / 2 : -Math.PI / 2; p.position.set(x, y, z); p.receiveShadow = true; scene.add(p); return p;
}
slab(W, D, 0, 0, mat.floor); slab(W, D, 0, 0, mat.ceiling, H, true);
{ const m2 = mat.floor.clone(); m2.map = mat.floor.map.clone(); m2.map.repeat.set(AW / 2, (AZ1 - AZ0) / 2); m2.map.needsUpdate = true;
  slab(AW, AZ1 - AZ0, AX, (AZ0 + AZ1) / 2, m2); slab(AW, AZ1 - AZ0, AX, (AZ0 + AZ1) / 2, mat.ceiling, H, true); }
function wall(w, h, x, y, z, ry = 0, m = mat.wall) {
  const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.12), m); b.position.set(x, y, z); b.rotation.y = ry; b.receiveShadow = true; b.castShadow = true; scene.add(b); return b;
}
wall(W, H, 0, H / 2, -D / 2);                                   // back wall
wall(5.3, H, -W / 2, H / 2, -1.85, Math.PI / 2);                // left wall, two pieces around the studio door
wall(2.5, H, -W / 2, H / 2, 3.25, Math.PI / 2);
wall(1.2, 0.7, -W / 2, H - 0.35, 1.4, Math.PI / 2);              // lintel over the door
wall(D, H, W / 2, H / 2, 0, Math.PI / 2);                       // right
wall(4.2, H, -W / 2 + 2.1, H / 2, D / 2); wall(4.2, H, W / 2 - 2.1, H / 2, D / 2);   // front wall with a gap = entrance
wall(3.6, 0.6, 0, H - 0.3, D / 2);
// studio annex walls
wall(AW, H, AX, H / 2, AZ0, 0, mat.wall2); wall(AW, H, AX, H / 2, AZ1, 0, mat.wall2); wall(AZ1 - AZ0, H, AX - AW / 2, H / 2, (AZ0 + AZ1) / 2, Math.PI / 2, mat.wall2);
// windows (bedroom + kitchen on the back wall, one in the studio) with a painted sky
{ const c = document.createElement('canvas'); c.width = 256; c.height = 160; const g = c.getContext('2d');
  const grad = g.createLinearGradient(0, 0, 0, 160); grad.addColorStop(0, '#6fa3ff'); grad.addColorStop(0.65, '#cfe3ff'); grad.addColorStop(1, '#f2e2c4'); g.fillStyle = grad; g.fillRect(0, 0, 256, 160);
  g.fillStyle = 'rgba(255,255,255,.75)'; for (const [x, y, w] of [[40, 50, 60], [150, 35, 80], [200, 70, 45]]) { g.beginPath(); g.ellipse(x, y, w, 12, 0, 0, Math.PI * 2); g.fill(); }
  g.fillStyle = '#5a6b7a'; for (let i = 0; i < 12; i++) { const h = 20 + Math.random() * 40; g.fillRect(i * 22, 160 - h, 18, h); }
  const skyTex = new THREE.CanvasTexture(c); skyTex.colorSpace = THREE.SRGBColorSpace;
  const win = (x, z, ry = 0) => { const grp = new THREE.Group(); grp.position.set(x, 1.7, z); grp.rotation.y = ry;
    const sky = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 1.4), new THREE.MeshBasicMaterial({ map: skyTex })); sky.position.z = 0.065; grp.add(sky);
    const frame = new THREE.Mesh(new THREE.BoxGeometry(2.55, 1.55, 0.05), mat.dark); frame.position.z = 0.06; grp.add(frame);
    const bar = new THREE.Mesh(new THREE.BoxGeometry(0.04, 1.4, 0.03), mat.dark); bar.position.z = 0.09; grp.add(bar);
    const glass = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 1.4), mat.glass); glass.position.z = 0.1; grp.add(glass); scene.add(grp); };
  win(-4.2, -D / 2); win(4.2, -D / 2); win(AX, AZ0); }
// half-height partition between lounge and trading room, and a low one behind the bed
wall(3.2, 1.2, 0, 0.6, 2.9, Math.PI / 2, mat.accent);
wall(3.6, H, -4.2, H / 2, 0.35);                              // bedroom / lounge divider, carries the TV
const skirting = new THREE.Mesh(new THREE.BoxGeometry(W - 0.2, 0.08, 0.04), mat.accent); skirting.position.set(0, 0.04, -D / 2 + 0.08); scene.add(skirting);

// ---------------------------------------------------------------- furniture (Kenney CC0 kit, fitted to real sizes)
const loader = new GLTFLoader();
const cache = {};
const kitFailed = [];                                       // names whose GLB never loaded (captures check this and reload)
const loadOnce = name => new Promise((res, rej) => loader.load(KIT + name + '.glb', g => res(g.scene), undefined, rej));
function loadKit(name) {
  return cache[name] ||= loadOnce(name).catch(() => new Promise(r => setTimeout(r, 600)).then(() => loadOnce(name)));
}
/** place a kit model; fit = {axis:'x'|'y'|'z', size} scales it so that dimension matches, bottom sits on `y`. */
const TINT = { chairDesk: 0x2f3542, loungeSofa: 0x4b5b73, bedDouble: 0x5e7fa8, chair: 0x3a3f47, benchCushion: 0x4b5b73, rugRounded: 0x8c95a1, rugRectangle: 0x8c95a1, rugRound: 0x9aa3ad, pillow: 0xdde3ea };
const hsl = {};
async function place(name, x, z, ry = 0, fit = null, y = 0, tint = null) {
  try {
    const src = await loadKit(name); const obj = src.clone(true);
    obj.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; if (o.material) { o.material = o.material.clone(); o.material.roughness = Math.min(0.95, (o.material.roughness ?? 0.8) + 0.1);
      // the kit's pink fabric reads as a toy; retint fabric parts (pink hue) per item
      const t = tint || TINT[name]; if (t) { o.material.color.getHSL(hsl); if (hsl.s > 0.25 && (hsl.h > 0.9 || hsl.h < 0.08)) o.material.color.set(t); } } } });
    const box = new THREE.Box3().setFromObject(obj); const size = box.getSize(new THREE.Vector3());
    let s = 1.6;
    if (fit) s = fit.size / (size[fit.axis] || 1);
    obj.scale.setScalar(s);
    obj.rotation.y = ry;                                   // rotate first, then centre the rotated footprint on (x, z)
    obj.updateMatrixWorld(true);
    const b2 = new THREE.Box3().setFromObject(obj);
    obj.position.set(x - (b2.min.x + b2.max.x) / 2, y - b2.min.y, z - (b2.min.z + b2.max.z) / 2);
    scene.add(obj); return obj;
  } catch (e) { kitFailed.push(name); delete cache[name]; console.warn('kit model missing', name, e); return null; }
}
const furniture = [
  // bedroom (back-left)
  ['bedDouble', -4.4, -3.4, 0, { axis: 'z', size: 2.1 }], ['cabinetBedDrawer', -2.9, -3.9, 0, { axis: 'y', size: 0.55 }], ['lampRoundTable', -2.9, -3.9, 0, { axis: 'y', size: 0.45 }, 0.55],
  ['rugRounded', -4.4, -1.6, 0, { axis: 'x', size: 2.4 }], ['bookcaseOpen', -5.75, -1.6, Math.PI / 2, { axis: 'y', size: 1.9 }], ['plantSmall2', -2.5, -1.3, 0, { axis: 'y', size: 0.7 }],
  // kitchen (back-right)
  ['kitchenCabinet', 2.7, -4.2, 0, { axis: 'y', size: 0.9 }], ['kitchenSink', 3.6, -4.2, 0, { axis: 'y', size: 0.9 }], ['kitchenStove', 4.5, -4.2, 0, { axis: 'y', size: 0.9 }], ['kitchenCabinetDrawer', 5.3, -4.2, 0, { axis: 'y', size: 0.9 }],
  ['kitchenFridgeLarge', 5.6, -3.2, -Math.PI / 2, { axis: 'y', size: 1.85 }], ['kitchenCoffeeMachine', 3.55, -4.25, 0, { axis: 'y', size: 0.38 }, 0.9], ['kitchenCabinetUpperDouble', 3.2, -4.3, 0, { axis: 'y', size: 0.6 }, 1.55],
  ['tableRound', 3.6, -1.8, 0, { axis: 'y', size: 0.75 }], ['chair', 3.6, -1.0, Math.PI, { axis: 'y', size: 0.9 }], ['chair', 3.6, -2.6, 0, { axis: 'y', size: 0.9 }], ['plantSmall1', 5.6, -1.2, 0, { axis: 'y', size: 0.9 }],
  // lounge / news (front-left)
  ['loungeSofa', -4.4, 3.25, Math.PI, { axis: 'x', size: 2.0 }], ['tableCoffeeGlass', -4.4, 1.9, 0, { axis: 'x', size: 1.0 }], ['rugRectangle', -4.4, 2.2, 0, { axis: 'x', size: 3.0 }],
  ['cabinetTelevision', -4.4, 0.75, 0, { axis: 'x', size: 1.6 }], ['lampRoundFloor', -5.7, 3.8, 0, { axis: 'y', size: 1.6 }], ['pottedPlant', -2.4, 4.0, 0, { axis: 'y', size: 1.2 }],
  // trading room (front-right)
  ['desk', 3.87, 3.54, 0, { axis: 'y', size: 0.66 }], ['desk', 5.13, 3.54, 0, { axis: 'y', size: 0.66 }], ['chairDesk', 4.5, 2.8, 0, { axis: 'y', size: 1.15 }], ['computerKeyboard', 4.5, 3.3, 0, { axis: 'x', size: 0.45 }, 0.66], ['computerMouse', 4.17, 3.29, 0, { axis: 'x', size: 0.08 }, 0.66],
  ['bookcaseClosedWide', 5.8, 1.4, -Math.PI / 2, { axis: 'y', size: 1.8 }], ['plantSmall3', 2.4, 4.0, 0, { axis: 'y', size: 0.8 }], ['speaker', 3.32, 3.77, 0, { axis: 'y', size: 0.28 }, 0.66], ['speaker', 5.68, 3.77, 0, { axis: 'y', size: 0.28 }, 0.66],
  // hall
  ['coatRackStanding', 1.2, 4.1, 0, { axis: 'y', size: 1.8 }], ['rugRound', 0, 0.4, 0, { axis: 'x', size: 2.6 }], ['benchCushion', -1.4, 4.1, 0, { axis: 'x', size: 1.2 }],
  // social studio (annex, left): desk at the front wall, couch at the back wall under the window
  ['desk', AX, 3.54, 0, { axis: 'y', size: 0.66 }], ['chairDesk', AX, 2.8, 0, { axis: 'y', size: 1.15 }], ['computerKeyboard', AX, 3.3, 0, { axis: 'x', size: 0.45 }, 0.66], ['computerMouse', AX - 0.33, 3.29, 0, { axis: 'x', size: 0.08 }, 0.66],
  ['lampRoundTable', AX - 0.85, 3.77, 0, { axis: 'y', size: 0.5 }, 0.66], ['speaker', AX + 0.85, 3.77, 0, { axis: 'y', size: 0.28 }, 0.66],
  ['loungeSofa', AX, -0.95, 0, { axis: 'x', size: 2.0 }, 0, 0x6b8f6b], ['rugRectangle', AX, 1.4, 0, { axis: 'x', size: 3.0 }, 0, 0x8fa39a], ['tableCoffeeGlass', AX, 0.6, 0, { axis: 'x', size: 0.9 }],
  ['bookcaseOpen', -10.75, 2.6, Math.PI / 2, { axis: 'y', size: 1.9 }], ['lampRoundFloor', -10.4, 4.0, 0, { axis: 'y', size: 1.6 }], ['pottedPlant', -6.6, 4.0, 0, { axis: 'y', size: 1.2 }],
  ['plantSmall1', -10.6, -1.1, 0, { axis: 'y', size: 0.8 }], ['coatRackStanding', -6.6, -1.0, 0, { axis: 'y', size: 1.8 }],
];

// ---------------------------------------------------------------- screens (canvas textures)
const screens = {};
function makeScreen(key, w, h, x, y, z, ry, tilt = 0) {
  const c = document.createElement('canvas'); c.width = 768; c.height = Math.round(768 * h / w); const g = c.getContext('2d');
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const m = new THREE.MeshStandardMaterial({ map: tex, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 0.9, roughness: 0.35, metalness: 0.1 });
  const grp = new THREE.Group(); grp.position.set(x, y, z); grp.rotation.y = ry; grp.rotation.x = tilt;
  const bezel = new THREE.Mesh(new THREE.BoxGeometry(w + 0.05, h + 0.05, 0.035), mat.dark); bezel.castShadow = true; grp.add(bezel);
  const panel = new THREE.Mesh(new THREE.PlaneGeometry(w, h), m); panel.position.z = 0.019; grp.add(panel);
  scene.add(grp);
  screens[key] = { canvas: c, g, tex, w: c.width, h: c.height };
  return grp;
}
// three monitors on the trading desk + TV in the lounge + one wide monitor on the social desk
const stand = (x, z) => { const s = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.16, 0.03, 16), mat.dark); s.position.set(x, 0.675, z); scene.add(s);
  const n = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.2, 0.05), mat.dark); n.position.set(x, 0.78, z); scene.add(n); };
stand(4.5, 3.84); stand(3.75, 3.76); stand(5.25, 3.76); stand(AX, 3.84);
makeScreen('main', 0.66, 0.38, 4.5, 1.05, 3.84, Math.PI);
makeScreen('left', 0.58, 0.34, 3.75, 1.02, 3.76, Math.PI + 0.42);
makeScreen('right', 0.58, 0.34, 5.25, 1.02, 3.76, Math.PI - 0.42);
makeScreen('tv', 1.35, 0.76, -4.4, 1.45, 0.45, 0);
makeScreen('social', 0.8, 0.42, AX, 1.07, 3.84, Math.PI);
const glow = new THREE.PointLight(0x7fb0ff, 3, 3, 2); glow.position.set(4.5, 1.1, 3.4); scene.add(glow);
const tvglow = new THREE.PointLight(0x9fc0ff, 2, 3.5, 2); tvglow.position.set(-4.4, 1.3, 1.4); scene.add(tvglow);
const sglow = new THREE.PointLight(0xffb0d0, 2.5, 3, 2); sglow.position.set(AX, 1.1, 3.4); scene.add(sglow);

// drawing helpers
const F = { title: '600 34px system-ui', h: '600 26px system-ui', b: '22px system-ui', s: '18px system-ui', big: '700 64px system-ui' };
const C = { bg: '#0b0e11', panel: '#151a21', fg: '#eaecef', dim: '#8a94a3', yel: '#f0b90b', grn: '#0ecb81', red: '#f6465d', blu: '#4f8dff' };
function clearScreen(s, title) {
  const { g, w, h } = s; g.fillStyle = C.bg; g.fillRect(0, 0, w, h);
  const grad = g.createLinearGradient(0, 0, 0, h); grad.addColorStop(0, 'rgba(255,255,255,.04)'); grad.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = grad; g.fillRect(0, 0, w, h);
  g.fillStyle = C.yel; g.fillRect(0, 0, w, 6);
  if (title) { g.fillStyle = C.fg; g.font = F.title; g.textAlign = 'left'; g.textBaseline = 'top'; g.fillText(title, 28, 26); }
}
const fmt = (v, d = 2) => (v == null || isNaN(v)) ? '—' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const sign = (v, d = 2) => (v >= 0 ? '+' : '') + fmt(v, d);
function drawMain(s, st, curve) {
  clearScreen(s, 'Equity');
  const { g, w, h } = s; const eq = st.equity || {}, pnl = st.pnl || {};
  g.font = F.big; g.fillStyle = C.fg; g.textAlign = 'right'; g.fillText(fmt(eq.total) + ' USDT', w - 28, 18);
  g.font = F.h; g.fillStyle = (pnl.all_time || 0) >= 0 ? C.grn : C.red; g.fillText(`${sign(pnl.all_time)} (${sign(pnl.all_time_pct, 2)}%) since start · today ${sign(pnl.today)}`, w - 28, 92);
  const box = [28, 140, w - 28, h - 36]; g.strokeStyle = '#242a33'; g.lineWidth = 1;
  for (let i = 0; i <= 4; i++) { const y = box[1] + (box[3] - box[1]) * i / 4; g.beginPath(); g.moveTo(box[0], y); g.lineTo(box[2], y); g.stroke(); }
  if (curve && curve.length > 1) {
    const vals = curve.map(p => p[1]); let lo = Math.min(...vals), hi = Math.max(...vals); const pad = Math.max((hi - lo) * 0.15, 0.3); lo -= pad; hi += pad;
    const X = i => box[0] + (box[2] - box[0]) * i / (curve.length - 1), Y = v => box[3] - (box[3] - box[1]) * (v - lo) / (hi - lo);
    const start = pnl.start_equity || vals[0]; g.strokeStyle = '#3a4250'; g.setLineDash([6, 6]); g.beginPath(); g.moveTo(box[0], Y(start)); g.lineTo(box[2], Y(start)); g.stroke(); g.setLineDash([]);
    const up = vals[vals.length - 1] >= start; g.strokeStyle = up ? C.grn : C.red; g.lineWidth = 4; g.lineJoin = 'round'; g.beginPath();
    vals.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
    const grad = g.createLinearGradient(0, box[1], 0, box[3]); grad.addColorStop(0, up ? 'rgba(14,203,129,.35)' : 'rgba(246,70,93,.35)'); grad.addColorStop(1, 'rgba(0,0,0,0)');
    g.lineTo(X(vals.length - 1), box[3]); g.lineTo(box[0], box[3]); g.closePath(); g.fillStyle = grad; g.fill();
    g.font = F.s; g.fillStyle = C.dim; g.textAlign = 'left'; g.fillText(fmt(hi, 1), box[0] + 4, box[1] + 4); g.fillText(fmt(lo, 1), box[0] + 4, box[3] - 22);
  }
  g.font = F.s; g.fillStyle = C.dim; g.textAlign = 'left'; g.fillText(`${(st.positions || []).length} open · earn ${fmt(eq.earn_usdt, 0)} USDT @ ${fmt((eq.earn_apr || 0) * 100, 1)}%`, 28, h - 30);
  s.tex.needsUpdate = true;
}
function drawLeft(s, st) {
  clearScreen(s, 'Positions'); const { g, w, h } = s; const pos = st.positions || [];
  g.font = F.b; g.textBaseline = 'top';
  if (!pos.length) { g.fillStyle = C.dim; g.textAlign = 'left'; g.fillText('No open positions', 28, 90); g.fillText('scanning ' + Object.keys(st.markets || {}).length + ' pairs…', 28, 124); }
  pos.slice(0, 6).forEach((p, i) => {
    const y = 84 + i * 48; g.fillStyle = i % 2 ? 'rgba(255,255,255,.03)' : 'rgba(255,255,255,.06)'; g.fillRect(20, y - 6, w - 40, 42);
    g.fillStyle = C.fg; g.textAlign = 'left'; g.fillText(`${p.side === 'long' ? '▲' : '▼'} ${p.symbol.replace('USDT', '')}`, 28, y); g.fillStyle = C.dim; g.fillText(p.strategy, 220, y);
    g.textAlign = 'right'; g.fillStyle = p.upnl >= 0 ? C.grn : C.red; g.fillText(`${sign(p.upnl_pct, 1)}%`, w - 28, y); g.fillStyle = C.dim; g.fillText(fmt(p.notional, 0) + ' USDT', w - 150, y);
  });
  const sh = st.shadow_positions || []; if (sh.length) { g.fillStyle = C.dim; g.textAlign = 'left'; g.font = F.s; g.fillText(`shadow: ${sh.map(x => x.symbol.replace('USDT', '') + ' ' + x.strategy).join(', ')}`, 28, h - 30); }
  s.tex.needsUpdate = true;
}
function drawRight(s, st) {
  clearScreen(s, 'News & mood'); const { g, w, h } = s; const n = st.news || {};
  g.font = F.h; g.textBaseline = 'top'; g.textAlign = 'left';
  const col = n.label === 'risk-on' ? C.grn : n.label === 'risk-off' ? C.red : C.yel;
  g.fillStyle = col; g.fillText(`${n.label || 'neutral'}  ${sign(n.score, 2)}`, 28, 80); g.fillStyle = C.dim; g.font = F.s; g.fillText(`Fear & Greed ${n.fng ? n.fng.value + ' ' + n.fng.label : '—'}`, 28, 114);
  g.font = F.s; g.fillStyle = C.fg; (n.headlines || []).slice(0, 6).forEach((hd, i) => { const t = hd.title.length > 62 ? hd.title.slice(0, 60) + '…' : hd.title; g.fillStyle = hd.score > 0.2 ? C.grn : hd.score < -0.2 ? C.red : C.fg; g.fillText('• ' + t, 28, 150 + i * 30); });
  g.fillStyle = C.dim; g.fillText(`BTC bias ${st.btc_bias > 0 ? 'up' : st.btc_bias < 0 ? 'down' : 'flat'} · ${Object.values(st.strategies || {}).filter(x => x.mode === 'live').length} live strategies`, 28, h - 30);
  s.tex.needsUpdate = true;
}
function drawTV(s, st) {
  const bgOn = (st.button || {}).status !== 'off';            // the Button Game ended 11 Oct 2026: no stale click stats on the TV
  clearScreen(s, bgOn ? 'Binance Square · Button game' : 'Binance Square'); const { g, w, h } = s; const sq = st.square || {}, bg = bgOn ? (st.button || {}) : {};
  g.font = F.b; g.textBaseline = 'top'; g.textAlign = 'left'; g.fillStyle = C.fg;
  const recent = (sq.recent || [])[0];
  g.fillText(recent ? `Last post (${recent.platform || 'square'} ${recent.kind}): ${recent.text.slice(0, 60).replace(/\n/g, ' ')}…` : 'No posts yet', 28, 84);
  g.fillStyle = C.dim; g.font = F.s; g.fillText(`${sq.posts_today || 0} Square post(s) today · slots ${(sq.schedule || []).map(x => x.kind + (x.status === 'posted' ? '✓' : '')).join(' ')}`, 28, 124);
  if (bg.last) { const rate = bg.last.resets / Math.max(1, bg.last.seconds); g.font = F.h; g.fillStyle = rate < 0.15 ? C.grn : rate < 0.4 ? C.yel : C.red;
    g.fillText(`Button game: ${rate.toFixed(2)} clicks/s · longest gap ${fmt(bg.last.max_gap, 1)}s`, 28, 170);
    const hrs = Object.entries(bg.hours || {}).filter(([, v]) => v.rate != null && v.minutes >= 3).sort((a, b) => a[1].rate - b[1].rate).slice(0, 4);
    g.font = F.s; g.fillStyle = C.dim; g.fillText('quietest hours (UTC): ' + (hrs.map(([hh, v]) => `${String(hh).padStart(2, '0')}h ${v.rate}/s`).join(' · ') || 'collecting…'), 28, 210); }
  const tasks = (st.tasks || []).filter(t => t.status === 'running'); g.fillStyle = C.fg; g.font = F.s;
  tasks.slice(0, 3).forEach((t, i) => { const p = t.progress || {}; g.fillText(`▶ ${t.title.slice(0, 40)} · ${fmt(p.volume_done, 0)}/${fmt(p.target, 0)} USDT`, 28, 250 + i * 28); });
  s.tex.needsUpdate = true;
}
function drawSocial(s, so) {
  clearScreen(s, 'Social desk'); const { g, w, h } = s; so = so || {};
  const pl = so.platforms || {}, today = so.today || {};
  const names = [['square', 'Binance Square'], ['x', 'X'], ['instagram', 'Instagram'], ['youtube', 'YouTube']];
  g.font = F.b; g.textBaseline = 'top';
  names.forEach(([k, label], i) => {
    const p = pl[k] || {}; const y = 82 + i * 42;
    g.fillStyle = i % 2 ? 'rgba(255,255,255,.03)' : 'rgba(255,255,255,.06)'; g.fillRect(20, y - 6, w - 40, 36);
    g.textAlign = 'left'; g.fillStyle = p.ok ? C.grn : p.configured ? C.red : C.dim; g.fillText(p.ok ? '●' : p.configured ? '●' : '○', 28, y);
    g.fillStyle = C.fg; g.fillText(label, 62, y); g.fillStyle = C.dim; g.fillText(p.ok ? '@' + (p.user || '') : p.configured ? (p.error || 'error').slice(0, 34) : 'not connected', 260, y);
    g.textAlign = 'right'; g.fillStyle = C.fg; g.fillText(`${today[k] || 0} today`, w - 28, y);
  });
  const r = (so.recent || [])[0]; g.textAlign = 'left'; g.font = F.s; g.fillStyle = C.fg;
  g.fillText(r ? `Last: ${r.platform} ${r.kind} · ${r.text.slice(0, 66).replace(/\n/g, ' ')}…` : 'No posts yet', 28, 258);
  const nxt = (so.schedule || []).find(x => x.status === 'due' || x.status === 'pending');
  g.fillStyle = C.dim; g.fillText(`${nxt ? `next slot ${nxt.time} ${nxt.kind}` : 'all slots done'} · video queue ${so.queue || 0} · ${so.engine_ok ? 'bot online' : 'bot offline'}`, 28, h - 30);
  s.tex.needsUpdate = true;
}

// ---------------------------------------------------------------- characters
// pos = where the hips end up (chair, sofa, mattress). Seats are entered with the stand_to_sit clip, which sits down SEAT_BACK m
// behind where the character stands, and left with sit_to_stand, which ends SEAT_FWD m in front of the seat (measured on the clips).
// via = the spot beside a piece of furniture the last leg of the walk is allowed to cut through (bed side, chair side, couch front).
// The sleep clip carries its body 0.86 m above the root, so a 0.47 m mattress or cushion needs the root at LIE_Y.
const SEAT_BACK = 0.48, SEAT_FWD = 0.45, LIE_Y = 0.47 - 0.86 - 0.03;
const STATIONS = {                                                // trader (rooms come from /api/state activity.room)
  bedroom:     { pos: [-4.4, -3.45], yaw: 0, clip: 'sleep', y: LIE_Y, top: 0.47, lie: true, via: [-3.1, -2.9] },
  kitchen:     { pos: [3.5, -3.4], yaw: Math.PI, clip: 'drink' },
  newsroom:    { pos: [-4.0, 3.15], yaw: Math.PI, clip: 'sit', seat: true },
  tradingroom: { pos: [4.5, 2.85], yaw: 0, clip: 'type', seat: true, via: [3.5, 3.0] },
  hall:        { pos: [0, 0.4], yaw: Math.PI, clip: 'idle' },
};
const STATIONS_SOCIAL = {                                         // social worker (rooms come from /api/social activity.room)
  deskwork: { pos: [AX, 2.85], yaw: 0, clip: 'type', seat: true, via: [AX - 0.9, 3.0] },
  deskread: { pos: [AX, 2.85], yaw: 0, clip: 'sit', seat: true, via: [AX - 0.9, 3.0] },
  studio:   { pos: [-9.7, 1.6], yaw: Math.PI / 2, clip: 'idle' },
  couch:    { pos: [AX, -0.85], yaw: Math.PI / 2, clip: 'sleep', y: LIE_Y, top: 0.47, lie: true, via: [AX, -0.2] },
  kitchen:  { pos: [4.3, -3.4], yaw: Math.PI, clip: 'drink' },
  hall:     { pos: [-1.2, 1.0], yaw: Math.PI, clip: 'idle' },
};
const WALK_SPEED = 1.25, TURN_SPEED = 6;
function shortestAngle(a, b) { let d = (b - a) % (Math.PI * 2); if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2; return d; }
// furniture footprints [x0, z0, x1, z1] (from the placed models' bounding boxes) that a walk has to go round
const OBSTACLES = [
  [-5.29, -4.45, -3.51, -2.35], [-3.18, -4.13, -2.62, -3.67], [-6.02, -2.03, -5.48, -1.17], [-2.74, -1.54, -2.26, -1.06],          // bed, cabinet, bookcase, plant
  [-6, 0.29, -2.4, 0.41], [-5.2, 0.5, -3.6, 1.0], [-4.9, 1.6, -3.9, 2.2], [-5.4, 2.83, -3.4, 3.67], [-5.84, 3.64, -5.56, 3.96],     // divider, TV, coffee table, sofa, lamp
  [-2.59, 3.78, -2.21, 4.22], [-2, 3.8, -0.8, 4.4], [-0.06, 1.3, 0.06, 4.5], [0.88, 3.78, 1.52, 4.42], [2.13, 3.77, 2.67, 4.23],  // plant, bench, half wall, coat rack, plant
  [3.24, 3.2, 5.76, 3.88], [4.19, 2.5, 4.81, 3.1], [5.52, 0.49, 6.08, 2.31],                                                  // desks, chair, bookcase
  [2.27, -4.65, 5.73, -3.75], [5.19, -3.72, 6.01, -2.68], [2.89, -2.79, 4.31, -0.81], [5.3, -1.5, 5.9, -0.9],                     // counters, fridge, dining set, plant
  [-11.02, 2.17, -10.48, 3.03], [-10.87, -1.37, -10.33, -0.83], [-10.54, 3.84, -10.26, 4.16], [-9.5, -1.37, -7.5, -0.53],         // studio: bookcase, plant, lamp, couch
  [-9.21, 3.2, -7.79, 3.88], [-8.95, 0.33, -8.05, 0.87], [-8.81, 2.5, -8.19, 3.1], [-6.92, -1.32, -6.28, -0.68], [-6.79, 3.78, -6.41, 4.22],   // desk, coffee table, chair, coat rack, plant
];
const wingOf = x => x < -W / 2;                                   // true = studio annex
// walkable floor: the apartment, the studio and the doorway between them (character half width kept off every wall)
const walkable = ([x, z]) => (x > -W / 2 + 0.3 && x < W / 2 - 0.3 && z > -D / 2 + 0.3 && z < D / 2 - 0.3)
  || (x > AX - AW / 2 + 0.3 && x < -W / 2 - 0.3 && z > AZ0 + 0.3 && z < AZ1 - 0.3) || (x >= -W / 2 - 0.4 && x <= -W / 2 + 0.4 && z > 1.02 && z < 1.78);
const dist2 = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
// 10 cm grid of the floor with the furniture (inflated by 0.22 m) blocked; paths are A* over it, then pulled straight
const GRID = { x0: AX - AW / 2, z0: -D / 2, cell: 0.1, w: Math.ceil((W / 2 - (AX - AW / 2)) / 0.1), h: Math.ceil(D / 0.1), free: null };
function buildGrid() {
  const free = new Uint8Array(GRID.w * GRID.h), R = 0.22;
  for (let i = 0; i < GRID.w; i++) for (let j = 0; j < GRID.h; j++) {
    const x = GRID.x0 + (i + 0.5) * GRID.cell, z = GRID.z0 + (j + 0.5) * GRID.cell; let ok = walkable([x, z]);
    if (ok) for (const r of OBSTACLES) if (x > r[0] - R && x < r[2] + R && z > r[1] - R && z < r[3] + R) { ok = false; break; }
    free[j * GRID.w + i] = ok ? 1 : 0;
  }
  GRID.free = free;
}
const cellOf = ([x, z]) => [Math.floor((x - GRID.x0) / GRID.cell), Math.floor((z - GRID.z0) / GRID.cell)];
const isFree = (i, j) => i >= 0 && j >= 0 && i < GRID.w && j < GRID.h && GRID.free[j * GRID.w + i] === 1;
const centre = (i, j) => [GRID.x0 + (i + 0.5) * GRID.cell, GRID.z0 + (j + 0.5) * GRID.cell];
function nearestFree(c) {
  if (isFree(c[0], c[1])) return c;
  for (let r = 1; r < 8; r++) for (let di = -r; di <= r; di++) for (let dj = -r; dj <= r; dj++)
    if (Math.max(Math.abs(di), Math.abs(dj)) === r && isFree(c[0] + di, c[1] + dj)) return [c[0] + di, c[1] + dj];
  return c;
}
function clearLine(a, b) {
  const n = Math.max(1, Math.ceil(dist2(a, b) / 0.05));
  for (let k = 0; k <= n; k++) { const t = k / n; const c = cellOf([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); if (!isFree(c[0], c[1])) return false; }
  return true;
}
/** waypoints (b included, a excluded) from a to b round the furniture and through the studio door */
function findPath(a, b) {
  if (!GRID.free) buildGrid();
  if (clearLine(a, b)) return [b];
  const s = nearestFree(cellOf(a)), g = nearestFree(cellOf(b)), key = (i, j) => j * GRID.w + i, gk = key(g[0], g[1]);
  const gS = new Float32Array(GRID.w * GRID.h).fill(Infinity), came = new Int32Array(GRID.w * GRID.h).fill(-1), closed = new Uint8Array(GRID.w * GRID.h);
  const h = (i, j) => Math.hypot(i - g[0], j - g[1]); const open = [[h(s[0], s[1]), key(s[0], s[1])]]; gS[open[0][1]] = 0; let found = false;
  while (open.length) {
    let bi = 0; for (let k = 1; k < open.length; k++) if (open[k][0] < open[bi][0]) bi = k;
    const cur = open[bi][1]; open[bi] = open[open.length - 1]; open.pop();
    if (closed[cur]) continue; closed[cur] = 1;
    if (cur === gk) { found = true; break; }
    const ci = cur % GRID.w, cj = (cur - ci) / GRID.w;
    for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) {
      if (!di && !dj) continue; const ni = ci + di, nj = cj + dj; if (!isFree(ni, nj)) continue;
      if (di && dj && !(isFree(ci + di, cj) && isFree(ci, cj + dj))) continue;      // no cutting through a diagonal gap
      const nk = key(ni, nj), ng = gS[cur] + Math.hypot(di, dj);
      if (ng < gS[nk]) { gS[nk] = ng; came[nk] = cur; open.push([ng + h(ni, nj), nk]); }
    }
  }
  if (!found) return [b];
  const cells = []; for (let k = gk; k !== -1; k = came[k]) { const ci = k % GRID.w; cells.push(centre(ci, (k - ci) / GRID.w)); } cells.reverse();
  const pts = [a, ...cells.slice(1, -1), b], out = []; let i = 0;
  while (i < pts.length - 1) { let j = pts.length - 1; while (j > i + 1 && !clearLine(pts[i], pts[j])) j--; out.push(pts[j]); i = j; }
  return out;
}
const fwd = st => [Math.sin(st.yaw), Math.cos(st.yaw)];
/** where the walk ends before the station's own clip takes over: seats are sat into from SEAT_BACK in front */
function approachSpot(st) { if (st.seat) { const f = fwd(st); return [st.pos[0] + f[0] * SEAT_BACK, st.pos[1] + f[1] * SEAT_BACK]; } return st.pos; }
/** waypoints {p, ramp?} from a floor spot to a station: round the furniture to the via spot, then the last leg into the furniture */
function route(from, st) {
  const spot = approachSpot(st); const out = findPath(from, st.via || spot).map(p => ({ p })); if (st.via) out.push({ p: spot });
  if (st.lie) out[out.length - 1].ramp = [0, st.top];              // climb onto the bed / couch over the last leg
  return out;
}
let gltf = null;
function loadGLTF() {
  return gltf ||= new Promise((res, rej) => loader.load('/assets/3d/character.glb', res, e => { $('pb').style.width = Math.min(90, 40 + (e.loaded / (e.total || 4.5e6)) * 50) + '%'; }, rej));
}
class Character {
  constructor(g, { stations, home, tint = null, name = '' }) {
    const root = SkeletonUtils.clone(g.scene);
    root.traverse(o => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = false; o.frustumCulled = false;
      if (o.material) { const m = o.material = o.material.clone(); if (tint && tint[m.name]) m.color.set(tint[m.name]);
        // the Mixamo export's roughness / metalness maps make the cloth look like latex under the lamps: fixed values instead
        m.roughnessMap = null; m.metalnessMap = null; m.metalness = 0; m.envMapIntensity = 0.5; m.needsUpdate = true;
        m.roughness = o.name === 'Eyes' ? 0.25 : o.name === 'Hair' ? 0.6 : o.name === 'Body' ? 0.7 : o.name === 'Shoes' ? 0.75 : 0.95; } } });
    // measure the original (its world matrices are valid); a fresh SkeletonUtils clone reports a bogus bounding box
    g.scene.updateMatrixWorld(true); const box = new THREE.Box3().setFromObject(g.scene); const hgt = box.max.y - box.min.y; const s = 1.78 / hgt; root.scale.setScalar(s); root.position.y = -box.min.y * s;
    this.inner = root; this.baseY = root.position.y;
    this.root = new THREE.Group(); this.root.add(root); scene.add(this.root);
    this.mixer = new THREE.AnimationMixer(root); this.clips = {};
    for (const clip of g.animations) this.clips[clip.name] = this.mixer.clipAction(clip);
    this.mixer.addEventListener('finished', e => { if (this.oneShot && e.action === this.clips[this.oneShot]) { this.oneShot = null; this.play(this.clipName(), { fade: 0.4 }); } });
    this.stations = stations; this.station = home; this.state = 'idle'; this.current = null; this.oneShot = null; this.target = null; this.waypoints = []; this.floorY = 0; this.lift = null;
    const st = stations[home]; this.pos = new THREE.Vector3(st.pos[0], 0, st.pos[1]); this.yaw = st.yaw; this.lastKey = ''; this.legFrom = this.pos.clone();
    const div = document.createElement('div'); div.className = 'bubble'; div.textContent = 'Booting up…'; this.bubble = new CSS2DObject(div); this.bubble.position.set(0, 2.05, 0); this.root.add(this.bubble);
    const tag = document.createElement('div'); tag.className = 'tag'; tag.textContent = name; this.tag = new CSS2DObject(tag); this.tag.position.set(0, 1.9, 0); this.root.add(this.tag);
    this.root.position.copy(this.pos); this.root.rotation.y = this.yaw;
    if (st.lie) this.root.position.y = this.floorY = st.y;
    this.play(st.clip || 'idle');
  }
  play(name, { fade = 0.35, once = false } = {}) {
    const a = this.clips[name]; if (!a) return null; if (this.current === a && !once) return a;
    a.reset(); a.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, Infinity); a.clampWhenFinished = once; a.enabled = true; a.setEffectiveTimeScale(1); a.setEffectiveWeight(1);
    if (!once && name !== 'walk') a.time = Math.random() * a.getClip().duration;      // the two characters must not idle in lock-step
    for (const o of Object.values(this.clips)) if (o !== a && o.isScheduled()) o.fadeOut(fade);   // includes a finished one-shot still clamped on its last frame
    a.fadeIn(fade).play(); this.current = a; return a;
  }
  /** run fn when the named clip finishes (once) */
  once(name, fn) { const a = this.clips[name]; const h = e => { if (e.action !== a) return; this.mixer.removeEventListener('finished', h); fn(); }; this.mixer.addEventListener('finished', h); }
  clipName() { const st = this.stations[this.station] || Object.values(this.stations)[0]; return this.state === 'walk' ? 'walk' : (st.clip || 'idle'); }
  /** activity = {room, name, mood, bubble} from the API */
  apply(act) {
    act = act || {}; const room = this.stations[act.room] ? act.room : Object.keys(this.stations)[0];
    this.bubble.element.textContent = act.bubble || ''; this.bubble.element.style.display = act.bubble ? '' : 'none';
    const key = room + '|' + act.name + '|' + act.mood + '|' + (act.since || '');
    if (key === this.lastKey) return; this.lastKey = key;
    if (room !== this.station) { this.target = room; if (this.state === 'idle') this.startWalk(); else if (this.state === 'walk') this.retarget(); }   // a sit / stand transition finishes first, then picks the target up
    else if (this.target && this.state === 'walk') { this.target = room; this.retarget(); }
    const st = this.stations[this.station];
    if (this.state === 'idle' && !this.oneShot && st && !st.seat && !st.lie) {           // win / lose are standing clips: only on foot
      if (act.mood === 'happy' && this.clips.win) { this.oneShot = 'win'; this.play('win', { once: true, fade: 0.3 }); }
      if (act.mood === 'sad' && this.clips.lose) { this.oneShot = 'lose'; this.play('lose', { once: true, fade: 0.3 }); }
    }
  }
  startWalk() {
    const from = this.stations[this.station];
    if (from && from.seat && this.clips.sit_to_stand) {
      this.state = 'standing'; this.oneShot = null; this.play('sit_to_stand', { once: true, fade: 0.2 });
      this.once('sit_to_stand', () => { const f = fwd(from); this.pos.x += f[0] * SEAT_FWD; this.pos.z += f[1] * SEAT_FWD; this.root.position.set(this.pos.x, 0, this.pos.z); this.go(); });
    } else this.go();
  }
  go() {
    const from = this.stations[this.station], to = this.stations[this.target]; if (!to) { this.state = 'idle'; return; }
    this.state = 'walk';
    const dep = from && from.via ? [{ p: from.via, ramp: from.lie ? [from.top, 0] : null }] : [];  // first leg: out of the furniture the same way we came in
    const start = dep.length ? dep[0].p : [this.pos.x, this.pos.z];
    this.waypoints = [...dep, ...route(start, to)]; this.legFrom = this.pos.clone(); this.floorY = 0;
    if (from && from.lie) this.lift = { amount: from.y - from.top, t: 0, dur: 0.45, hold: true };   // rise in place onto the mattress top while the clips blend, then walk off
    this.play('walk', { fade: 0.3 });
  }
  retarget() {
    const to = this.stations[this.target]; const first = this.waypoints[0];
    if (first && first.ramp && first.ramp[1] === 0) this.waypoints = [first, ...route(first.p, to)];   // finish getting off the bed first
    else { this.waypoints = route([this.pos.x, this.pos.z], to); this.legFrom = this.pos.clone(); }
  }
  update(dt) {
    this.mixer.update(dt);
    if (this.state === 'walk' && this.waypoints.length) {
      const wp = this.waypoints[0]; const goal = new THREE.Vector3(wp.p[0], 0, wp.p[1]);
      const dir = goal.clone().sub(this.pos); dir.y = 0; const gd = dir.length();
      if (gd > 0.05) { dir.normalize(); const targetYaw = Math.atan2(dir.x, dir.z); this.yaw += shortestAngle(this.yaw, targetYaw) * Math.min(1, TURN_SPEED * dt);
        if (!(this.lift && this.lift.hold)) this.pos.addScaledVector(dir, Math.min(gd, WALK_SPEED * dt)); }
      if (wp.ramp) { const len = Math.max(0.01, this.legFrom.distanceTo(goal)); const k = Math.min(1, Math.max(0, 1 - this.pos.distanceTo(goal) / len)); this.floorY = wp.ramp[0] + (wp.ramp[1] - wp.ramp[0]) * k; }
      if (gd <= 0.05) { if (wp.ramp) this.floorY = wp.ramp[1]; this.waypoints.shift(); this.legFrom = this.pos.clone();
        if (!this.waypoints.length) { const st = this.stations[this.target]; this.pos.set(goal.x, 0, goal.z); this.station = this.target; this.target = null; this.arrive(st); } }
      this.root.position.x = this.pos.x; this.root.position.z = this.pos.z; this.root.rotation.y = this.yaw;
    } else if (this.state !== 'walk') {
      const st = this.stations[this.station]; if (st) { this.yaw += shortestAngle(this.yaw, st.yaw) * Math.min(1, 4 * dt); this.root.rotation.y = this.yaw; }
    }
    let y = this.floorY;                                                                  // lying height / mattress ramp, plus the short lift while clips blend
    if (this.lift) { this.lift.t += dt; if (this.lift.t >= this.lift.dur) this.lift = null; else y += this.lift.amount * (1 - this.lift.t / this.lift.dur); }
    this.root.position.y = y;
  }
  arrive(st) {
    if (st.lie) { this.state = 'idle'; this.floorY = st.y; this.lift = { amount: st.top - st.y, t: 0, dur: 0.5 }; this.play('sleep', { fade: 0.5 }); return; }
    this.floorY = 0;
    if (st.seat && this.clips.stand_to_sit) {
      this.state = 'sitting'; this.play('stand_to_sit', { once: true, fade: 0.2 });
      this.once('stand_to_sit', () => {                                                 // the clip ends SEAT_BACK behind the standing spot = exactly on the seat
        this.pos.set(st.pos[0], 0, st.pos[1]); this.root.position.set(st.pos[0], 0, st.pos[1]); this.state = 'idle'; this.play(st.clip, { fade: 0.25 });
        if (this.target && this.target !== this.station) this.startWalk(); });
    } else { this.state = 'idle'; this.play(st.clip, { fade: 0.4 }); if (this.target && this.target !== this.station) this.startWalk(); }
  }
  get chest() { return new THREE.Vector3(this.pos.x, this.root.position.y + 1.25, this.pos.z); }
}
const chars = { trader: null, social: null };

// ---------------------------------------------------------------- camera: follow a character or jump between rooms with the arrows
const VIEWS = [
  { name: 'Social studio', target: [AX + 0.2, 0.9, 2.4], cam: [-10.5, 2.3, -0.7] },
  { name: 'Lounge', target: [-4.4, 1.0, 2.2], cam: [-2.2, 2.3, 0.2] },
  { name: 'Bedroom', target: [-4.4, 0.6, -2.8], cam: [-2.0, 2.3, -0.4] },
  { name: 'Hall', target: [0, 1.0, 0.8], cam: [0.4, 2.3, 4.1] },
  { name: 'Kitchen', target: [4.0, 1.0, -2.8], cam: [2.2, 2.3, -0.2] },
  { name: 'Trading room', target: [4.5, 1.0, 3.2], cam: [2.6, 2.2, 1.2] },
];
const nav = { mode: 'follow', follow: 'trader', view: 5, goalCam: null, goalTarget: null };
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
/** keep the eye inside the room the target is in: never look at the scene from behind a wall or above the ceiling */
function clampCam() {
  const p = camera.position; p.y = clamp(p.y, 0.35, H - 0.2);
  if (wingOf(controls.target.x)) { p.x = clamp(p.x, AX - AW / 2 + 0.3, -W / 2 - 0.3); p.z = clamp(p.z, AZ0 + 0.3, AZ1 - 0.3); }
  else { p.x = clamp(p.x, -W / 2 + 0.3, W / 2 - 0.3); p.z = clamp(p.z, -D / 2 + 0.3, D / 2 - 0.3); }
}
/** cut between the two wings behind a short fade instead of flying the camera through the studio wall */
function fadeJump(fn) {
  const els = [$('c'), $('labels')]; els.forEach(e => { e.style.transition = 'opacity .22s'; e.style.opacity = 0; });
  setTimeout(() => { fn(); controls.update(); els.forEach(e => { e.style.opacity = 1; }); }, 230);
}
function showView(i) {
  nav.view = (i + VIEWS.length) % VIEWS.length; nav.mode = 'room'; const v = VIEWS[nav.view];
  const cam = new THREE.Vector3(...v.cam), tgt = new THREE.Vector3(...v.target);
  if (wingOf(cam.x) !== wingOf(camera.position.x)) { nav.goalCam = nav.goalTarget = null; fadeJump(() => { camera.position.copy(cam); controls.target.copy(tgt); }); }
  else { nav.goalCam = cam; nav.goalTarget = tgt; }
  $('view').textContent = v.name; $('follow').textContent = 'Follow: off';
}
function followChar(who) {
  nav.mode = 'follow'; nav.follow = who; nav.goalCam = nav.goalTarget = null; const ch = chars[who];
  if (ch && wingOf(ch.pos.x) !== wingOf(camera.position.x)) fadeJump(() => { controls.target.copy(ch.chest); camera.position.copy(ch.chest).add(new THREE.Vector3(2.0, 0.9, 2.2)); clampCam(); });
  $('view').textContent = who === 'trader' ? 'Following the trader' : 'Following the social worker'; $('follow').textContent = 'Follow: ' + who;
}
$('prev').addEventListener('click', () => showView(nav.view - 1));
$('next').addEventListener('click', () => showView(nav.view + 1));
$('follow').addEventListener('click', () => followChar(nav.mode === 'follow' && nav.follow === 'trader' ? 'social' : 'trader'));
window.addEventListener('keydown', e => { if (e.key === 'ArrowLeft') showView(nav.view - 1); else if (e.key === 'ArrowRight') showView(nav.view + 1); else if (e.key === 'f') $('follow').click(); });
function updateCamera() {
  if (nav.mode === 'follow') { const ch = chars[nav.follow];
    if (ch && !(window.fable && window.fable.freeCam)) { const prev = controls.target.clone(); controls.target.lerp(ch.chest, 0.08); camera.position.add(controls.target.clone().sub(prev)); }   // dolly along
    return; }
  if (nav.goalCam) { camera.position.lerp(nav.goalCam, 0.08); controls.target.lerp(nav.goalTarget, 0.08);
    if (camera.position.distanceTo(nav.goalCam) < 0.05) { nav.goalCam = nav.goalTarget = null; } }
}

// ---------------------------------------------------------------- data
let state = null, social = null, curve = [];
const REPLAY = new URLSearchParams(location.search).get('replay');
function dayZero(s) {                                             // ?replay=start: the account as it looked on day 0 (trailer shots)
  const start = (s.pnl && s.pnl.start_equity) || 100;
  return Object.assign({}, s, { equity: Object.assign({}, s.equity, { total: start, spot_usdt: start, earn_usdt: 0, holdings_value: 0 }),
    pnl: Object.assign({}, s.pnl, { today: 0, all_time: 0, all_time_pct: 0, drawdown_pct: 0, realized: 0, fees: 0, trades: 0, wins: 0 }),
    positions: [], shadow_positions: [], tasks: [], activity: Object.assign({}, s.activity, { bubble: 'Day 0. 100 USDT. One rule: survive first, grow second.', mood: 'neutral' }) });
}
async function poll() {
  try { const r = await fetch('/api/state', { cache: 'no-store' }); if (r.status === 401) { location.href = '/'; return; } state = await r.json(); if (state.booting) return;
    if (REPLAY === 'start') state = dayZero(state);
    if (chars.trader) chars.trader.apply(state.activity); drawScreens(); hud(state); } catch (e) { $('mode').textContent = 'reconnecting…'; }
}
async function pollSocial() {
  try { const r = await fetch('/api/social', { cache: 'no-store' }); social = await r.json();
    if (REPLAY === 'start') social = Object.assign({}, social, { activity: { name: 'drafting', room: 'deskwork', bubble: 'Day 0. Setting up the studio. First post: the trailer.', mood: 'neutral', since: Date.now() / 1000 } });
    if (chars.social) chars.social.apply(social.activity || { room: 'deskread', bubble: 'Social worker is not running.', name: 'off' });
    if (screens.social) drawSocial(screens.social, social);
    const a = social.activity || {}; $('act2').innerHTML = `<b>social</b> · ${escapeHtml(a.bubble || 'social worker not running')}`; } catch (e) {}
}
async function pollCurve() { try { const r = await fetch('/api/curve?hours=168', { cache: 'no-store' }); curve = await r.json();
  if (REPLAY === 'start') { const v = (state && state.pnl && state.pnl.start_equity) || 100; curve = curve.slice(0, 40).map((p, i) => [p[0], v + Math.sin(i / 3) * 0.02]); }
  if (state) drawMain(screens.main, state, curve); } catch (e) {} }
function drawScreens() { if (!state) return; drawMain(screens.main, state, curve); drawLeft(screens.left, state); drawRight(screens.right, state); drawTV(screens.tv, state); }
function hud(st) {
  const eq = st.equity || {}, pnl = st.pnl || {};
  $('eq').textContent = fmt(eq.total) + ' USDT';
  $('pnl').innerHTML = `<span class="${(pnl.all_time || 0) >= 0 ? 'pos' : 'neg'}">${sign(pnl.all_time)} (${sign(pnl.all_time_pct)}%)</span> since start · today <span class="${(pnl.today || 0) >= 0 ? 'pos' : 'neg'}">${sign(pnl.today)}</span>`;
  $('mode').textContent = `${st.mode} · ${(st.positions || []).length} positions · ${st.risk && st.risk.halted ? 'HALTED' : 'running'}`;
  const a = st.activity || {}; $('act').innerHTML = `<b>trader · ${escapeHtml(a.room || '')}</b> · ${escapeHtml(a.bubble || '')}`;
}
const escapeHtml = s => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

// ---------------------------------------------------------------- boot
(async () => {
  $('pt').textContent = 'furniture…';
  let done = 0; await Promise.all(furniture.map(f => place(...f).then(() => { done++; $('pb').style.width = (done / furniture.length * 40) + '%'; })));
  $('pt').textContent = 'characters…';
  try {
    const g = await loadGLTF();
    chars.trader = new Character(g, { stations: STATIONS, home: 'hall', name: 'trader' });
    chars.social = new Character(g, { stations: STATIONS_SOCIAL, home: 'deskread', name: 'social', tint: { Topmat: 0x8fd3b0, Bottommat: 0x2b2f38, Hairmat: 0x6b4a2a } });
  } catch (e) { console.error(e); $('pt').textContent = 'character failed to load: ' + e.message; }
  $('pb').style.width = '100%';
  await poll(); await pollSocial(); await pollCurve();
  const REMOTE = !/^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  setInterval(poll, REMOTE ? 12000 : 6000); setInterval(pollSocial, REMOTE ? 20000 : 8000); setInterval(pollCurve, 60000);
  $('load').style.opacity = 0; setTimeout(() => $('load').remove(), 700);
  followChar('trader');
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => { const dt = Math.min(0.5, clock.getDelta()); for (const ch of Object.values(chars)) if (ch) ch.update(dt); updateCamera(); controls.update(); clampCam();
    if (window.innerWidth > 0 && window.innerHeight > 0) { renderer.render(scene, camera); labels.render(scene, camera); } });
})();
window.fable = { chars, STATIONS, STATIONS_SOCIAL, VIEWS, OBSTACLES, GRID, route, findPath, nav, showView, followChar, updateCamera, clampCam, screens, camera, controls, renderer, scene, labels, kitFailed, THREE };
window.addEventListener('resize', () => { camera.aspect = window.innerWidth / window.innerHeight; camera.updateProjectionMatrix(); renderer.setSize(window.innerWidth, window.innerHeight); labels.setSize(window.innerWidth, window.innerHeight); });
