/* Nigeria as a model on a table: real roads, rivers and hills, with lorries on it.
   One unit is a tenth of a degree. x goes east, z goes south, y goes up. */
import * as THREE from 'three';
import { MapControls } from 'three/addons/controls/MapControls.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { at, stoppedFor, dist } from './engine.js';

const LON = 8.7, LAT = 9.05, S = 10, SX = S * Math.cos(9 * Math.PI / 180), DEEP = -5;
const X = (lon) => (lon - LON) * SX, Z = (lat) => (LAT - lat) * S;
const lerp = (a, b, k) => a + (b - a) * k, clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const LORRY = ['#d8322a', '#f2b21b', '#1f6fd6', '#f4f4ef', '#138a5b', '#e8662a', '#7b3fa0', '#25a7b8'];
export const color = (i) => LORRY[i % LORRY.length];

/* Sky by the hour in Lagos: [hour, top, bottom, sunlight colour, sun strength, soft light strength] */
const SKY = [[0, '#0b1530', '#1b2c55', '#9db4ee', .75, 1], [5, '#1c2750', '#58507c', '#a5b5ee', .8, .95], [6.3, '#7fa6cf', '#ffc59a', '#ffb27a', 1.9, 1.1],
  [8.5, '#8cc4e8', '#dcecf0', '#fff2dc', 2.6, 1.5], [15, '#86bfe6', '#dfeef0', '#fff4e2', 2.7, 1.5], [18, '#7e8fc4', '#ffab78', '#ff9a55', 2.1, 1.1],
  [19.4, '#27305e', '#8b5a7f', '#b894d8', .9, .95], [21, '#0b1530', '#1b2c55', '#9db4ee', .75, 1], [24, '#0b1530', '#1b2c55', '#9db4ee', .75, 1]];
const mix = new THREE.Color();
export function sky(t) {
  const h = ((t + 3600) % 86400) / 3600; let i = 1; while (SKY[i][0] < h) i++;
  const a = SKY[i - 1], b = SKY[i], k = (h - a[0]) / (b[0] - a[0]), c = (n) => '#' + mix.set(a[n]).lerp(new THREE.Color(b[n]), k).getHexString();
  return { hour: h, top: c(1), bottom: c(2), sun: c(3), power: lerp(a[4], b[4], k), soft: lerp(a[5], b[5], k), night: clamp(h < 12 ? (6.6 - h) / 1.2 : (h - 18.4) / 1.2) };
}

export function canDraw3D() { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2')); } catch { return false; } }

export class Scene {
  constructor(box, net, data, { controls = false, pad = {}, onTap, labels = 14 } = {}) {
    this.box = box; this.net = net; this.data = data; this.pad = { l: 0, r: 0, t: 0, b: 0, ...pad }; this.onTap = onTap; this.trucks = []; this.floods = new Map(); this.falling = []; this.time = 0;
    this.still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const r = this.gl = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    this.dpr = Math.min(devicePixelRatio || 1, 2); r.setPixelRatio(this.dpr); r.toneMapping = THREE.NoToneMapping;
    r.domElement.className = 'gl'; r.domElement.setAttribute('aria-hidden', 'true'); box.append(r.domElement);
    this.over = Object.assign(document.createElement('div'), { className: 'pins', ariaHidden: 'true' }); box.append(this.over);
    this.scene = new THREE.Scene(); this.cam = new THREE.PerspectiveCamera(32, 1, 1, 900);
    this.sun = new THREE.DirectionalLight('#fff', 2.5); this.soft = new THREE.HemisphereLight('#dfefff', '#8a5a44', 1.5); this.scene.add(this.sun, this.soft);
    this.land(); this.roads(); this.towns(labels); this.lorries(); this.waters(); this.line = this.ribbonMesh('#ffd21f', .42, .5); this.ghost = this.ribbonMesh('#d8322a', .3, .4); this.ghost.material.transparent = true;
    this.look = new THREE.Vector3(0, 0, 0); this.far = 1; this.turn = 0;
    if (controls) {
      const c = this.controls = new MapControls(this.cam, r.domElement); c.enableDamping = !this.still; c.dampingFactor = .12; c.maxPolarAngle = 1.15; c.minPolarAngle = .1; c.minDistance = 30; c.maxDistance = 330; c.zoomSpeed = 1.1; c.screenSpacePanning = false;
      c.addEventListener('change', () => { const t = c.target; t.x = clamp(t.x, -62, 62); t.z = clamp(t.z, -50, 48); t.y = 0; });
    }
    this.tapping(); new ResizeObserver(() => this.size()).observe(box); this.size();
    this.seen = true; new IntersectionObserver(([e]) => { this.seen = e.isIntersecting; }).observe(box);
  }

  high(lon, lat) {
    const { box: [x0, y0, x1, y1], w, h, d } = this.data.height, u = clamp((lon - x0) / (x1 - x0)) * (w - 1), v = clamp((y1 - lat) / (y1 - y0)) * (h - 1), i = Math.min(w - 2, u | 0), j = Math.min(h - 2, v | 0), a = u - i, b = v - j, g = (p, q) => d[q * w + p];
    return Math.max(0, (g(i, j) * (1 - a) + g(i + 1, j) * a) * (1 - b) + (g(i, j + 1) * (1 - a) + g(i + 1, j + 1) * a) * b - 3) * .078;
  }

  land() {
    const { land, states, rivers } = this.data, B = [2.5, 4.1, 14.8, 14.0], W = 1536, H = Math.round(W * (B[3] - B[1]) / (B[2] - B[0]));
    const c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d');
    const px = (lon, lat) => [(lon - B[0]) / (B[2] - B[0]) * W, (B[3] - lat) / (B[3] - B[1]) * H];
    const path = (flat) => { g.beginPath(); for (let i = 0; i < flat.length; i += 2) g.lineTo(...px(flat[i], flat[i + 1])); };
    path(land); g.closePath(); g.save(); g.clip();
    // The country's own colours: mangrove and rainforest in the south, savanna in the middle, Sahel sand in the north
    const v = g.createLinearGradient(0, H, 0, 0); [[0, '#1d5a3c'], [.16, '#2f7a45'], [.34, '#5f9a4a'], [.52, '#9aa84f'], [.72, '#c9a55a'], [1, '#dcb978']].forEach(([k, s]) => v.addColorStop(k, s)); g.fillStyle = v; g.fillRect(0, 0, W, H);
    let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 5200; i++) { const x = rnd() * W, y = rnd() * H, north = 1 - y / H; g.fillStyle = rnd() < .5 ? `rgba(160,72,38,${.05 + .1 * north})` : `rgba(20,70,40,${.12 - .08 * north})`; g.beginPath(); g.ellipse(x, y, 4 + rnd() * 26, 3 + rnd() * 12, rnd() * 3, 0, 7); g.fill(); }
    const { box: [x0, y0, x1, y1], w, h, d } = this.data.height; // hills go bare and red
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) { const e = d[j * w + i]; if (e > 26) { const [x, y] = px(x0 + i / (w - 1) * (x1 - x0), y1 - j / (h - 1) * (y1 - y0)); g.fillStyle = `rgba(150,82,52,${Math.min(.28, (e - 26) / 150)})`; g.beginPath(); g.arc(x, y, 17, 0, 7); g.fill(); } }
    g.strokeStyle = 'rgba(255,255,255,.34)'; g.lineWidth = 1.6; g.setLineDash([7, 6]); for (const s of states) for (const ring of s.slice(1)) { path(ring); g.stroke(); } g.setLineDash([]);
    g.lineJoin = g.lineCap = 'round'; for (const [big, r] of rivers) { path(r); g.strokeStyle = '#2f86c9'; g.lineWidth = big ? 9 : 3; g.stroke(); if (big) { g.strokeStyle = '#6bb8ea'; g.lineWidth = 3.4; g.stroke(); } }
    g.restore(); path(land); g.closePath(); g.strokeStyle = 'rgba(255,246,224,.55)'; g.lineWidth = 2.2; g.stroke();
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
    const nx = 150, nz = 120, geo = new THREE.PlaneGeometry(1, 1, nx, nz), p = geo.attributes.position, uv = geo.attributes.uv;
    for (let i = 0; i < p.count; i++) { const lon = lerp(B[0], B[2], uv.getX(i)), lat = lerp(B[1], B[3], uv.getY(i)); p.setXYZ(i, X(lon), this.high(lon, lat), Z(lat)); }
    geo.computeVertexNormals(); this.ground = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ map: tex, alphaTest: .5 })); this.scene.add(this.ground);
    const pos = [], col = [], top = new THREE.Color('#a5482a'), low = new THREE.Color('#5c2418'), n = land.length / 2;
    for (let i = 0; i < n; i++) {
      const j = (i + 1) % n, a = [land[2 * i], land[2 * i + 1]], b = [land[2 * j], land[2 * j + 1]], A = [X(a[0]), this.high(...a), Z(a[1])], C = [X(b[0]), this.high(...b), Z(b[1])];
      pos.push(...A, A[0], DEEP, A[2], ...C, ...C, A[0], DEEP, A[2], C[0], DEEP, C[2]); for (const k of [top, low, top, top, low, low]) col.push(k.r, k.g, k.b);
    }
    const wall = new THREE.BufferGeometry(); wall.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); wall.setAttribute('color', new THREE.Float32BufferAttribute(col, 3)); wall.computeVertexNormals();
    this.scene.add(new THREE.Mesh(wall, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide })));
    const sc = document.createElement('canvas'); sc.width = sc.height = 256; const q = sc.getContext('2d'); q.filter = 'blur(10px)'; q.fillStyle = '#000'; q.beginPath(); for (let i = 0; i < land.length; i += 2) q.lineTo(20 + (land[i] - B[0]) / 12.3 * 216, 20 + (B[3] - land[i + 1]) / 12.3 * 216); q.fill();
    const sh = new THREE.Mesh(new THREE.PlaneGeometry(256 / 216 * 12.3 * SX, 256 / 216 * 12.3 * S), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(sc), transparent: true, opacity: .26, depthWrite: false })); sh.rotation.x = -Math.PI / 2; sh.position.set(X(8.65) + 3, DEEP - 4, Z(7.85) + 5); this.scene.add(sh); this.shade = sh;
  }

  /* A flat strip that follows the hills. pts are [lon, lat]. */
  strip(pts, wide, lift, out) {
    const P = []; for (let i = 0; i < pts.length; i++) { if (i) { const a = pts[i - 1], b = pts[i], n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / .09); for (let k = 1; k < n; k++) P.push([lerp(a[0], b[0], k / n), lerp(a[1], b[1], k / n)]); } P.push(pts[i]); }
    const V = P.map(([o, a]) => [X(o), this.high(o, a) + lift, Z(a)]).filter((v, i, all) => !i || Math.hypot(v[0] - all[i - 1][0], v[2] - all[i - 1][2]) > .02); let run = 0, last;
    for (let i = 0; i < V.length; i++) {
      const a = V[Math.max(0, i - 1)], b = V[Math.min(V.length - 1, i + 1)], dx = b[0] - a[0], dz = b[2] - a[2], l = Math.hypot(dx, dz) || 1, ox = -dz / l * wide / 2, oz = dx / l * wide / 2, [x, y, z] = V[i], now = [x + ox, y, z + oz, x - ox, y, z - oz];
      if (last) { const d = Math.hypot(x - V[i - 1][0], z - V[i - 1][2]); out.push(...last, now[0], now[1], now[2], now[0], now[1], now[2], last[3], last[4], last[5], now[3], now[4], now[5]); run += d; }
      last = now;
    }
    return run;
  }
  ribbonMesh(hex, wide, lift) { const m = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: hex, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 })); m.frustumCulled = false; m.wide = wide; m.lift = lift; this.scene.add(m); return m; }
  draw(mesh, spans) {
    const out = []; for (const [road, f0, f1] of spans) this.strip(this.part(road, f0, f1), mesh.wide, mesh.lift, out);
    mesh.geometry.dispose(); mesh.geometry = new THREE.BufferGeometry(); mesh.geometry.setAttribute('position', new THREE.Float32BufferAttribute(out, 3));
  }
  /* The points of a piece of road, in driving order. */
  part(road, f0, f1) {
    const { line, run } = this.net.roads[road], all = run[run.length - 1], a = Math.min(f0, f1), b = Math.max(f0, f1), pts = [this.net.point(road, a)];
    line.forEach((p, i) => { if (run[i] / all > a && run[i] / all < b) pts.push(p); }); pts.push(this.net.point(road, b)); return f1 > f0 ? pts : pts.reverse();
  }
  roads() {
    for (const [kinds, wide, hex, lift] of [[[0], .34, '#e9dcc4', .1], [[1], .56, '#4a4542', .13], [[1], .1, '#fff', .16], [[2], .92, '#34302f', .15], [[2], .14, '#ffd21f', .2]]) {
      const out = []; this.net.roads.forEach((r) => { if (kinds.includes(r.kind)) this.strip(r.line, wide, lift, out); });
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(out, 3)); g.computeVertexNormals();
      const m = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ color: hex, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1 - lift * 5, polygonOffsetUnits: -2, emissive: hex, emissiveIntensity: .12 })); this.scene.add(m);
    }
  }

  towns(count) {
    const cube = new THREE.BoxGeometry(1, 1, 1); cube.translate(0, .5, 0); const spots = [], names = Object.keys(this.net.city); let seed = 3; const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
    names.forEach((name) => { const [lon, lat] = this.net.nodes[this.net.city[name]], rank = names.indexOf(name), n = rank < 3 ? 22 : rank < 12 ? 11 : rank < 35 ? 6 : 3, r = rank < 3 ? 2 : rank < 12 ? 1.4 : .9; for (let i = 0; i < n; i++) { const a = rnd() * 6.3, d = (.35 + rnd() * .65) * r; spots.push([lon + Math.cos(a) * d / SX, lat + Math.sin(a) * d / S, .3 + rnd() * .3, (rank < 3 ? .7 : .35) + rnd() * (rank < 3 ? 1.9 : rank < 12 ? 1 : .5)]); } });
    const m = this.houses = new THREE.InstancedMesh(cube, new THREE.MeshLambertMaterial({ color: '#fff', emissive: '#ffb648', emissiveIntensity: 0 }), spots.length), o = new THREE.Object3D(), tint = ['#fbf7ee', '#f0e2cf', '#e7eef0', '#e2b79c'];
    spots.forEach(([lon, lat, w, h], i) => { o.position.set(X(lon), this.high(lon, lat), Z(lat)); o.scale.set(w, h, w); o.rotation.y = i; o.updateMatrix(); m.setMatrixAt(i, o.matrix); m.setColorAt(i, new THREE.Color(tint[i % 4])); }); this.scene.add(m);
    const first = ['Lagos', 'Maiduguri', 'Kano', 'Abuja', 'Port Harcourt', 'Sokoto', 'Enugu', 'Jos', 'Benin City', 'Calabar', 'Yola', 'Kaduna', 'Ilorin', 'Ibadan', 'Makurdi', 'Lokoja', 'Gombe', 'Birnin Kebbi', 'Minna', 'Warri', 'Katsina', 'Onitsha'];
    this.names = [...first, ...names.filter((n) => !first.includes(n))].slice(0, 60).map((name, i) => { const [lon, lat] = this.net.nodes[this.net.city[name]], el = document.createElement('span'); el.className = 'plate'; el.textContent = name; this.over.append(el); return { el, v: new THREE.Vector3(X(lon), this.high(lon, lat) + 2.6, Z(lat)), rank: i, name }; });
    this.show = count;
  }

  lorries() {
    const paint = (g, hex) => { const c = new THREE.Color(hex), n = g.attributes.position.count, a = new Float32Array(n * 3); for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3); g.setAttribute('color', new THREE.BufferAttribute(a, 3)); return g; };
    const b = (w, h, d, x, y, z, hex) => paint(new THREE.BoxGeometry(w, h, d).translate(x, y, z), hex), wheels = [];
    for (const x of [-1.05, -.55, .95]) for (const z of [-.42, .42]) wheels.push(paint(new THREE.CylinderGeometry(.22, .22, .16, 10).rotateX(Math.PI / 2).translate(x, .22, z), '#17181a'));
    const body = mergeGeometries([b(1.95, .95, .92, -.42, .93, 0, '#fff'), b(1.98, .16, .95, -.42, .6, 0, '#e9e9e9')]);
    const cab = mergeGeometries([...wheels, b(2.7, .16, .7, -.05, .36, 0, '#26282b'), b(.66, .74, .86, .98, .8, 0, '#f3f3ee'), b(.1, .34, .74, 1.29, .97, 0, '#2a4a5e'), b(.05, .12, .16, 1.33, .58, .28, '#fff3b0'), b(.05, .12, .16, 1.33, .58, -.28, '#fff3b0')]);
    const make = (g, mat) => { const m = new THREE.InstancedMesh(g, mat, 80); m.count = 0; m.frustumCulled = false; this.scene.add(m); return m; };
    this.body = make(body, new THREE.MeshLambertMaterial({ vertexColors: true })); this.cab = make(cab, new THREE.MeshLambertMaterial({ vertexColors: true }));
    const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'), beam = g.createRadialGradient(4, 32, 0, 4, 32, 60); beam.addColorStop(0, 'rgba(255,232,160,.95)'); beam.addColorStop(1, 'rgba(255,220,140,0)'); g.fillStyle = beam; g.beginPath(); g.moveTo(2, 26); g.lineTo(64, 4); g.lineTo(64, 60); g.lineTo(2, 38); g.fill();
    this.beams = make(new THREE.PlaneGeometry(5, 3.4).rotateX(-Math.PI / 2).translate(3.8, .12, 0), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0 }));
    this.spot = make(new THREE.CircleGeometry(1.5, 20).rotateX(-Math.PI / 2).scale(1.2, 1, .7), new THREE.MeshBasicMaterial({ color: '#000', transparent: true, opacity: .2, depthWrite: false }));
    this.ring = new THREE.Mesh(new THREE.RingGeometry(1.9, 2.3, 40).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: '#ffd21f', transparent: true, depthTest: false })); this.ring.visible = false; this.scene.add(this.ring);
  }
  /* trucks: [{ key, j, color, big }]. star is the key of the one that is followed. */
  setTrucks(trucks, star) { this.trucks = trucks; this.star = star; for (const m of [this.body, this.cab, this.beams, this.spot]) m.count = Math.min(80, trucks.length); trucks.forEach((k, i) => this.body.setColorAt(i, new THREE.Color(k.color))); if (this.body.instanceColor) this.body.instanceColor.needsUpdate = true; }

  waters() {
    this.pool = new THREE.CircleGeometry(1, 36).rotateX(-Math.PI / 2); this.poolMat = new THREE.MeshPhongMaterial({ color: '#2b93dd', shininess: 90, specular: '#dff3ff', transparent: true, opacity: .93, emissive: '#0d4f86', emissiveIntensity: .35 }); this.rimMat = new THREE.MeshBasicMaterial({ color: '#e8f7ff', transparent: true, opacity: .8 });
    const ball = (x, y, z, r) => new THREE.IcosahedronGeometry(r, 1).translate(x, y, z); this.cloud = mergeGeometries([ball(0, 0, 0, 2), ball(2, -.2, .4, 1.5), ball(-2, -.3, -.2, 1.6), ball(.8, .9, -.5, 1.4), ball(-1, .6, .6, 1.3)]);
    this.cloudMat = new THREE.MeshLambertMaterial({ color: '#5d6b80', flatShading: true });
  }
  /* Water (or another block) at a place on a road. fresh brings a storm with it. */
  flood(key, road, f, fresh = false) {
    if (this.floods.has(key)) return; const [lon, lat] = this.net.point(road, f), y = this.high(lon, lat), g = new THREE.Group(); g.position.set(X(lon), y, Z(lat));
    const pool = new THREE.Mesh(this.pool, this.poolMat), rim = new THREE.Mesh(this.pool, this.rimMat); pool.position.y = .5; rim.position.y = .46; g.add(rim, pool); this.scene.add(g);
    const it = { g, pool, rim, born: this.time, fresh: fresh && !this.still, size: 1.9 }; if (it.fresh) { it.cloud = new THREE.Mesh(this.cloud, this.cloudMat); it.cloud.position.y = 11; g.add(it.cloud); const drops = new Float32Array(90 * 6); it.rain = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(drops, 3)), new THREE.LineBasicMaterial({ color: '#d8efff', transparent: true, opacity: .85 })); it.rain.frustumCulled = false; it.drops = Array.from({ length: 90 }, () => [(Math.random() - .5) * 5.5, Math.random() * 10, (Math.random() - .5) * 3]); g.add(it.rain); }
    this.floods.set(key, it);
  }
  dry(key) { const it = this.floods.get(key); if (it) { this.scene.remove(it.g); this.floods.delete(key); } }
  dryAll() { for (const k of [...this.floods.keys()]) this.dry(k); }

  tapping() {
    const el = this.gl.domElement, ray = new THREE.Raycaster(), v = new THREE.Vector2(), plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -1), hit = new THREE.Vector3(); let from;
    this.where = (e) => { const b = el.getBoundingClientRect(); v.set((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2); ray.setFromCamera(v, this.cam); if (!ray.ray.intersectPlane(plane, hit)) return null; return [hit.x / SX + LON, LAT - hit.z / S]; };
    el.addEventListener('pointerdown', (e) => { from = [e.clientX, e.clientY, performance.now()]; });
    el.addEventListener('pointerup', (e) => { if (!from || Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 9 || performance.now() - from[2] > 600) return; const p = this.where(e); if (p && this.onTap) this.onTap(p, this.truckAt(e)); });
    if (matchMedia('(hover: hover)').matches) el.addEventListener('pointermove', (e) => { const p = this.where(e); el.style.cursor = p && this.onTap && this.net.snap(...p).away < 22 ? 'pointer' : ''; });
  }
  truckAt(e) { const b = this.box.getBoundingClientRect(), v = new THREE.Vector3(); let best = null, d = 26; for (const k of this.trucks) if (k.pos) { v.copy(k.pos).project(this.cam); const q = Math.hypot((v.x + 1) / 2 * b.width - (e.clientX - b.left), (1 - v.y) / 2 * b.height - (e.clientY - b.top)); if (q < d) { d = q; best = k; } } return best; }

  size() {
    const w = this.box.clientWidth, h = this.box.clientHeight; if (!w || !h) return; this.w = w; this.h = h; this.gl.setSize(w, h, false); this.cam.aspect = w / h;
    const { l, r, t, b } = this.pad, W = w - l - r, H = h - t - b, tilt = H > W * .95 ? 1.12 : .86, half = Math.tan(this.cam.fov * Math.PI / 360); // stand back until all of Nigeria fits in the free space
    const back = Math.max((W < 600 ? 127 : 130) / 2 / (half * (w / h) * (W / w)), (98 * Math.cos(Math.PI / 2 - tilt) + 26) / 2 / (half * (H / h)));
    this.cam.setViewOffset(w, h, (r - l) / 2, (b - t) / 2, w, h); this.back = back; this.tilt = tilt;
    if (!this.controls || !this.moved) { this.cam.position.set(0, Math.sin(tilt) * back, Math.cos(tilt) * back + 1); this.cam.lookAt(0, 0, 1); if (this.controls) { this.controls.target.set(0, 0, 1); this.controls.update(); this.moved = true; } }
    this.cam.updateProjectionMatrix();
  }
  /* Glide the camera to a place. zoom 1 shows everything. */
  goto(lon, lat, zoom = 2.2) { this.fly = { x: X(lon), z: Z(lat), back: this.back / zoom }; }

  /* Draws the world as it is at time t. dt is real seconds since the last frame. */
  frame(t, dt) {
    if (!this.seen || !this.w) return; this.time += dt; const s = sky(t), o = this.dummy ||= new THREE.Object3D(), a = (s.hour - 6) / 12 * Math.PI;
    this.sun.color.set(s.sun); this.sun.intensity = s.power; this.sun.position.set(Math.cos(a) * 90, 45 + 55 * Math.max(0, Math.sin(a)), 45); this.soft.intensity = s.soft; this.houses.material.emissiveIntensity = s.night * .95; this.body.material.emissive.setScalar(s.night * .22); this.cab.material.emissive.setScalar(s.night * .2); this.beams.material.opacity = s.night; this.shade.material.opacity = .26 + s.night * .2;
    this.trucks.forEach((k, i) => {
      if (i >= 80) return; const p = at(this.net, k.j, t); if (!p) return; const why = stoppedFor(k.j, t), here = this.net.point(p.road, p.f), e = .012, f2 = clamp(p.f + p.dir * e), f1 = clamp(p.f - p.dir * e), q = this.net.point(p.road, f2), w = this.net.point(p.road, f1);
      const big = (k.big ? 1.75 : 1.12) * (this.w < 600 ? 1.45 : 1) * (this.controls ? clamp(this.cam.position.distanceTo(this.controls.target) / this.back, .45, 1.15) : 1), want = Math.atan2(-(Z(q[1]) - Z(w[1])), X(q[0]) - X(w[0])); if (k.face == null) k.face = want; let turn = ((want - k.face + Math.PI * 3) % (Math.PI * 2)) - Math.PI; k.face += turn * Math.min(1, dt * 7);
      const side = .28 * big; o.position.set(X(here[0]) + Math.sin(k.face) * side, this.high(...here) + .16 + (why || this.still ? 0 : Math.abs(Math.sin(this.time * 9 + i)) * .05), Z(here[1]) + Math.cos(k.face) * side); (k.pos ||= new THREE.Vector3()).copy(o.position); k.at = p; k.why = why; o.rotation.set(0, k.face, 0); o.scale.setScalar(big); o.updateMatrix(); for (const m of [this.body, this.cab, this.spot]) m.setMatrixAt(i, o.matrix);
      if (why && why !== 'wait') o.scale.setScalar(.0001); o.updateMatrix(); this.beams.setMatrixAt(i, o.matrix);
      if (k.key === this.star) { this.ring.visible = true; this.ring.position.set(X(here[0]), this.high(...here) + .4, Z(here[1])); const z = this.still ? 1 : 1 + (this.time * .8 % 1) * .7; this.ring.scale.setScalar(big * z); this.ring.material.opacity = this.still ? .9 : 1 - (this.time * .8 % 1); }
    });
    for (const m of [this.body, this.cab, this.beams, this.spot]) m.instanceMatrix.needsUpdate = true; if (!this.star) this.ring.visible = false;
    for (const it of this.floods.values()) {
      const age = this.time - it.born, k = it.fresh ? clamp((age - .5) / 1.5) : 1, r = it.size * (1 - (1 - k) ** 3) * (this.still ? 1 : 1 + Math.sin(this.time * 2.2 + it.born) * .03) + .001; it.pool.scale.set(r, 1, r * .82); it.rim.scale.set(r * 1.12, 1, r * .94);
      if (it.cloud) { const gone = clamp((age - 3.4) / .9); it.cloud.scale.setScalar(Math.max(.001, clamp(age / .35) * (1 - gone))); it.cloud.position.y = lerp(17, 10.5, clamp(age / .4)); const P = it.rain.geometry.attributes.position; it.drops.forEach((d, i) => { d[1] -= dt * 26; if (d[1] < .4) d[1] += 9.6; P.setXYZ(i * 2, d[0], d[1], d[2]); P.setXYZ(i * 2 + 1, d[0], d[1] + .9, d[2]); }); P.needsUpdate = true; it.rain.material.opacity = age > .3 ? .85 * (1 - gone) : 0; if (gone >= 1) { it.g.remove(it.cloud, it.rain); it.cloud = null; } }
    }
    if (this.fade > 0) { this.fade -= dt / 2.4; this.ghost.material.opacity = Math.max(0, this.fade); this.ghost.visible = this.fade > 0; }
    if (this.fly) { const c = this.controls, k = 1 - Math.exp(-dt * 3.2); if (c) { const d = this.cam.position.clone().sub(c.target), l = d.length(); c.target.x += (this.fly.x - c.target.x) * k; c.target.z += (this.fly.z - c.target.z) * k; d.setLength(l + (this.fly.back - l) * k); this.cam.position.copy(c.target).add(d); if (Math.abs(l - this.fly.back) < .4) this.fly = null; } else this.fly = null; }
    if (this.controls) this.controls.update(); else if (!this.still) { const w = Math.sin(this.time * .12) * .07; this.cam.position.set(Math.sin(w) * Math.cos(this.tilt) * this.back, Math.sin(this.tilt) * this.back, Math.cos(w) * Math.cos(this.tilt) * this.back + 1); this.cam.lookAt(0, 0, 1); }
    this.gl.render(this.scene, this.cam); this.label(); this.pace(dt);
  }
  ghostOf(spans) { this.draw(this.ghost, spans); this.fade = 1; this.ghost.visible = true; }
  label() {
    const v = this.tmp ||= new THREE.Vector3(), used = [], zoom = this.controls ? this.back / this.cam.position.distanceTo(this.controls.target) : 1; let left = Math.round(this.show * Math.max(1, zoom * zoom * .8));
    for (const n of this.names) { v.copy(n.v).project(this.cam); const x = (v.x + 1) / 2 * this.w, y = (1 - v.y) / 2 * this.h, w = n.name.length * (this.w < 600 ? 6.4 : 7.4) + 10; const ok = (left > 0 || n.keep) && x > w / 2 && x < this.w - w / 2 && y > this.pad.t && y < this.h - this.pad.b && !used.some((u) => Math.abs(u[0] - x) < (u[2] + w) / 2 && Math.abs(u[1] - y) < 17); if (ok) { used.push([x, y, w]); left--; n.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) translate(-50%,-100%)`; } if (n.on !== ok) { n.on = ok; n.el.classList.toggle('on', ok); } }
    this.pin && this.pin();
  }
  /* Screen place of a truck, for speech bubbles. */
  screen(pos, up = 3) { const v = new THREE.Vector3().copy(pos); v.y += up; v.project(this.cam); return [(v.x + 1) / 2 * this.w, (1 - v.y) / 2 * this.h]; }
  /* Slow phone: draw fewer pixels rather than fewer frames. */
  pace(dt) { this.slow = (this.slow || 0) * .95 + (dt > .034 ? 1 : 0) * .05; if (this.slow > .6 && this.dpr > .9 && this.time > 2) { this.dpr = Math.max(.85, this.dpr * .8); this.gl.setPixelRatio(this.dpr); this.gl.setSize(this.w, this.h, false); this.slow = 0; } }
}
export { dist };
