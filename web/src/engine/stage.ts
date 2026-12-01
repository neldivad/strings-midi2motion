// stage.ts: the three.js stage. The android GLB loads once; setClip() swaps the motion and rebuilds the instrument it carries.
// The camera is never touched by a clip change. The android's pose decoder is the drum page's (the body part of cello.motion/1 is identical).
// The cello, the bow and the hand markers live in a group rotated into the solver's (Blender) frame, so every number from the file is used as is:
// metres, x right, y forward (negative = toward the camera), z up. A hand's L / R colour is the page's one hand identity (pink / blue).
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { dec16, tolOf, roleOfLetter, letterOfRole } from './review';
import { STRCOL } from './lanes';
// Drawing is on demand (the player calls draw() only when something changed). The canvas fills its box by CSS; its drawing buffer follows
// the box through a ResizeObserver, debounced, so dragging a panel handle never reallocates the buffer on every pointer move.

export const LIMBCOL: Record<string, string> = { F: '#ff7ac4', B: '#5cc8ff' };      // by role: the finger hand pink, the bow hand blue
// [eye, target, vfov] in the solver's (Blender) metres: a right-handed cellist faces -y; the finger hand (neck) is on +x, the bow hand on -x (x is negated when mirrored)
export const CAMS: Record<string, [number[], number[], number]> = {
  perf: [[1.55, -2.5, 1.4], [0.0, -0.15, 0.74], 34], side: [[-2.7, -0.2, 0.95], [0.0, -0.15, 0.74], 32],
  finger: [[0.75, -0.9, 1.2], [0.05, -0.12, 1.0], 30], bow: [[-0.75, -1.05, 0.85], [-0.1, -0.3, 0.64], 30], top: [[0.0, -0.8, 3.6], [0.0, -0.25, 0.5], 34],
};
// ---- the three views (R-643): one scene, one canvas, three scissor viewports on the same playhead ----
// The main view keeps the named cameras and the orbit; Finger and Bow are close-ups that FOLLOW the solved hand (a track smoothed over time when the clip loads,
// so a seek or a loop jump gives the same frame as playing). Rects are CSS pixels from the box's top-left.
export type Rect = { x: number; y: number; w: number; h: number };
export type Layout = { main: Rect; finger: Rect | null; bow: Rect | null };
export function layoutOf(w: number, h: number, three: boolean): Layout {
  if (!three) return { main: { x: 0, y: 0, w, h }, finger: null, bow: null };
  if (w / h < 1.05) { const mh = Math.round(h * 0.41), ch = Math.floor((h - mh) / 2); return { main: { x: 0, y: 0, w, h: mh }, finger: { x: 0, y: mh, w, h: ch }, bow: { x: 0, y: mh + ch, w, h: h - mh - ch } }; }      // phone / portrait: stacked
  const mw = Math.round(Math.max(0.4 * w, Math.min(0.55 * w, h * 1.25))), ch = Math.floor(h / 2);      // landscape: the main view left, the two close-ups stacked on the right
  return { main: { x: 0, y: 0, w: mw, h }, finger: { x: mw, y: 0, w: w - mw, h: ch }, bow: { x: mw, y: ch, w: w - mw, h: h - ch } };
}
// close-up camera tuning, in the instrument's own frame: dir = [along the front normal (toward the audience), along the string toward the scroll, sideways toward the hand's own side]
export const CU = {
  fov: 30,
  finger: { dir: [0.75, 0.25, -0.5], dist: 0.31, minW: 0.22 },      // a negative sideways part = from the player's side of the neck (the fingers come round toward us)
  bow: { dir: [0.8, 0.1, -0.25], base: 0.24, k: 0.9, spanMin: 0.3, spanMax: 0.64, bias: 0.5, clamp: 0.6 },      // the window (m across) grows with the frog-to-contact distance d so the bow hand stays in it, and leans from the contact toward the frog by `bias` x d (at most `clamp` of the half span)
};
function gauss(src: Float32Array, nCh: number, NF: number, fps: number, sigma: number) {      // a centred Gaussian over time, edge-renormalised: no history, so any seek gives the same value
  const r = Math.max(1, Math.ceil(3 * sigma * fps)), ker = new Float32Array(2 * r + 1); for (let k = -r; k <= r; k++) ker[k + r] = Math.exp(-0.5 * (k / (sigma * fps)) ** 2);
  const out = new Float32Array(src.length);
  for (let f = 0; f < NF; f++) { let ws = 0; const acc = new Float64Array(nCh); for (let k = -r; k <= r; k++) { const g = f + k; if (g < 0 || g >= NF) continue; const w = ker[k + r]; ws += w; for (let c = 0; c < nCh; c++) acc[c] += w * src[g * nCh + c]; } for (let c = 0; c < nCh; c++) out[f * nCh + c] = acc[c] / ws; }
  return out;
}
const B = (x: number, y: number, z: number) => new THREE.Vector3(x, z, -y), Bv = (a: number[]) => B(a[0], a[1], a[2]);
const Cm = new THREE.Matrix4().set(1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1), Ci = Cm.clone().invert(), UP = new THREE.Vector3(0, 1, 0), ZAX = new THREE.Vector3(0, 0, 1);
const V = (a: number[]) => new THREE.Vector3(a[0], a[1], a[2]);
// a unit cylinder along +z (Blender frame), radius 1: scale (r, r, length) and aim it from a to b
const UCYL = (() => { const g = new THREE.CylinderGeometry(1, 1, 1, 10); g.rotateX(Math.PI / 2); g.translate(0, 0, 0.5); return g; })();

export type Stage = Awaited<ReturnType<typeof createStage>>;
export async function createStage(glbUrl: string, onProgress?: (f: number) => void, onResized?: () => void) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' }); const prCap = Math.min(1.5, devicePixelRatio || 1); renderer.setPixelRatio(prCap);
  const cvs = renderer.domElement; cvs.style.width = '100%'; cvs.style.height = '100%'; cvs.style.display = 'block'; cvs.style.touchAction = 'none';
  let el: HTMLElement | null = null, ro: ResizeObserver | null = null, rT: any = 0, sized = false, THREE_ON = true, VW = 1, VH = 1, LAY: Layout = layoutOf(1, 1, false);
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#101118');
  const camera = new THREE.PerspectiveCamera(34, 16 / 9, 0.03, 200), ccam = new THREE.PerspectiveCamera(CU.fov, 1.6, 0.02, 50);
  renderer.setScissorTest(true);
  const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = false;
  scene.add(new THREE.HemisphereLight('#ffffff', '#383a4c', 1.5)); const sun = new THREE.DirectionalLight('#ffffff', 1.6); sun.position.set(1.5, 4, 3); scene.add(sun);
  scene.add(new THREE.GridHelper(8, 32, '#33364a', '#1d1f2b'));
  const BR = new THREE.Group(); BR.rotation.x = -Math.PI / 2; scene.add(BR);      // the solver's frame: Blender (x, y, z) -> three (x, z, -y)

  const gltf = await new GLTFLoader().loadAsync(glbUrl, (e) => { if (onProgress && e.total) onProgress(e.loaded / e.total); });
  const root = gltf.scene; scene.add(root); root.updateMatrixWorld(true); let MIR = false; const MX = new THREE.Matrix4().makeScale(-1, 1, 1);
  const bones: Record<string, any> = {}, rest = new Map<any, THREE.Matrix4>(); let mesh: any = null;
  root.traverse((o: any) => { if (o.isBone) bones[o.name] = o; if (o.isSkinnedMesh) mesh = o; });
  for (const b of Object.values(bones)) { rest.set(b, b.matrixWorld.clone()); b.matrixAutoUpdate = false; b.matrixWorldAutoUpdate = false; }
  if (!mesh) throw new Error('no skinned mesh in the android GLB');
  const skin = new THREE.MeshStandardMaterial({ color: '#d9e4ea', roughness: 0.55, metalness: 0.05 }); mesh.material = skin; mesh.frustumCulled = false;

  // ---- forearm twist bones (at load time, the GLB stays as is) ----
  // The android has ONE forearm bone: the whole pronation is applied at two joints, half rolling the forearm bone at the elbow (against the upper arm) and half rolling the hand at the wrist, so one short ring of
  // vertices at each end is wrung (candy wrapper). Here TWN+1 roll-only bones per arm hang under the forearm bone at s = 0, 1/TWN .. 1 of its length. The forearm bone's share of every vertex's weight is moved onto the two
  // bracketing roll bones (a linear ramp along the bone, the weights of the other bones are kept). Each frame the pronation that really happens along the forearm (P = roll of the forearm against the upper arm tUF + roll of the hand
  // against the forearm tFH, both about the bone's own axis) is spread evenly: roll bone s turns by phi = s*tFH - (1-s)*tUF about the axis (s = 0: undoes the forearm's own roll, so it follows the upper arm; s = 1: equals the hand's
  // roll; at phi = 0 for all it is the forearm bone itself). The bone matrices in the motion file are unchanged and the hand / finger bones are not touched: only vertices that have forearm weight move.
  // `?twist=0` (or stage.setTwist(false)) puts every roll to 0: the original skinning, for before / after pairs.
  const TWN = 3; let TW_ON = !/[?&]twist=0/.test(location.search);
  type TwS = { U: THREE.Bone; F: THREE.Bone; H: THREE.Bone; nodes: THREE.Bone[]; s: number[]; Lf: number; axF: THREE.Vector3; axH: THREE.Vector3; rUF: THREE.Quaternion; rFH: THREE.Quaternion; tUF: number; tFH: number };
  const TWS: TwS[] = []; const twM = new THREE.Matrix4(), twT = new THREE.Matrix4(), twR = new THREE.Matrix4(), twQ = new THREE.Quaternion(), twD = new THREE.Quaternion();
  const twAng = (q: THREE.Quaternion, ax: THREE.Vector3) => { let a = 2 * Math.atan2(q.x * ax.x + q.y * ax.y + q.z * ax.z, q.w); if (a > Math.PI) a -= 2 * Math.PI; else if (a <= -Math.PI) a += 2 * Math.PI; return a; };
  const qOfRest = (b: THREE.Object3D) => new THREE.Quaternion().setFromRotationMatrix(rest.get(b)!);
  (function buildTwist() {
    const geo = mesh.geometry, si = geo.getAttribute('skinIndex'), sw = geo.getAttribute('skinWeight'), pos = geo.getAttribute('position'), sk = mesh.skeleton;
    if (!si || !sw || !pos || !sk) return;
    const bl: THREE.Bone[] = sk.bones.slice(), inv: THREE.Matrix4[] = sk.boneInverses.map((m: THREE.Matrix4) => m.clone()), n0 = bl.length;
    for (const side of ['L', 'R']) {
      const F = bones['forearm' + side], H = bones['hand' + side], U = bones['upper_arm' + side]; if (!F || !H || !U) continue;
      const fi = bl.indexOf(F); if (fi < 0) continue;
      const rF = rest.get(F)!, rH = rest.get(H)!, a = new THREE.Vector3().setFromMatrixPosition(rF), ax = new THREE.Vector3().setFromMatrixPosition(rH).sub(a), Lf = ax.length(); ax.divideScalar(Lf);
      const axF = ax.clone().transformDirection(rF.clone().invert()), axH = ax.clone().transformDirection(rest.get(H)!.clone().invert());
      const base = bl.length, nodes: THREE.Bone[] = [], s: number[] = [];
      for (let k = 0; k <= TWN; k++) { const b = new THREE.Bone(); b.name = `forearm_tw${k}${side}`; b.matrixAutoUpdate = false; b.matrixWorldAutoUpdate = false; nodes.push(b); s.push(k / TWN); bl.push(b); inv.push(new THREE.Matrix4().makeTranslation(axF.x * -s[k] * Lf, axF.y * -s[k] * Lf, axF.z * -s[k] * Lf).multiply(sk.boneInverses[fi])); }
      const v = new THREE.Vector3();
      for (let i = 0; i < pos.count; i++) {
        let c = -1, nz = 0, free = -1; const idx = [si.getX(i), si.getY(i), si.getZ(i), si.getW(i)], w = [sw.getX(i), sw.getY(i), sw.getZ(i), sw.getW(i)];
        for (let k = 0; k < 4; k++) { if (w[k] > 0) { nz++; if (idx[k] === fi) c = k; } else if (free < 0) free = k; }
        if (c < 0) continue;
        v.fromBufferAttribute(pos, i).sub(a); const x = Math.max(0, Math.min(1, v.dot(ax) / Lf)) * TWN, k0 = Math.min(Math.floor(x), TWN - 1), fr = x - k0;
        if (nz >= 4 || free < 0) idx[c] = base + Math.round(x);      // no free slot: the whole forearm share goes to the nearest roll bone
        else if (fr < 1e-4) idx[c] = base + k0;
        else { const wf = w[c]; idx[c] = base + k0; w[c] = wf * (1 - fr); idx[free] = base + k0 + 1; w[free] = wf * fr; }
        si.setXYZW(i, idx[0], idx[1], idx[2], idx[3]); sw.setXYZW(i, w[0], w[1], w[2], w[3]);
      }
      si.needsUpdate = true; sw.needsUpdate = true;
      TWS.push({ U, F, H, nodes, s, Lf, axF, axH, rUF: qOfRest(U).invert().multiply(qOfRest(F)), rFH: qOfRest(F).invert().multiply(qOfRest(H)), tUF: 0, tFH: 0 });
    }
    if (TWS.length) { const skel = new THREE.Skeleton(bl, inv); mesh.bind(skel, mesh.bindMatrix); }
  })();
  // after pose(): the roll bones follow the forearm bone, turned about its axis (matrices are in the same space as the driven bones, mirror included: a reflection cancels in parent^-1 x child)
  function updateTwist() {
    for (const S of TWS) {
      if (TW_ON) {
        twM.copy(S.U.matrixWorld).invert().multiply(S.F.matrixWorld); twQ.setFromRotationMatrix(twM); twD.copy(S.rUF).invert().multiply(twQ); S.tUF = twAng(twD, S.axF);
        twM.copy(S.F.matrixWorld).invert().multiply(S.H.matrixWorld); twQ.setFromRotationMatrix(twM); twD.copy(S.rFH).invert().multiply(twQ); S.tFH = twAng(twD, S.axH);
      } else { S.tUF = 0; S.tFH = 0; }
      for (let k = 0; k < S.nodes.length; k++) { const sk = S.s[k], phi = TW_ON ? sk * S.tFH - (1 - sk) * S.tUF : 0, d = sk * S.Lf;
        twT.makeTranslation(S.axF.x * d, S.axF.y * d, S.axF.z * d); twR.makeRotationAxis(S.axF, phi); S.nodes[k].matrixWorld.copy(S.F.matrixWorld).multiply(twT).multiply(twR); }
    }
  }
  function setTwist(on: boolean) { TW_ON = on; updateTwist(); }
  function benchTwist(n: number) { const was = TW_ON; TW_ON = true; const t0 = performance.now(); for (let i = 0; i < n; i++) updateTwist(); const ms = (performance.now() - t0) / n; TW_ON = was; updateTwist(); return ms; }
  // test hook (capture mode): skin every vertex of the current pose with the twist on and off; the vertices with no forearm weight (hands, fingers, the rest of the body) must not move, and the fingertips are
  // the farthest vertex of each finger bone's own vertices. Distances are in mm (the GLB is in metres).
  function twistDiff() {
    const geo = mesh.geometry, si = geo.getAttribute('skinIndex'), sw = geo.getAttribute('skinWeight'), n = geo.getAttribute('position').count, was = TW_ON;
    const fIdx = new Set(TWS.map((S) => mesh.skeleton.bones.indexOf(S.F))), A = new Float32Array(n * 3), Bf = new Float32Array(n * 3), v = new THREE.Vector3();
    const run = (on: boolean, out: Float32Array) => { TW_ON = on; updateTwist(); for (let i = 0; i < n; i++) { mesh.getVertexPosition(i, v); out[i * 3] = v.x; out[i * 3 + 1] = v.y; out[i * 3 + 2] = v.z; } };
    run(true, A); run(false, Bf); TW_ON = was; updateTwist();
    let other = 0, fore = 0, moved = 0, otherN = 0; const d = (i: number) => Math.hypot(A[i * 3] - Bf[i * 3], A[i * 3 + 1] - Bf[i * 3 + 1], A[i * 3 + 2] - Bf[i * 3 + 2]) * 1000;
    // the original skin's forearm vertices: those whose original weights (twist bones removed from the count) include a forearm: here, every vertex that references a roll bone
    const nBase = mesh.skeleton.bones.length - TWS.length * (TWN + 1); const isRoll = (j: number) => j >= nBase;
    for (let i = 0; i < n; i++) { let hasRoll = false; for (let k = 0; k < 4; k++) { const j = [si.getX(i), si.getY(i), si.getZ(i), si.getW(i)][k], w = [sw.getX(i), sw.getY(i), sw.getZ(i), sw.getW(i)][k]; if (w > 0 && isRoll(j)) hasRoll = true; }
      const dd = d(i); if (hasRoll) { fore = Math.max(fore, dd); if (dd > 0.1) moved++; } else { other = Math.max(other, dd); otherN++; } }
    // fingertips
    const tips: Record<string, number> = {}; for (const [bn, b] of Object.entries(bones)) { if (!/^(thumb|index|middle|ring|pinky)03[LR]$/.test(bn)) continue;
      const bi = mesh.skeleton.bones.indexOf(b as THREE.Bone), head = new THREE.Vector3().setFromMatrixPosition(rest.get(b)!); let best = -1, bd = -1;
      for (let i = 0; i < n; i++) { if (si.getX(i) === bi && sw.getX(i) > 0.9) { const x = new THREE.Vector3(A[i * 3], A[i * 3 + 1], A[i * 3 + 2]).distanceTo(head); if (x > bd) { bd = x; best = i; } } }
      tips[bn] = best >= 0 ? d(best) : -1; }
    return { verts: n, otherMaxMm: other, otherN, foreMaxMm: fore, foreMoved: moved, tipMaxMm: Math.max(...Object.values(tips)), tips };
  }

  const tmp = new THREE.Matrix4(), Dm = new THREE.Matrix4(), vA = new THREE.Vector3(), vB = new THREE.Vector3(), vD = new THREE.Vector3(), vP = new THREE.Vector3(), vO = new THREE.Vector3(), qQ = new THREE.Quaternion(), ONE = new THREE.Vector3(1, 1, 1), qOut = new Float32Array(4), orbV = new THREE.Vector3();
  let C: any = null;        // the clip on stage

  const place = (m: THREE.Mesh, a: THREE.Vector3, b: THREE.Vector3, r: number) => { m.position.copy(a); const L = a.distanceTo(b); m.scale.set(r, r, Math.max(1e-5, L)); m.quaternion.setFromUnitVectors(ZAX, vD.subVectors(b, a).normalize()); };
  function disposeInstrument() { if (!C) return; BR.remove(C.sets); C.sets.traverse((o: any) => { if (o.geometry && o.geometry !== UCYL) o.geometry.dispose(); if (o.material) o.material.dispose(); }); }
  const std = (color: string, o: any = {}) => new THREE.MeshStandardMaterial({ color, roughness: o.rough ?? 0.55, metalness: o.metal ?? 0.05, transparent: o.op != null, opacity: o.op ?? 1, depthWrite: o.op == null, side: THREE.DoubleSide, emissive: o.em ?? '#000000', emissiveIntensity: o.emI ?? 1 });
  // a tapered slab from p0 to p1 (Blender frame): half widths w0, w1 across l, thickness th below the face whose normal is n
  function slab(p0: THREE.Vector3, p1: THREE.Vector3, w0: number, w1: number, th: number, l: THREE.Vector3, n: THREE.Vector3, mat: THREE.Material) {
    const c = (p: THREE.Vector3, w: number, s: number, z: number) => p.clone().addScaledVector(l, s * w).addScaledVector(n, z);
    const v = [c(p0, w0, -1, 0), c(p0, w0, 1, 0), c(p1, w1, 1, 0), c(p1, w1, -1, 0), c(p0, w0, -1, -th), c(p0, w0, 1, -th), c(p1, w1, 1, -th), c(p1, w1, -1, -th)];
    const g = new THREE.BufferGeometry(); g.setFromPoints(v);
    g.setIndex([0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2, 2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0]); g.computeVertexNormals(); return new THREE.Mesh(g, mat);
  }

  function setClip(M: any) {
    const names = M.names || [], NB = names.length;
    const list = names.map((n: string) => { const b = bones[n.replace(/\./g, '')] || bones[n]; if (!b) throw new Error('this motion names a bone the android does not have: ' + n); return { b, rest: rest.get(b) }; });
    if (!M.instrument || !M.instrument.strings) throw new Error('no `instrument` (this is not a cello.motion/1 file)');
    disposeInstrument();
    const driven = new Set(list.map((x: any) => x.b)), undriven = [...rest].filter(([b]) => !driven.has(b)).map(([b, r]) => ({ b, rest: r }));      // bones the new clip does not drive stay at rest
    const I = M.instrument, sets = new THREE.Group(); BR.add(sets); const bodyG = new THREE.Group(); sets.add(bodyG);
    const strs: any[] = I.strings, nS = strs.length, nutP = strs.map((s) => V(s.nut)), brP = strs.map((s) => V(s.bridge));
    // the instrument's own frame: lateral l (C side -> A side reversed so +l points to the C string), the string direction, and the front normal n (toward the audience)
    const sd = new THREE.Vector3(); for (let i = 0; i < nS; i++) sd.add(brP[i]).sub(nutP[i]); sd.normalize();
    const lat = nutP[0].clone().sub(nutP[nS - 1]).normalize(); const nrm = new THREE.Vector3().crossVectors(sd, lat).normalize(); if (nrm.y > 0) nrm.negate();
    const lat2 = new THREE.Vector3().crossVectors(nrm, sd).normalize();
    // body solids, semi-transparent; each in the instrument's local frame: q = [w, x, y, z] (mathutils order)
    for (const s of I.body || []) {
      const q = s.q && s.q.length === 4 ? new THREE.Quaternion(s.q[1], s.q[2], s.q[3], s.q[0]) : new THREE.Quaternion(), c = V(s.c || [0, 0, 0]);
      let g: THREE.BufferGeometry;
      if (s.kind === 'box') { const z = s.size || [0.1, 0.1, 0.1]; g = new THREE.BoxGeometry(z[0], z[1], z[2]); }
      else if (s.kind === 'capsule' && s.a && s.b) {      // explicit end points (the neck, the endpin): a cylinder and two caps, in the world frame
        const pa = V(s.a), pb = V(s.b), r = +(s.r ?? 0.02), m = new THREE.Mesh(UCYL, std('#c47f3f', { op: 0.34 })); place(m, pa, pb, r); bodyG.add(m);
        for (const p of [pa, pb]) { const c = new THREE.Mesh(new THREE.SphereGeometry(r, 12, 8), std('#c47f3f', { op: 0.34 })); c.position.copy(p); bodyG.add(c); }
        continue; }
      else if (s.kind === 'capsule') { const len = +(s.len ?? s.length ?? s.h ?? (s.axes ? s.axes[2] * 2 : 0.2)), r = +(s.r ?? 0.05); g = new THREE.CapsuleGeometry(r, Math.max(0.001, len), 6, 16); g.rotateX(Math.PI / 2); }
      else { const a = s.axes || [0.1, 0.1, 0.1]; g = new THREE.SphereGeometry(1, 28, 18); g.scale(a[0], a[1], a[2]); }
      const m = new THREE.Mesh(g, std('#c47f3f', { op: 0.34, rough: 0.5 })); m.position.copy(c); m.quaternion.copy(q); bodyG.add(m);
      const w = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: '#e0a86a', wireframe: true, transparent: true, opacity: 0.1, depthWrite: false })); w.position.copy(c); w.quaternion.copy(q); bodyG.add(w);
    }
    const NK = I.neck || {}, nut = V(NK.nut || I.strings[0].nut), heel = V(NK.heel || I.strings[0].bridge), dN = heel.clone().sub(nut).normalize();
    const feEnd = Array.isArray(I.fingerboard_end) ? V(I.fingerboard_end) : Number.isFinite(+I.fingerboard_end) ? nut.clone().addScaledVector(dN, +I.fingerboard_end) : heel.clone().addScaledVector(dN, 0.25);
    const wN = (+NK.width_nut || 0.03) / 2, wH = (+NK.width_heel || 0.045) / 2, lenN = nut.distanceTo(heel), lenF = nut.distanceTo(feEnd);
    sets.add(slab(nut.clone().addScaledVector(nrm, -0.004), heel.clone().addScaledVector(nrm, -0.004), wN, wH, 0.03, lat, nrm, std('#9a6a3c', { rough: 0.6 })));          // the neck
    sets.add(slab(nut.clone().addScaledVector(nrm, -0.002), nut.clone().addScaledVector(dN, lenF).addScaledVector(nrm, -0.002), wN, wN + (wH - wN) * (lenF / Math.max(0.01, lenN)) * 1.15, 0.012, lat, nrm, std('#1a1a20', { rough: 0.4 })));   // the fingerboard
    const pegEnd = nut.clone().addScaledVector(dN, -0.15); sets.add(slab(nut.clone().addScaledVector(nrm, -0.004), pegEnd.addScaledVector(nrm, -0.004), wN, wN * 0.85, 0.03, lat, nrm, std('#8a5a30'))); // the pegbox
    const scroll = new THREE.Mesh(new THREE.SphereGeometry(0.028, 14, 10), std('#8a5a30')); scroll.position.copy(pegEnd).addScaledVector(dN, -0.025); sets.add(scroll);
    // strings, the bridge, the endpin, the chair
    const strM: THREE.Mesh[] = [];
    strs.forEach((s, i) => { const m = new THREE.Mesh(UCYL, std(STRCOL[s.id] || '#dddddd', { rough: 0.3, metal: 0.6 })); place(m, nutP[i], brP[i], 0.0009 + 0.0003 * (nS - 1 - i)); sets.add(m); strM.push(m); });
    const mkSeg = () => strs.map((s, i) => { const m = new THREE.Mesh(UCYL, strM[i].material); m.visible = false; sets.add(m); return m; }), strB: THREE.Mesh[] = mkSeg(), strA: THREE.Mesh[] = mkSeg();      // the bridge-side half of a pulled string (R5 pull)
    const brg = new THREE.Mesh(UCYL, std('#e4d6b4')); place(brg, brP[0], brP[nS - 1], 0.0045); sets.add(brg);
    if (I.endpin) { const e = new THREE.Mesh(UCYL, std('#9096a4', { metal: 0.7, rough: 0.3 })); place(e, V(I.endpin[0]), V(I.endpin[1]), 0.0045); sets.add(e); const f = new THREE.Mesh(new THREE.CircleGeometry(0.02, 16), std('#444a5a')); f.position.copy(V(I.endpin[0])).add(new THREE.Vector3(0, 0, 0.001)); sets.add(f); }
    if (I.seat) { const c = I.seat.c || [0, -0.07, 0.45], top = c.length > 2 ? c[2] : (+I.seat.h || 0.45), slabM = std('#3a3f52', { rough: 0.8 });
      const s = new THREE.Mesh(new THREE.BoxGeometry(0.4, 0.38, 0.04), slabM); s.position.set(c[0], c[1], top - 0.02); sets.add(s);
      for (const [dx, dy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { const lg = new THREE.Mesh(UCYL, slabM); place(lg, new THREE.Vector3(c[0] + dx * 0.17, c[1] + dy * 0.16, 0), new THREE.Vector3(c[0] + dx * 0.17, c[1] + dy * 0.16, top - 0.04), 0.012); sets.add(lg); } }
    // the bow: a thin hair line, the stick as a cambered chain of segments, the frog, the contact marker on the string
    const bowG = new THREE.Group(); sets.add(bowG); const hair = new THREE.Mesh(UCYL, std('#f3efe2', { rough: 0.9, em: '#403c30' })), frog = new THREE.Mesh(UCYL, std('#2a1d16', { rough: 0.5 })), STK = 12, stick: THREE.Mesh[] = [];
    bowG.add(hair); bowG.add(frog); const stickM = std('#b9703d', { rough: 0.55, em: LIMBCOL.B, emI: 0.12 }); for (let i = 0; i < STK; i++) { const s = new THREE.Mesh(UCYL, stickM); stick.push(s); bowG.add(s); }
    const contact = new THREE.Mesh(new THREE.SphereGeometry(1, 14, 10), std('#ffcf4a', { em: '#ffb020', emI: 0.9 })); contact.visible = false; sets.add(contact);
    const bowRing = new THREE.Mesh(new THREE.TorusGeometry(1, 0.12, 8, 24), std('#ffcf4a', { em: '#ffb020', emI: 0.6 })); bowRing.visible = false; sets.add(bowRing);
    // hand markers: a sphere per fingertip, an open octahedron per target, a red line from tip to target when it misses
    const HG: Record<string, THREE.Group> = {}, MK: Record<string, any> = {}, tol: Record<string, number> = {};
    for (const h of ['L', 'R']) { const g = new THREE.Group(); sets.add(g); HG[h] = g; const H = M.hands && M.hands[h]; tol[h] = tolOf(M, h); const col = LIMBCOL[roleOfLetter(M, h)]; const nd = H ? Math.round(dec16(H.tips).length / 3 / M.frames) : 0; MK[h] = { nd, tips: [], tgts: [], miss: [] };
      for (let d = 0; d < nd; d++) { const t = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), std(col, { em: col, emI: 0.55 })); t.scale.setScalar(0.0065); g.add(t); MK[h].tips.push(t);
        const tg = new THREE.Mesh(new THREE.OctahedronGeometry(0.0085), new THREE.MeshBasicMaterial({ color: col, wireframe: true })); g.add(tg); MK[h].tgts.push(tg);
        const ms = new THREE.Mesh(UCYL, new THREE.MeshBasicMaterial({ color: '#ff4f4f' })); ms.visible = false; g.add(ms); MK[h].miss.push(ms); } }
    // decoded once per clip: per frame and bone the delta as position + quaternion (three.js space); the bow, contact and hand tracks as floats (Blender frame)
    const NF = M.frames, DQ = dec16(M.delta), QP = new Float32Array(NF * NB * 7), pos = new THREE.Vector3(), quat = new THREE.Quaternion(), scl = new THREE.Vector3();
    for (let f = 0; f < NF; f++) for (let i = 0; i < NB; i++) { const o = (f * NB + i) * 12, r = (k: number) => DQ[o + k] / 32000, t = (k: number) => DQ[o + k] / 10000;
      Dm.set(r(0), r(1), r(2), t(3), r(4), r(5), r(6), t(7), r(8), r(9), r(10), t(11), 0, 0, 0, 1); tmp.copy(Cm).multiply(Dm).multiply(Ci); tmp.decompose(pos, quat, scl);
      const q = (f * NB + i) * 7; QP[q] = quat.x; QP[q + 1] = quat.y; QP[q + 2] = quat.z; QP[q + 3] = quat.w; QP[q + 4] = pos.x; QP[q + 5] = pos.y; QP[q + 6] = pos.z; }
    const f32 = (s: any, k: number) => (s ? Float32Array.from(dec16(s), (v) => v / k) : new Float32Array(0));
    const bowObj = M.bow && typeof M.bow === 'object' && !Array.isArray(M.bow) ? M.bow : null;      // v001 contract: bow = the ends, bow_contact top-level; the solver also writes bow = {ends, bow_contact, length}
    const BW = f32(bowObj ? bowObj.ends : M.bow, 1e4), bcSrc = (bowObj && bowObj.bow_contact) || M.bow_contact, BC = bcSrc ? dec16(bcSrc) : new Int16Array(0);
    for (const h of ['L', 'R']) { const H = M.hands && M.hands[h]; MK[h].T = H ? f32(H.tips, 1e4) : new Float32Array(0); MK[h].G = H ? f32(H.targets, 1e4) : new Float32Array(0); MK[h].E = H ? f32(H.miss_mm, 10) : new Float32Array(0); }
    bowG.visible = BW.length >= NF * 6;
    // v006 bow_channels: bow_roll (deg, the bow's whole roll about its own axis; the stick turns toward the scroll) and bow_stick (0..1, onto the stick): files without them draw as before
    let BROLL: Float32Array | null = null, BSTK: Float32Array | null = null; const bch = M.bow_channels;
    if (bch && bch.data && Array.isArray(bch.names)) { const dd = dec16(bch.data), nn = bch.names.length, sc = Array.isArray(bch.scale) ? bch.scale : [], ir = bch.names.indexOf('bow_roll'), is = bch.names.indexOf('bow_stick'), nr = Math.min(NF, Math.floor(dd.length / nn));
      const col = (c: number) => { const o = new Float32Array(NF); for (let f = 0; f < NF; f++) o[f] = dd[Math.min(f, nr - 1) * nn + c] / (sc[c] || 1); return o; };
      if (ir >= 0) BROLL = col(ir); if (is >= 0) BSTK = col(is); }
    // v007 hand_string_pull: [string, s_m, pull_mm] per frame (string -1 = none); with the stopped point of the finger hand (from the stop / release events), the anchor of the pulled string's first half
    const hsp = M.hand_string_pull && Array.isArray(M.hand_string_pull.data) ? M.hand_string_pull.data : null, nSt = nutP.length;
    const PL = new Float32Array(NF * 3).fill(-1), STOP = new Float32Array(NF * nSt).fill(NaN);
    if (hsp) { for (let f = 0; f < Math.min(NF, hsp.length); f++) { PL[f * 3] = hsp[f][0]; PL[f * 3 + 1] = hsp[f][1]; PL[f * 3 + 2] = hsp[f][2]; }
      // the pull (up to its peak) is drawn as the file has it; the ring-down after the peak is only 1-4 mm, too small to see at the close-up scale, so it is drawn x RING_GAIN (a visual gain, the file stays as is)
      for (let f = 0; f < NF; f++) { if (PL[f * 3] < 0 || (f > 0 && PL[(f - 1) * 3] === PL[f * 3])) continue; let g = f, pk = f; while (g < NF && PL[g * 3] === PL[f * 3]) { if (Math.abs(PL[g * 3 + 2]) > Math.abs(PL[pk * 3 + 2])) pk = g; g++; }
        for (let k = pk + 1; k < g; k++) PL[k * 3 + 2] *= RING_GAIN; }
      const sdI = nutP.map((n, i) => brP[i].clone().sub(n).normalize()), cur: { s: number; fin: number }[] = nutP.map(() => ({ s: NaN, fin: -1 }));
      const evs = (M.events || []).filter((e: any) => e.kind === 'stop' || e.kind === 'release').slice().sort((a: any, b: any) => a.t - b.t); let ei = 0;
      for (let f = 0; f < NF; f++) { const t = f / M.fps + 1e-6; while (ei < evs.length && evs[ei].t <= t) { const e = evs[ei++], si = strs.findIndex((x: any) => x.id === e.string); if (si < 0) continue;
          if (e.kind === 'stop' && e.target) cur[si] = { s: V(e.target).sub(nutP[si]).dot(sdI[si]), fin: e.finger }; else if (e.kind === 'release' && cur[si].fin === e.finger) cur[si] = { s: NaN, fin: -1 }; }
        for (let i = 0; i < nSt; i++) STOP[f * nSt + i] = cur[i].s; } }
    C = { PL, STOP, nSt, hasPull: !!hsp, strM, strB, strA, bent: strs.map(() => false), BROLL, BSTK, M, I, NB, list, undriven, sets, bodyG, HG, MK, NF, QP, BW, BC, FPS: M.fps, tol, hair, frog, stick, contact, bowRing, bowG, nrm, sd, lat: lat2, strP: { nut: nutP, br: brP }, last: { frog: [0, 0, 0], tip: [0, 0, 0], contact: null as any } };
    C.TR = buildTracks(C, M);
    applyView();
  }

  // ---- the close-up tracks: decoded from the solved motion once per clip, smoothed with a centred filter (no history) ----
  // finger: the centroid of the finger hand's fingertips · bow: the contact point on the hair (held through lifts: spiccato), the bow direction and the frog-to-contact distance
  function buildTracks(Cx: any, Mx: any) {
    const NF = Cx.NF, fps = Cx.FPS, K = Cx.MK[letterOfRole(Mx, 'F')], nut = Cx.strP.nut, br = Cx.strP.br, ns = nut.length;
    const fb = new THREE.Vector3().copy(nut[0]).lerp(nut[ns - 1], 0.5).lerp(new THREE.Vector3().copy(br[0]).lerp(br[ns - 1], 0.5), 0.22);      // no tips in the file: a point on the board
    const fin = new Float32Array(NF * 3), hasT = K && K.nd && K.T.length >= NF * K.nd * 3;
    for (let f = 0; f < NF; f++) { let x = 0, y = 0, z = 0; if (hasT) { for (let d = 0; d < K.nd; d++) { const o = (f * K.nd + d) * 3; x += K.T[o]; y += K.T[o + 1]; z += K.T[o + 2]; } x /= K.nd; y /= K.nd; z /= K.nd; } else { x = fb.x; y = fb.y; z = fb.z; } fin[f * 3] = x; fin[f * 3 + 1] = y; fin[f * 3 + 2] = z; }
    const BWd: Float32Array = Cx.BW, BC: Int16Array = Cx.BC, hasB = BWd.length >= NF * 6;
    const P = new Float32Array(NF * 3), U = new Float32Array(NF * 3), D = new Float32Array(NF), ok = new Uint8Array(NF);
    for (let f = 0; f < NF; f++) { if (BC.length >= (f + 1) * 3 && BC[f * 3] >= 0) { ok[f] = 1; D[f] = BC[f * 3 + 1] / 1e4; } }
    let last = -1; for (let f = 0; f < NF; f++) { if (ok[f]) last = f; else if (last >= 0) D[f] = D[last]; }      // lifted (no contact): hold the last contact distance, so the camera stays over the string
    last = -1; for (let f = NF - 1; f >= 0; f--) { if (ok[f]) last = f; else if (last >= 0 && !ok[0] && D[f] === 0) D[f] = D[last]; }
    for (let f = 0; f < NF; f++) { if (!hasB) break; const o = f * 6; let dx = BWd[o + 3] - BWd[o], dy = BWd[o + 4] - BWd[o + 1], dz = BWd[o + 5] - BWd[o + 2]; const L = Math.hypot(dx, dy, dz) || 1; dx /= L; dy /= L; dz /= L; if (!D[f]) D[f] = 0.3;
      U[f * 3] = dx; U[f * 3 + 1] = dy; U[f * 3 + 2] = dz; P[f * 3] = BWd[o] + dx * D[f]; P[f * 3 + 1] = BWd[o + 1] + dy * D[f]; P[f * 3 + 2] = BWd[o + 2] + dz * D[f]; }
    // which side each hand is on (file frame): the sideways part of the close-up cameras follows the hand, so a left-handed file frames itself
    let fx = 0, bx = 0; for (let f = 0; f < NF; f++) { fx += fin[f * 3]; if (hasB) bx += BWd[f * 6]; } fx /= NF; bx = hasB ? bx / NF : fx - 0.4;
    const sideF = fx >= bx ? 1 : -1;
    return { fin: gauss(fin, 3, NF, fps, 0.15), P: gauss(P, 3, NF, fps, 0.1), U: gauss(U, 3, NF, fps, 0.3), D: gauss(D, 1, NF, fps, 0.45), hasB, sideF };
  }
  const cE = new THREE.Vector3(), cC = new THREE.Vector3(), cU = new THREE.Vector3(), cL = new THREE.Vector3(), cN = new THREE.Vector3();
  const tl = (A: Float32Array, n: number, f0: number, f1: number, a: number, k: number) => A[f0 * n + k] + (A[f1 * n + k] - A[f0 * n + k]) * a;
  // aim the close-up camera `which` at the solved hand for the frame position (f0, f1, a); the file frame first, then the mirror flips x
  function aimClose(which: 'finger' | 'bow', r: Rect, f0: number, f1: number, a: number) {
    const T = C.TR, aspect = r.w / r.h, k = MIR ? -1 : 1, tn = Math.tan((CU.fov * Math.PI) / 360); let dist: number, dir: number[], side: number;
    if (which === 'finger') { cC.set(tl(T.fin, 3, f0, f1, a, 0), tl(T.fin, 3, f0, f1, a, 1), tl(T.fin, 3, f0, f1, a, 2)); dir = CU.finger.dir; side = T.sideF; dist = Math.max(CU.finger.dist, CU.finger.minW / (2 * tn * aspect)); }
    else {
      const d = tl(T.D, 1, f0, f1, a, 0); cC.set(tl(T.P, 3, f0, f1, a, 0), tl(T.P, 3, f0, f1, a, 1), tl(T.P, 3, f0, f1, a, 2));
      cU.set(tl(T.U, 3, f0, f1, a, 0), tl(T.U, 3, f0, f1, a, 1), tl(T.U, 3, f0, f1, a, 2)).normalize();
      const span = Math.max(CU.bow.spanMin, Math.min(CU.bow.spanMax, CU.bow.base + CU.bow.k * d)), shift = Math.min(CU.bow.bias * d, CU.bow.clamp * span / 2);      // the window reaches from the contact toward the frog (the bow hand)
      cC.addScaledVector(cU, -shift); dir = CU.bow.dir; side = -T.sideF; dist = Math.max(0.2, span / (2 * tn * aspect));
    }
    cN.copy(C.nrm); cU.copy(C.sd).negate(); cL.copy(C.lat); if (cL.x < 0) cL.negate(); cL.multiplyScalar(side);
    cE.set(0, 0, 0).addScaledVector(cN, dir[0]).addScaledVector(cU, dir[1]).addScaledVector(cL, dir[2]).normalize();
    ccam.fov = CU.fov; ccam.aspect = aspect; ccam.updateProjectionMatrix();
    const tgt = B(cC.x * k, cC.y, cC.z), eye = B((cC.x + cE.x * dist) * k, cC.y + cE.y * dist, cC.z + cE.z * dist);
    ccam.position.copy(eye); ccam.up.set(0, 1, 0); ccam.lookAt(tgt); ccam.updateMatrixWorld();
  }
  // the view flags: the cello body solids and the marker groups
  const VIEW = { body: true, marks: true };
  function applyView() { if (!C) return; C.bodyG.visible = VIEW.body; for (const h of ['L', 'R']) C.HG[h].visible = VIEW.marks; }
  function setView(v: Partial<typeof VIEW>) { Object.assign(VIEW, v); applyView(); }

  // the pose between frames f0 and f1: slerp the rotations, lerp the positions (no allocation)
  function pose(f0: number, f1: number, a: number) { const { QP, NB, list } = C, b0 = f0 * NB * 7, b1 = f1 * NB * 7;
    for (let i = 0; i < NB; i++) { const o0 = b0 + i * 7, o1 = b1 + i * 7; THREE.Quaternion.slerpFlat(qOut as any, 0, QP as any, o0, QP as any, o1, a); qQ.set(qOut[0], qOut[1], qOut[2], qOut[3]);
      vP.set(QP[o0 + 4] + (QP[o1 + 4] - QP[o0 + 4]) * a, QP[o0 + 5] + (QP[o1 + 5] - QP[o0 + 5]) * a, QP[o0 + 6] + (QP[o1 + 6] - QP[o0 + 6]) * a);
      tmp.compose(vP, qQ, ONE); list[i].b.matrixWorld.multiplyMatrices(tmp, list[i].rest); if (MIR) list[i].b.matrixWorld.premultiply(MX); }
    for (const u of C.undriven) { u.b.matrixWorld.copy(u.rest); if (MIR) u.b.matrixWorld.premultiply(MX); }
    updateTwist(); }
  const lerp3 = (out: THREE.Vector3, A: Float32Array, o0: number, o1: number, a: number) => out.set(A[o0] + (A[o1] - A[o0]) * a, A[o0 + 1] + (A[o1 + 1] - A[o0 + 1]) * a, A[o0 + 2] + (A[o1 + 2] - A[o0 + 2]) * a);
  const bowDir = new THREE.Vector3(), bowOff = new THREE.Vector3(), pA = new THREE.Vector3(), pB = new THREE.Vector3();
  const RING_GAIN = 3, bowU = new THREE.Vector3(), bowSc = new THREE.Vector3(), STICK_HAIR = 0.018, STICK_R = 0.0075;      // the solver's hair-ribbon-to-stick-axis distance (bow_plan.py STICK_HAIR_M)
  const camberOf = (s: number) => 0.036 * (1 - s) * (1 - s) + 0.012 + 0.016 * Math.sin(Math.PI * s);
  function drawBow(f0: number, f1: number, a: number) {
    const { BW, BC, frog, hair, stick, contact, bowRing, nrm } = C; lerp3(vA, BW, f0 * 6, f1 * 6, a); lerp3(vB, BW, f0 * 6 + 3, f1 * 6 + 3, a);       // frog, tip
    C.last.frog = vA.toArray(); C.last.tip = vB.toArray(); bowDir.subVectors(vB, vA); const len = bowDir.length(); bowDir.normalize();
    bowOff.copy(nrm).addScaledVector(bowDir, -nrm.dot(bowDir)).normalize();               // roll 0: the stick bulges away from the cello, toward the audience
    // the roll about the bow's own axis: the file's bow_roll (deg, from the audience normal toward the scroll; the hand's part + the fingers' part, both the solver's own, round 6) is drawn as it is
    let rollR = 0, stk = 0; if (C.BROLL) { if (C.BSTK) stk = C.BSTK[f0] + (C.BSTK[f1] - C.BSTK[f0]) * a; rollR = (C.BROLL[f0] + (C.BROLL[f1] - C.BROLL[f0]) * a) * Math.PI / 180; }
    if (rollR) { bowSc.copy(C.sd).negate().addScaledVector(bowDir, C.sd.dot(bowDir)); bowSc.addScaledVector(bowOff, -bowSc.dot(bowOff)).normalize(); bowU.copy(bowOff).multiplyScalar(Math.cos(rollR)).addScaledVector(bowSc, Math.sin(rollR)); } else bowU.copy(bowOff);
    // col legno: the stick axis is the solver's 18 mm from the hair at the contact, so the camber is scaled to that there (the stick, not the hair, then meets the string)
    const dC = C.TR && C.TR.hasB ? tl(C.TR.D, 1, f0, f1, a, 0) : 0.3, sC = Math.max(0, Math.min(1, dC / Math.max(len, 1e-6))), kS = 1 + (STICK_HAIR / camberOf(sC) - 1) * Math.min(1, Math.max(0, stk));
    place(hair, vA, vB, 1); hair.scale.set(0.0048, 0.0007, len);                             // a flat ribbon of hair, its flat face toward the stick (the string side at roll 0)
    hair.quaternion.setFromRotationMatrix(tmp.makeBasis(vO.crossVectors(bowU, bowDir).normalize(), bowU, bowDir));
    const rNeed = Math.max(0, STICK_R - 0.0012) / Math.max(1e-4, 0.0042 - 0.0016 * sC) - 1;      // turned onto the stick: the stick swells around the contact to the solver's contact radius (7.5 mm) so it visibly rests on the string
    for (let i = 0; i < stick.length; i++) { const s0 = i / stick.length, s1 = (i + 1) / stick.length, h = (s: number) => kS * camberOf(s), sm = (s0 + s1) / 2, sw = Math.exp(-0.5 * ((sm - sC) / 0.22) ** 2);
      pA.copy(vA).addScaledVector(bowDir, s0 * len).addScaledVector(bowU, h(s0)); pB.copy(vA).addScaledVector(bowDir, s1 * len).addScaledVector(bowU, h(s1)); place(stick[i], pA, pB, (0.0042 - 0.0016 * s0) * (1 + Math.max(0, rNeed) * stk * sw)); }
    pA.copy(vA).addScaledVector(bowU, 0.004); pB.copy(vA).addScaledVector(bowDir, 0.075).addScaledVector(bowU, 0.012); place(frog, pA, pB, 0.0125);
    const k = (a < 0.5 ? f0 : f1) * 3, si = BC.length ? BC[k] : -1;
    if (si >= 0 && si < C.strP.nut.length) { const d = BC[k + 1] / 1e4, pr = Math.max(0, Math.min(1.2, BC[k + 2] / 1e4)); contact.visible = bowRing.visible = true;
      vP.copy(vA).addScaledVector(bowDir, d); C.last.contact = { string: si, dist: d, press: pr, at: vP.toArray() };
      if (stk > 0.02) vP.addScaledVector(bowU, STICK_HAIR * stk).addScaledVector(nrm, -STICK_R * stk);      // turned onto the stick: the marker sits where the stick meets the string
      contact.position.copy(vP); contact.scale.setScalar(0.0055 + 0.004 * pr); bowRing.position.copy(vP); bowRing.scale.setScalar(0.011 + 0.01 * pr); bowRing.quaternion.setFromUnitVectors(ZAX, C.sd); } else { contact.visible = bowRing.visible = false; C.last.contact = null; }
  }
  // a string drawn by a finger or thumb (file: hand_string_pull): two straight segments, anchor (nut, or the stopped point) -> pull point -> bridge; straight again the frame it is not displaced
  const sP = new THREE.Vector3(), sQ = new THREE.Vector3(), sD = new THREE.Vector3();
  function drawStrings(f0: number, f1: number, a: number) {
    if (!C.hasPull) return; const { PL, STOP, nSt, strM, strB, strA, strP } = C;
    for (let i = 0; i < nSt; i++) { let disp = 0, sm = 0, w = 0;
      for (const [f, wt] of [[f0, 1 - a], [f1, a]] as [number, number][]) { if (wt <= 0 || Math.round(PL[f * 3]) !== i) continue; disp += wt * PL[f * 3 + 2]; sm += wt * PL[f * 3 + 1]; w += wt; }
      const r = strM[i].scale.x; if (w > 0) sm /= w;
      if (Math.abs(disp) < 0.05 || w <= 0) { if (C.bent[i]) { place(strM[i], strP.nut[i], strP.br[i], r); strB[i].visible = strA[i].visible = false; C.bent[i] = false; } continue; }
      sD.subVectors(strP.br[i], strP.nut[i]).normalize(); sP.copy(strP.nut[i]).addScaledVector(sD, sm).addScaledVector(C.nrm, disp / 1000);      // the pull point; + = away from the fingerboard
      const st = STOP[(a < 0.5 ? f0 : f1) * nSt + i], stopped = Number.isFinite(st) && st > 0.01 && st < sm - 0.01; sQ.copy(strP.nut[i]); if (stopped) sQ.addScaledVector(sD, st);      // a stopped string: the part behind the finger stays straight and still
      if (stopped) place(strA[i], strP.nut[i], sQ, r); strA[i].visible = stopped;
      place(strM[i], sQ, sP, r); place(strB[i], sP, strP.br[i], r); strB[i].visible = true; C.bent[i] = true; }
  }
  function drawHands(f0: number, f1: number, a: number) {
    for (const h of ['L', 'R']) { const K = C.MK[h]; if (!K.nd || !K.T.length) continue;
      for (let d = 0; d < K.nd; d++) { const o0 = (f0 * K.nd + d) * 3, o1 = (f1 * K.nd + d) * 3; lerp3(pA, K.T, o0, o1, a); K.tips[d].position.copy(pA);
        const has = K.G.length > 0; if (has) { lerp3(pB, K.G, o0, o1, a); K.tgts[d].position.copy(pB); K.tgts[d].visible = true; } else K.tgts[d].visible = false;
        const e = K.E.length ? K.E[f0 * K.nd + d] + (K.E[f1 * K.nd + d] - K.E[f0 * K.nd + d]) * a : 0, bad = has && e > C.tol[h]; K.miss[d].visible = bad; if (bad) place(K.miss[d], pA, pB, 0.0013);
        K.tips[d].material.emissiveIntensity = bad ? 1.2 : 0.55; K.tgts[d].scale.setScalar(bad ? 1.5 : 1); } }
  }

  // the buffer follows the box: the first size at once, later ones 120 ms after the last change (the CSS stretches the old buffer meanwhile)
  // the overlay (engine-owned DOM above the canvas): a pane per close-up, with its label; the panes take the pointer, so the orbit only ever answers to the main view
  const ov = document.createElement('div'); ov.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden';
  const panes: Record<string, { d: HTMLDivElement; l: HTMLSpanElement }> = {};
  for (const key of ['finger', 'bow']) { const d = document.createElement('div'), l = document.createElement('span'); d.dataset.pane = key; d.dataset.testid = 'pane-' + key; d.setAttribute('data-testid', 'pane-' + key);
    d.style.cssText = 'position:absolute;box-sizing:border-box;pointer-events:auto;touch-action:pan-y;border:1px solid #2c2f44;display:none'; l.style.cssText = 'position:absolute;top:6px;left:8px;font:600 12.5px system-ui,sans-serif;padding:1px 7px;border-radius:4px;background:rgba(0,0,0,.66);color:#fff;white-space:nowrap;pointer-events:none';
    d.appendChild(l); ov.appendChild(d); panes[key] = { d, l }; }
  function setLabels(o: { finger: string; bow: string }) { for (const k of ['finger', 'bow'] as const) { const col = LIMBCOL[k === 'finger' ? 'F' : 'B']; panes[k].l.innerHTML = `<i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${col};margin-right:6px"></i>`; panes[k].l.appendChild(document.createTextNode(o[k])); } }
  function applyLayout() {
    LAY = layoutOf(VW, VH, THREE_ON); camera.aspect = LAY.main.w / LAY.main.h; camera.updateProjectionMatrix();
    for (const k of ['finger', 'bow'] as const) { const r = LAY[k], d = panes[k].d; if (!r) { d.style.display = 'none'; continue; } d.style.display = 'block'; d.style.left = r.x + 'px'; d.style.top = r.y + 'px'; d.style.width = r.w + 'px'; d.style.height = r.h + 'px'; }
    const par = el && el.parentElement; if (par) { par.style.setProperty('--main-w', LAY.main.w + 'px'); par.style.setProperty('--main-b', VH - LAY.main.y - LAY.main.h + 'px'); }
  }
  function setThree(on: boolean) { if (on === THREE_ON) return; THREE_ON = on; if (sized) { applyLayout(); onResized && onResized(); } }
  function applySize() { if (!el) return; const w = el.clientWidth, h = el.clientHeight; if (!w || !h) return; renderer.setSize(w, h, false); VW = w; VH = h; applyLayout(); sized = true; onResized && onResized(); }
  function attach(box: HTMLElement) {
    if (el === box) return; if (ro) ro.disconnect(); el = box; box.appendChild(cvs); box.appendChild(ov); sized = false;
    ro = new ResizeObserver(() => { clearTimeout(rT); if (!sized) applySize(); else rT = setTimeout(applySize, 120); }); ro.observe(box);
  }
  const vp = (r: Rect) => { renderer.setViewport(r.x, VH - r.y - r.h, r.w, r.h); renderer.setScissor(r.x, VH - r.y - r.h, r.w, r.h); };
  // t in seconds
  let renderMs = 0, slowN = 0, fastN = 0;
  function draw(t: number) {
    if (!sized) applySize();
    let f0 = 0, f1 = 0, al = 0;
    if (C) {
      const x = Math.max(0, Math.min(C.NF - 1, t * C.FPS)); f0 = Math.floor(x); al = x - f0;
      f1 = Math.min(C.NF - 1, f0 + 1); if (f1 === f0) al = 0;
      pose(f0, f1, al);
      if (C.bowG.visible) drawBow(f0, f1, al);
      drawStrings(f0, f1, al); drawHands(f0, f1, al);
    }
    const t0 = performance.now(); vp(LAY.main); renderer.render(scene, camera);
    if (LAY.finger && LAY.bow && C && C.TR) { aimClose('finger', LAY.finger, f0, f1, al); vp(LAY.finger); renderer.render(scene, ccam); aimClose('bow', LAY.bow, f0, f1, al); vp(LAY.bow); renderer.render(scene, ccam); }
    else if (LAY.finger && LAY.bow) { vp(LAY.finger); renderer.render(scene, camera); vp(LAY.bow); renderer.render(scene, camera); }
    const ms = performance.now() - t0; renderMs = renderMs * 0.9 + ms * 0.1;
    // adaptive pixel ratio: down to 1 (then 0.75 on very slow GPUs) when renders run long, back up to the cap when they are cheap
    if (renderMs > 14) { if (++slowN > 30) { const pr = renderer.getPixelRatio(), next = pr > 1 ? 1 : pr > 0.75 ? 0.75 : pr; if (next !== pr) renderer.setPixelRatio(next); slowN = 0; renderMs = 8; } } else slowN = 0;
    if (renderMs < 5) { if (++fastN > 120) { const pr = renderer.getPixelRatio(); if (pr < prCap) renderer.setPixelRatio(Math.min(prCap, pr + 0.25)); fastN = 0; } } else fastN = 0;
  }

  // mirrored: the android's pose is reflected across x = 0 in the bone matrices (the skinning cancels a parent's scale, so the reflection has to be written
  // there), and the root's scale.x = -1 makes the mesh's determinant negative, so three flips the face winding by itself; the cello group is scaled the same way
  function setMirror(on: boolean) { MIR = on; root.scale.x = on ? -1 : 1; BR.scale.x = on ? -1 : 1; root.updateMatrixWorld(true); }
  function setCam(name: string) { const [e, t, fov] = CAMS[name] || CAMS.perf, k = MIR ? -1 : 1; camera.fov = fov; camera.updateProjectionMatrix(); camera.position.copy(Bv([e[0] * k, e[1], e[2]])); controls.target.copy(Bv([t[0] * k, t[1], t[2]])); controls.update(); }
  function setCamRaw(pos: number[], tgt: number[]) { camera.fov = 34; camera.updateProjectionMatrix(); camera.position.fromArray(pos); controls.target.fromArray(tgt); controls.update(); }
  const getCam = () => ({ pos: camera.position.toArray().map((x) => +x.toFixed(3)), tgt: controls.target.toArray().map((x) => +x.toFixed(3)) });
  function orbit(dt: number) { const t = controls.target, p = orbV.copy(camera.position).sub(t); p.applyAxisAngle(UP, dt * 0.35); camera.position.copy(t).add(p); controls.update(); }
  function setXray(on: boolean) { skin.transparent = on; skin.opacity = on ? 0.5 : 1; skin.depthWrite = !on; skin.needsUpdate = true; }
  return { attach, canvas: cvs, setThree, setLabels, get layout() { return LAY; }, setClip, setView, setMirror, draw, setCam, setCamRaw, getCam, orbit, setXray, setTwist, benchTwist, twistDiff, twistInfo: () => TWS.map((S) => ({ tUF: S.tUF * 180 / Math.PI, tFH: S.tFH * 180 / Math.PI })), skinned: (i: number, o: THREE.Vector3) => mesh.getVertexPosition(i, o), mesh, get twistOn() { return TW_ON; }, controls, renderer, get last() { return C && C.last; }, get renderMs() { return renderMs; }, get clip() { return C; } };
}
