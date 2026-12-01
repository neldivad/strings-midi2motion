// review.ts: the checking tools, fed only by a cello.motion/1 file: the events normalised per hand (spans for the lanes), the mistakes
// (events with ok: false), the checks, the tally to the playhead, a cumulative mistakes chart and the zoomed event lane.
// Both hands always show together (a bow lane and a finger lane per string on one time axis).
import { HCOL, BAD, rowHand, rowLabel, box, DPR, ticks, articOf, type Grid } from './lanes';

export const SNAMES = ['C', 'G', 'D', 'A'];
const NOTE = ['C', 'C♯', 'D', 'E♭', 'E', 'F', 'F♯', 'G', 'A♭', 'A', 'B♭', 'B'];
export const noteName = (m: number) => `${NOTE[((m % 12) + 12) % 12]}${Math.floor(m / 12) - 1}`;
export const KIND: Record<string, string> = { stop: 'stop', release: 'release', shift: 'shift', stroke_start: 'stroke start', stroke_end: 'stroke end', crossing: 'string crossing' };
export const SPAN_KINDS = new Set(['stop', 'stroke_start']);
const dec16 = (s: any): Int16Array => { if (Array.isArray(s)) return Int16Array.from(s); const b = atob(s || ''), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return new Int16Array(u.buffer); };
export { dec16 };
// The two hands are known by their ROLE, not their letter: 'B' = the bow hand, 'F' = the finger hand (the one that stops the strings).
// A file's hands.<letter>.role ("bow" | "stop") says which letter is which; without it a right-handed player has the bow in R. The file's
// top-level `handedness` ("right" | "left", missing = right) says whose solve it is. The page's handedness switch can differ from the file's:
// then the whole scene is shown mirrored (a preview, not a solve).
export const ROLES = ['F', 'B'] as const;
export const ROLE_NAME: Record<string, string> = { F: 'Finger hand', B: 'Bow hand' };
export const fileHanded = (M: any) => (M && M.handedness === 'left' ? 'left' : 'right');
export const roleOfLetter = (M: any, letter: string) => { const r = M && M.hands && M.hands[letter] && M.hands[letter].role; if (r === 'bow') return 'B'; if (r === 'stop') return 'F'; const left = fileHanded(M) === 'left'; return (letter === 'L') === left ? 'B' : 'F'; };
export const letterOfRole = (M: any, role: string) => (roleOfLetter(M, 'L') === role ? 'L' : 'R');
export const isMirrored = (M: any, ui: string) => !!M && ui !== fileHanded(M);
// which side of the player's body a role's hand is on in what the page shows ('left' | 'right')
export const sideOf = (M: any, role: string, mirrored: boolean) => ((letterOfRole(M, role) === 'L') !== mirrored ? 'left' : 'right');

// the miss tolerance the page draws a miss line past: hands.<L|R>.tol_mm, else the file's tol_mm, else 6 mm
export const tolOf = (M: any, h: string) => +(M && M.hands && M.hands[h] && M.hands[h].tol_mm) || +(M && M.tol_mm) || 6;

// ───────── build: events, rows, mistakes, checks ─────────
export function buildReview(M: any) {
  const names: string[] = ((M.instrument && M.instrument.strings) || []).map((s: any) => String(s.id)); const SN = names.length ? names : SNAMES;
  const sIdx = (v: any) => (typeof v === 'number' ? (v >= 0 && v < SN.length ? v : -1) : typeof v === 'string' && v ? SN.indexOf(v.toUpperCase()) : -1);
  const ev: any[] = []; const last: Record<string, number> = { F: -1, B: -1 };
  const raw = (M.events || []).map((e: any, k: number) => ({ e, k })).sort((a: any, b: any) => (+a.e.t - +b.e.t) || a.k - b.k);
  for (const { e } of raw) {
    const hand = e.hand === 'R' ? 'R' : 'L', role = roleOfLetter(M, hand); let str = sIdx(e.string); if (str < 0) str = last[role] ?? -1; else last[role] = str;
    const miss = e.miss_mm != null && Number.isFinite(+e.miss_mm) ? +e.miss_mm : null;
    const nm = typeof e.note === 'number' ? noteName(e.note) : typeof e.note === 'string' ? e.note : '';
    ev.push({ t: +e.t, t1: null as number | null, hand, role, kind: String(e.kind || 'event'), str, sname: str >= 0 ? SN[str] : '?', finger: e.finger, pos: e.pos, note: nm, target: e.target, miss, ok: e.ok !== false, raw: e, row: `${role}:${str >= 0 ? SN[str] : '?'}` });
  }
  // spans: a stop lasts until the next release / shift / stop on its string; a stroke until its stroke_end (or the next start)
  for (let i = 0; i < ev.length; i++) { const a = ev[i]; if (!SPAN_KINDS.has(a.kind)) continue;
    for (let j = i + 1; j < ev.length; j++) { const b = ev[j]; if (b.role !== a.role) continue;
      if (a.kind === 'stop' && b.str === a.str && ['release', 'shift', 'stop'].includes(b.kind)) { a.t1 = b.t; break; }
      if (a.kind === 'stroke_start' && ['stroke_end', 'stroke_start'].includes(b.kind)) { a.t1 = b.t; break; } }
    if (a.t1 == null) a.t1 = a.t + 0.2; }
  // rows: per string, a bow lane over a finger lane, on one time axis (both hands always together)
  const used = [...new Set(ev.map((e) => e.str))].sort((a, b) => (a < 0 ? 99 : a) - (b < 0 ? 99 : b)); const rowsAll: string[] = [];
  for (const s of used) { const nm = s >= 0 ? SN[s] : '?'; rowsAll.push(`B:${nm}`, `F:${nm}`); }
  const checks = Object.entries(M.checks || {}).map(([name, c]: [string, any]) => {
    const fr = Array.isArray(c.frames) ? c.frames : null; const first = fr && fr.length ? +fr[0] : null;
    return { name, pass: !!c.pass, value: c.value, limit: c.limit, nframes: fr ? fr.length : Number.isFinite(+c.frames) ? +c.frames : null, first, text: c.text || '', role: c.hand === 'L' || c.hand === 'R' ? roleOfLetter(M, c.hand) : 'body' };
  });
  const vibN = (M.notes || []).filter((n: any) => +n[7] > 0).map((n: any) => ({ t: +n[0], d: +n[8] || 1 })); const vibAt = (t: number) => vibN.some((n: any) => Math.abs(t + 0.05 - n.t) < 0.06);      // a stop event sits 0.05 s before its note
  return { vibAt, dur: Math.max(0.001, (M.frames - 1) / (M.fps || 30)), ev, rows: rowsAll, mist: [] as any[], judged: [] as any[], ext: [] as any[], checks, names: SN };
}
export type Review = ReturnType<typeof buildReview>;

// ───────── the judgement the tally and the mistakes list read ─────────
// Every stop, stroke start, crossing and shift is one judged item, put in one category; a note in `notes` with no stop or stroke under it is "missed".
//   perfect / good   inside the tolerance (perfect: under a third of it), on time
//   early / late     inside the tolerance but the bow came in > 120 ms early, or a finger / bow > 60 ms after the note
//   tol              a finger or bow contact missed its target by more than the tolerance
//   wrong            the event's string is not the note's string
//   missed           a note nobody played (no stop or stroke under it)
//   crossing         a string crossing the solver marked not ok
// and the file's own run-level faults as "extras": bow drift, wrist clamp (failed checks), collisions (the body x cello runs).
export const CATS = ['perfect', 'good', 'early', 'late', 'tol', 'wrong', 'missed', 'crossing'];
export const CAT_LABEL: Record<string, string> = { perfect: 'perfect', good: 'good', early: 'early', late: 'late', tol: 'over tolerance', wrong: 'wrong string', missed: 'missed note', crossing: 'bad crossing', drift: 'bow drift', wrist: 'wrist clamp', collision: 'collisions' };
export const EXT: [string, string][] = [['drift', 'bow drift'], ['wrist', 'wrist clamp'], ['collision', 'collisions']];
export const COL: Record<string, string> = { perfect: '#78eba0', good: '#ebdc5a', early: '#ffa03c', late: '#ffa03c', tol: '#ff8c5c', wrong: '#be78ff', missed: '#ff5c5c', crossing: '#ffd65a', drift: '#78dcff', wrist: '#ff8c28', collision: '#ff2828' };
const ERR = new Set(['tol', 'wrong', 'missed', 'crossing']);
// the cumulative chart's lines: an error type each (good is not an error)
export const TYPES: [string, string, string][] = [['missed', 'missed note', COL.missed], ['tol', 'over tolerance', COL.tol], ['wrong', 'wrong string', COL.wrong], ['timing', 'early / late', COL.early], ['crossing', 'bad crossing', COL.crossing], ['drift', 'bow drift', COL.drift], ['wrist', 'wrist clamp', COL.wrist], ['collision', 'collisions', COL.collision]];
const TYPE_OF: Record<string, string> = { missed: 'missed', tol: 'tol', wrong: 'wrong', early: 'timing', late: 'timing', crossing: 'crossing', drift: 'drift', wrist: 'wrist', collision: 'collision' };
const J_KINDS = new Set(['stop', 'stroke_start', 'crossing', 'shift']);
const who = (e: any) => `${ROLE_NAME[e.role]} · ${e.sname} string${e.role === 'F' && e.finger != null && e.finger !== '' && e.finger !== 0 ? ` · finger ${e.finger}` : ''}`;

export function judge(M: any, R: Review, notes: any[]) {
  const FPS = M.fps || 30, dur = Math.max(0.001, (M.frames - 1) / FPS), J: any[] = [];
  for (const e of R.ev) { if (!J_KINDS.has(e.kind)) continue; const tol = tolOf(M, e.hand);
    const n = notes.find((x) => Math.abs(x.t - e.t) < 0.3 && (e.kind === 'crossing' || typeof e.raw.note !== 'number' || e.raw.note < 0 || e.raw.note === x.midi)), dt = n ? e.t - n.t : 0;
    let cat: string;
    if (!e.ok) cat = e.kind === 'crossing' ? 'crossing' : 'tol';
    else if (n && e.kind !== 'crossing' && e.str >= 0 && n.str >= 0 && e.str !== n.str) cat = 'wrong';
    else if (e.kind === 'stroke_start' && dt < -0.12) cat = 'early';
    else if ((e.kind === 'stroke_start' || e.kind === 'stop') && dt > 0.06) cat = 'late';
    else cat = e.miss != null && e.miss > tol / 3 ? 'good' : 'perfect';
    J.push({ t: e.t, cat, role: e.role, e, note: n || null }); }
  for (const n of notes) { const played = n.matched.some((e: any) => e.kind === 'stop' || e.kind === 'stroke_start'); if (!played) J.push({ t: n.t + 0.1, cat: 'missed', role: n.finger > 0 ? 'F' : 'B', e: null, note: n }); }
  J.sort((a, b) => a.t - b.t);
  const ext: any[] = [];
  for (const r of M.collisions || []) ext.push({ t: r.f0 / FPS, end: (r.f1 + 1) / FPS, type: 'collision', role: 'body', reason: `penetration up to ${r.max_mm} mm for ${r.f1 - r.f0 + 1} frames${r.pairs ? ': ' + r.pairs.join(', ') : ''} (a hard limit)` });
  for (const c of R.checks) { if (c.pass) continue; const type = /drift/i.test(c.name) ? 'drift' : /wrist clamp/i.test(c.name) ? 'wrist' : ''; if (!type) continue;
    ext.push({ t: c.first != null ? c.first / FPS : dur, end: c.first != null ? c.first / FPS : dur, type, role: c.role, reason: `${c.name}: ${typeof c.value === 'number' ? +c.value.toFixed(2) : c.value}${c.limit != null ? ` (limit ${c.limit})` : ''}${c.nframes ? `, ${c.nframes} frames` : ''}` }); }
  ext.sort((a, b) => a.t - b.t);
  const mist: any[] = [];
  for (const j of J) { if (!ERR.has(j.cat)) continue; const e = j.e, bits: string[] = [];
    if (j.cat === 'missed') { bits.push('no stop or stroke under this note'); } else { const tol = tolOf(M, e.hand); if (j.cat === 'wrong') bits.push(`string ${e.sname}, the note is on ${R.names[j.note.str]}`); else if (e.miss != null) bits.push(`${e.miss.toFixed(1)} mm from its target (limit ${tol} mm)`); else bits.push('outside the test tolerance'); if (e.note) bits.push(e.note); if (e.pos != null && e.pos !== '') bits.push(`position ${e.pos}`); }
    mist.push({ t: j.t, end: e ? e.t1 ?? e.t : j.t, hand: j.role, cat: CAT_LABEL[j.cat], type: TYPE_OF[j.cat], kind: e ? e.kind : 'note', piece: e ? who(e) : `${ROLE_NAME[j.role]} · ${R.names[j.note.str] ?? '?'} string · ${j.note.midi ? noteName(j.note.midi) : ''}`, reason: bits.join(' · '), col: COL[j.cat], e, note: j.note, i: -1 }); }
  for (const x of ext) mist.push({ t: x.t, end: x.end, hand: x.role, cat: CAT_LABEL[x.type], type: x.type, kind: x.type, piece: x.type === 'collision' ? 'body × cello' : `${ROLE_NAME[x.role] || 'run'}`, reason: x.reason, col: COL[x.type], e: null, note: null, i: -1 });
  mist.sort((a, b) => a.t - b.t); mist.forEach((m, i) => { m.i = i; });
  R.judged = J; R.ext = ext; R.mist = mist;
  for (const n of notes) { const m = mist.find((x) => x.note === n || (x.e && n.matched.includes(x.e))); n.mist = m || null; n.ok = !m; }
}

// the mistakes the filters show (the drum page's checkboxes, here: collisions · run-level extras · good events too)
export function filterMist(R: Review, mf: any): any[] {
  return R.mist.filter((m: any) => (mf.col || m.type !== 'collision') && (mf.ext || !['drift', 'wrist'].includes(m.type))).map((m: any) => ({ ...m, ok: false }));
}
// the list rows: the mistakes, and with mf.good every event that passed too
export function listFor(R: Review, mf: any) {
  const bad = filterMist(R, mf); if (!mf.good) return bad;
  const good = R.judged.filter((j: any) => !ERR.has(j.cat) && j.e).map((j: any, k: number) => ({ t: j.t, end: j.e.t1 ?? j.t, hand: j.role, cat: CAT_LABEL[j.cat], type: j.cat, kind: j.e.kind, piece: who(j.e), reason: [j.e.miss != null ? `${j.e.miss.toFixed(1)} mm` : '', j.e.note, j.e.pos != null && j.e.pos !== '' ? `position ${j.e.pos}` : ''].filter(Boolean).join(' · '), col: COL[j.cat], e: j.e, note: null, i: 1000 + k, ok: true }));
  return [...bad, ...good].sort((a, b) => a.t - b.t);
}
// the checks, failing first
export const checksFor = (R: Review) => [...R.checks].sort((a, b) => Number(a.pass) - Number(b.pass));

// ───────── the tally to the playhead ─────────
export function count(R: Review, t: number) {
  const c: Record<string, number> = Object.fromEntries(CATS.map((k) => [k, 0])), ext: Record<string, number> = { drift: 0, wrist: 0, collision: 0 }, lb: Record<string, number[]> = { B: [0, 0, 0, 0], F: [0, 0, 0, 0] };
  for (const j of R.judged) { if (j.t > t + 1e-9) continue; c[j.cat]++; const L = (lb[j.role] ||= [0, 0, 0, 0]); if (j.cat === 'crossing') continue; L[['perfect', 'good', 'early', 'late'].includes(j.cat) ? 0 : j.cat === 'tol' ? 1 : j.cat === 'missed' ? 2 : 3]++; }
  for (const x of R.ext) if (x.t <= t + 1e-9 || t >= R.dur - 1e-6) ext[x.type]++;
  const hits = c.perfect + c.good + c.early + c.late, notes = hits + c.tol + c.wrong + c.missed;
  return { c, ext, lb, hits, notes, acc: notes ? (100 * hits) / notes : 0 };
}
export function series(R: Review) { const s: Record<string, number[]> = {}; for (const m of R.mist) if (m.type) (s[m.type] ||= []).push(m.t); for (const j of R.judged) if (j.cat === 'early' || j.cat === 'late') (s.timing ||= []).push(j.t); for (const k in s) s[k].sort((a, b) => a - b); return s; }
export function cumAt(times: number[], t: number) { let lo = 0, hi = times.length; while (lo < hi) { const m = (lo + hi) >> 1; if (times[m] <= t) lo = m + 1; else hi = m; } return lo; }

// ───────── the cumulative mistakes chart: one line per hand, the playhead on it ─────────
export class CumChart {      // a base canvas (axes + the full lines, dim) and a top canvas (the lines up to the playhead, bright, + the playhead)
  [k: string]: any;
  constructor(base: HTMLCanvasElement, top: HTMLCanvasElement) { this.cv = base; this.top = top; this.R = null; this.dur = 1; this.s = {}; this.dirty = true; this.lastX = -1; this.bright = document.createElement('canvas'); }
  set(R: Review | null, dur: number) { this.R = R; this.dur = dur; this.s = R ? series(R) : {}; this.dirty = true; }
  resized() { this.dirty = true; }
  geom() { const { w, h } = box(this.cv), L = 26, B = h - 14, T = 6; const keys = TYPES.filter(([k]) => this.s[k] && this.s[k].length).map(([k, , c]) => [k, c] as [string, string]), max = Math.max(1, ...keys.map(([k]) => this.s[k].length));
    return { w, h, L, B, T, keys, max, X: (tt: number) => L + (tt / this.dur) * (w - L - 6), Y: (n: number) => B - (n / max) * (B - T) }; }
  lines(g: CanvasRenderingContext2D, G: any, alpha: number, width: number) { for (const [k, col] of G.keys) { const ts = this.s[k]; g.beginPath(); let n = 0; g.moveTo(G.X(0), G.Y(0)); for (const tt of ts) { const x = G.X(tt); g.lineTo(x, G.Y(n)); n++; g.lineTo(x, G.Y(n)); } g.lineTo(G.X(this.dur), G.Y(n)); g.strokeStyle = col; g.globalAlpha = alpha; g.lineWidth = width; g.stroke(); } g.globalAlpha = 1; }
  paintBase() {
    const dpr = Math.min(2, devicePixelRatio || 1), G = this.geom(); this.dirty = false; this.lastX = -1; if (!G.w || !G.h) return;
    for (const c of [this.cv, this.bright]) { c.width = Math.round(G.w * dpr); c.height = Math.round(G.h * dpr); }
    const g = this.cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.fillStyle = '#14151d'; g.fillRect(0, 0, G.w, G.h);
    g.font = '10px system-ui, sans-serif'; g.fillStyle = '#8b8ea6'; g.textBaseline = 'middle'; g.fillText(String(G.max), 4, G.T + 2); g.fillText('0', 4, G.B); g.fillStyle = '#2c2e3d'; g.fillRect(G.L, G.B, G.w - G.L - 6, 1); g.fillRect(G.L, G.T, 1, G.B - G.T);
    if (!G.keys.length) { g.fillStyle = '#8b8ea6'; g.fillText(this.R ? 'no errors in this clip' : '', G.L + 8, (G.T + G.B) / 2); }
    g.textAlign = 'right'; g.fillStyle = '#8b8ea6'; g.fillText(`${this.dur.toFixed(1)} s`, G.w - 6, G.h - 6); g.textAlign = 'left';
    this.lines(g, G, 0.25, 1);
    const b = this.bright.getContext('2d'); b.setTransform(dpr, 0, 0, dpr, 0, 0); b.clearRect(0, 0, G.w, G.h); this.lines(b, G, 1, 1.6); this.G = G;
  }
  draw(t: number) {
    if (this.dirty || this.cv.width !== Math.round(box(this.cv).w * DPR())) this.paintBase();
    const G = this.G; if (!G || !G.w) return; const xp = Math.round(G.X(Math.min(Math.max(0, t), this.dur)) * 2) / 2; if (xp === this.lastX) return; this.lastX = xp;
    const dpr = Math.min(2, devicePixelRatio || 1), top = this.top; if (top.width !== this.cv.width || top.height !== this.cv.height) { top.width = this.cv.width; top.height = this.cv.height; }
    const g = top.getContext('2d'); g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, top.width, top.height);
    const sw = Math.max(1, Math.round(xp * dpr)); g.drawImage(this.bright, 0, 0, sw, top.height, 0, 0, sw, top.height);
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.fillStyle = '#fff'; g.fillRect(xp - 0.5, G.T - 2, 1.5, G.B - G.T + 4);
  }
}

// ───────── the zoomed event lane: rows = hand + string, time runs right to left under NOW ─────────
const BG = '#101118', LANE = '#181922', LANE2 = '#14151d', GRID = '#2a2c3a', BARL = '#4a4d64', DIM = '#8b8ea6';
export class Lane {
  [k: string]: any;
  constructor(cv: HTMLCanvasElement, onSeek: (t: number) => void) {
    this.cv = cv; this.R = null; this.rows = []; this.onSeek = onSeek; this.XL = 74; this.M = null; this.t = 0; this.key = '';
    cv.addEventListener('pointerdown', (e) => { if (!this.R) return; const r = cv.getBoundingClientRect(); this.onSeek(this.t + ((e.clientX - r.left) - this.XN()) / this.PPS()); });
  }
  set(R: Review | null, M: any) { this.R = R; this.M = M; this.key = ''; }
  setRows(rows: string[]) { this.rows = rows; this.key = ''; }
  resized() { this.key = ''; }
  XN() { return this.XL + (this.w - this.XL) * 0.32; }
  PPS() { return (this.w - this.XL) / this.zoom; }
  draw(t: number, o: { zoom: number; loop: number[] | null; hl: any; grid: Grid; layered: boolean }) {      // o.hl = the selected mistake
    const cv = this.cv, dpr = DPR(), { w, h } = box(cv); if (!w || !h) return;
    const key = `${w}x${h}@${dpr}|${o.zoom}|${this.rows.join()}|${o.layered}`;
    if (key !== this.key) { this.key = key; cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); this.drawn = null; }
    this.w = w; this.h = h; this.zoom = o.zoom;
    if (this.drawn && t === this.lt && o.loop === this.ll && o.hl === this.lh && o.grid === this.lg) return; this.drawn = true; this.lt = t; this.ll = o.loop; this.lh = o.hl; this.lg = o.grid; this.t = t;
    const g = cv.getContext('2d')!; g.setTransform(dpr, 0, 0, dpr, 0, 0); if (o.layered) g.clearRect(0, 0, w, h); else { g.fillStyle = BG; g.fillRect(0, 0, w, h); } const R = this.R; if (!R) return;
    const TOP = 20, BOT = 4, XL = this.XL, xn = this.XN(), pps = this.PPS(), X = (tt: number) => xn + (tt - t) * pps, rows = this.rows, rowh = (h - TOP - BOT) / Math.max(1, rows.length), RI = Object.fromEntries(rows.map((r, i) => [r, i]));
    g.font = '11px system-ui, sans-serif'; g.textBaseline = 'middle';
    if (!o.layered) rows.forEach((r, j) => { g.fillStyle = j % 2 ? LANE2 : LANE; g.fillRect(XL, TOP + j * rowh, w - XL, rowh); });
    if (!rows.length) { g.fillStyle = DIM; g.fillText('no events in this clip', XL + 10, TOP + 14); }
    if (!o.layered) for (const k of ticks(o.grid, t - (xn - XL) / pps, t + (w - xn) / pps, this.zoom)) { const x = X(k.t); if (x < XL) continue; g.fillStyle = k.major ? BARL : GRID; g.fillRect(Math.round(x), TOP, 1, h - TOP - BOT); if (k.label) { g.fillStyle = DIM; g.font = '10px system-ui, sans-serif'; g.fillText(k.label, x + 3, 8); } }
    g.font = '11px system-ui, sans-serif';
    for (const e of R.ev) { const i = RI[e.row]; if (i == null) continue; const x = X(e.t), x1 = X(e.t1 ?? e.t); if (x1 < XL || x > w) continue; const y = TOP + i * rowh + 2, hh = Math.max(3, rowh - 4), col = HCOL[e.role], past = e.t <= t + 1e-6; g.globalAlpha = past ? 0.95 : 0.45;
      const A = articOf(e.raw.artic); const vb = e.role === 'F' && e.kind === 'stop' && R.vibAt && R.vibAt(e.t);
      if (e.t1 != null) { g.fillStyle = col; g.fillRect(x, y, Math.max(3, x1 - x), hh); if (A) { g.fillStyle = A.c; g.fillRect(x, y, Math.max(3, x1 - x), 3); } if (rowh > 16 && x1 - x > 30) { g.fillStyle = '#0d0f18'; g.font = '10px system-ui, sans-serif'; g.fillText(e.role === 'F' ? `f${e.finger ?? ''} ${e.note || ''}${A ? ' ' + A.tag : ''}${vb ? ' ~' : ''}` : `${e.kind === 'stroke_start' ? (e.raw.dir || (e.raw.pos === 'down' || e.raw.pos === 'up' ? e.raw.pos : 'stroke')) + (A ? ' ' + A.tag : '') : ''}`, x + 3, y + hh / 2); g.font = '11px system-ui, sans-serif'; } }
      else if (e.kind === 'crossing') { g.fillStyle = col; g.beginPath(); g.moveTo(x, y); g.lineTo(x + hh / 2, y + hh / 2); g.lineTo(x, y + hh); g.lineTo(x - hh / 2, y + hh / 2); g.closePath(); g.fill(); }
      else if (e.kind === 'shift') { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); g.moveTo(x - 6, y + hh); g.lineTo(x + 6, y); g.stroke(); g.lineWidth = 1; }
      else { g.fillStyle = col; g.fillRect(x - 1, y, 2, hh); g.fillRect(x - 4, y, 8, 2); }
      g.globalAlpha = 1;
      if (!e.ok) { g.strokeStyle = BAD; g.lineWidth = 2; g.strokeRect(x - 3, y - 1, Math.max(6, x1 - x + 6), hh + 2); g.lineWidth = 1; if (rowh > 15 && past) { g.fillStyle = BAD; g.fillText(e.miss != null ? `${e.miss.toFixed(0)} mm` : 'miss', Math.max(x1, x) + 8, y + hh / 2); } } }
    if (!o.layered) { g.fillStyle = BG; g.fillRect(0, 0, XL, h); } else { g.fillStyle = 'rgba(16,17,24,0.82)'; g.fillRect(0, 0, XL, h); }
    rows.forEach((r, i) => { g.fillStyle = HCOL[rowHand(r)]; g.fillRect(XL - 4, TOP + i * rowh + 1, 2, rowh - 2); g.fillStyle = DIM; if (rowh >= 9) g.fillText(rowLabel(r).slice(0, 12), 6, TOP + i * rowh + rowh / 2); });
    if (o.loop) { const xa = Math.max(XL, X(o.loop[0])), xb = Math.min(w, X(o.loop[1])); if (xb > xa) { g.fillStyle = 'rgba(110,205,225,0.08)'; g.fillRect(xa, TOP, xb - xa, h - TOP - BOT); g.fillStyle = '#6ecde1'; g.fillRect(xa, TOP - 2, xb - xa, 2); } }
    if (o.hl) { const xa = X(o.hl.t), xb = X(o.hl.end); g.strokeStyle = '#fff'; g.setLineDash([3, 3]); g.strokeRect(Math.max(XL, xa - 8), TOP, Math.max(16, xb - xa + 16), h - TOP - BOT); g.setLineDash([]); }
    g.fillStyle = '#fff'; g.fillRect(xn, TOP - 4, 2, h - TOP);
  }
}
