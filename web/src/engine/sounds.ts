// sounds.ts: the cello's SAMPLE sound. Three parts, all dry, no compressor (a static gain per sample only):
//   1. the articulation map: a label in the file's notes -> a voice (VOICE below; written out in work/sound_map_v001.md)
//   2. the plan: the clip's notes -> sound events, two lists: 'midi' (the notes as written) and 'hits' (WHEN the solved motion made each sound:
//      the bow landing on the string, the pluck / snap / knock event, the finger's stop) with the note's length from the bow's stroke end
//   3. the bank + voice(): the CC0 sample sets (Karoryfer x bigcat solo cello, VSCO 2 CE cello section) fetched on demand, and one voice = a few
//      sample "parts" through filters and an envelope. voice() takes any BaseAudioContext, so the page and the offline proof render the same code.
// Files: the map.json beside each library (data/sounds/<lib>/map.json) says which sample is which; only the files a clip's plan names are fetched.
import { dec16, type Review } from './review';

// ───────── 1. the articulation map ─────────
export type Ev = { t: number; midi: number; vel: number; dur: number; v: string; art: string; vib: number; cont: boolean; xf: number; k: number; str: string; spot: string; gap: number; ni: number };
const XF = 0.09;                                  // the legato crossfade (s): the sound's recipe from the proof (work/sound_libs_v001.md)
export const VOICE: Record<string, string> = {
  detache: 'sus', sustain: 'sus', tenuto: 'sus', legato: 'sus', portato: 'sus', espressivo: 'sus', arco: 'sus',
  staccato: 'stac', staccatissimo: 'stac', spiccato: 'spic', sautille: 'saut', ricochet: 'ric', jete: 'ric', saltando: 'ric',
  accent: 'marc', accent_swerve: 'marc', swerve: 'marc', marcato: 'marc', martele: 'marc', sforzando: 'sfz', sfz: 'sfz', fortepiano: 'fp', fp: 'fp',
  tremolo: 'trem', tremolo_measured: 'tremm', tremolo_m: 'tremm',
  pizz: 'pizz', pizzicato: 'pizz', pizz_thumb: 'thumb', thumb_pizz: 'thumb', bartok: 'bartok', bartok_pizzicato: 'bartok', snap_pizzicato: 'bartok', snap: 'bartok', lhpizz: 'lhpizz',
  knock_tip: 'knock', knock_knuckle: 'knock', knock: 'knock', col_legno_battuto: 'clb', col_legno: 'clb', col_legno_tratto: 'clt',
  sul_tasto: 'tasto', tasto: 'tasto', sul_ponticello: 'pont', sul_pont: 'pont', ponticello: 'pont', flautando: 'flaut',
};
export const VOICE_NAME: Record<string, string> = { sus: 'sustain', stac: 'staccato', spic: 'spiccato', saut: 'sautillé', ric: 'ricochet', marc: 'accent / marcato', sfz: 'sforzando', fp: 'fortepiano', trem: 'tremolo', tremm: 'measured tremolo', pizz: 'pizzicato', thumb: 'thumb pizzicato', bartok: 'Bartók pizzicato', lhpizz: 'left-hand pizzicato', knock: 'knock', clb: 'col legno battuto', clt: 'col legno tratto', tasto: 'sul tasto', pont: 'sul ponticello', flaut: 'flautando' };
const SUSTAINED = new Set(['sus', 'tasto', 'pont', 'flaut']);           // the voices that take vibrato and join into a slur
const HELD = new Set(['sus', 'tasto', 'pont', 'flaut', 'clt', 'trem']);   // the stroke's end (not the note column) ends the note in the performance
const BOUNCE = new Set(['spic', 'saut', 'ric', 'clb', 'tremm']);          // the hair lands on the string at the sound: use the contact edge
export const artKey = (a: any) => String(a || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
export function voiceOf(label: string): { v: string; mapped: boolean } {
  const k = artKey(label); if (!k) return { v: 'sus', mapped: true };
  return VOICE[k] ? { v: VOICE[k], mapped: true } : { v: 'sus', mapped: false };      // trill, mordent, grace, slide, harmonics ...: a plain sustain, listed once
}

// ───────── 2. the plan ─────────
export type Plan = { midi: Ev[]; hits: Ev[]; unmapped: Record<string, number>; counts: Record<string, number>; silent: number };
export function buildPlan(M: any, R: Review, rollNotes: any[]): Plan {
  const FPS = M.fps || 30, NF = M.frames || 0;
  const bowObj = M.bow && typeof M.bow === 'object' && !Array.isArray(M.bow) ? M.bow : null, bcSrc = (bowObj && bowObj.bow_contact) || M.bow_contact, BC = bcSrc ? dec16(bcSrc) : new Int16Array(0);
  const on = (f: number) => f >= 0 && f < NF && BC.length >= (f + 1) * 3 && BC[f * 3] >= 0;                // the hair on a string at frame f
  // the landing nearest to t: a rising edge of the contact inside [t-0.2, t+0.12]; else the contact already there at t; else null
  const edgeUsed = new Set<number>();
  const landing = (t: number) => { let best: number | null = null; const f0 = Math.max(1, Math.floor((t - 0.2) * FPS)), f1 = Math.ceil((t + 0.12) * FPS);
    for (let f = f0; f <= f1; f++) if (on(f) && !on(f - 1) && !edgeUsed.has(f) && (best == null || Math.abs(f / FPS - t) < Math.abs(best - t))) best = f / FPS;
    if (best != null) { edgeUsed.add(Math.round(best * FPS)); return best; } const f = Math.round(t * FPS); return on(f) || on(f - 1) || on(f + 1) ? t : null; };
  let raw: any[] = (M.notes || []).map((n: any) => ({ t: +n[0], midi: +n[1], vel: +n[2] || 80, str: typeof n[3] === 'string' ? n[3] : '', art: typeof n[5] === 'string' ? n[5] : '', slur: +n[6] || 0, vib: +n[7] || 0, dur: +n[8] || 0, mode: typeof n[9] === 'string' ? n[9] : '' })).sort((a: any, b: any) => a.t - b.t);
  let fromStops = false;
  if (!raw.length) { fromStops = true; raw = R.ev.filter((e) => e.kind === 'stop' && typeof e.raw.note === 'number').map((e) => ({ t: e.t, midi: e.raw.note, vel: 80, str: e.sname, art: '', slur: 0, vib: 0, dur: 0, mode: '' })); raw.sort((a, b) => a.t - b.t); }
  const unmapped: Record<string, number> = {}, counts: Record<string, number> = {};
  const vo = raw.map((n: any) => { const lab = n.mode && n.mode !== 'arco' ? n.mode : n.art; const r = voiceOf(lab); if (!r.mapped) unmapped[lab] = (unmapped[lab] || 0) + 1; counts[r.v] = (counts[r.v] || 0) + 1; return r.v; });
  const spotOf = (n: any, i: number) => { const e = R.ev.find((x) => x.kind === 'knock' && Math.abs(x.t - n.t) < 0.35); return e ? String(e.raw.spot || '') : ''; };
  const mk = (n: any, i: number, t: number, dur: number): Ev => ({ t, midi: n.midi, vel: n.vel, dur, v: vo[i], art: n.mode && n.mode !== 'arco' ? n.mode : n.art, vib: SUSTAINED.has(vo[i]) ? n.vib : 0, cont: false, xf: 0, k: i, str: n.str, spot: vo[i] === 'knock' ? spotOf(n, i) : '', gap: 2, ni: i });
  // the notes as written ('midi')
  const midi: Ev[] = raw.map((n: any, i: number) => mk(n, i, n.t, n.dur > 0 ? n.dur : Math.min(2, i + 1 < raw.length ? Math.max(0.12, raw[i + 1].t - n.t - 0.02) : 0.6)));
  // the notes as the motion made them ('hits'): one event per note that has its stroke / pluck / knock / stop, at that event's time
  const used = new Set<any>(), near = (kinds: string[], t: number, win: number, pred: (e: any) => boolean = () => true) => { let b: any = null; for (const e of R.ev) { if (!kinds.includes(e.kind) || used.has(e) || Math.abs(e.t - t) > win || !pred(e)) continue; if (!b || Math.abs(e.t - t) < Math.abs(b.t - t)) b = e; } if (b) used.add(b); return b; };
  const ends = R.ev.filter((e) => e.kind === 'stroke_end');
  const hits: Ev[] = []; let silent = 0;
  raw.forEach((n: any, i: number) => {
    const v = vo[i], mt = midi[i]; let tp: number | null = null, e: any = null;
    if (fromStops) { tp = n.t; }
    else if (v === 'pizz' || v === 'thumb') e = near(['pluck'], n.t, 0.4);
    else if (v === 'bartok') e = near(['snap'], n.t, 0.4);
    else if (v === 'knock') e = near(['knock'], n.t, 0.4);
    else if (v === 'lhpizz') e = near(['release'], n.t + 0.55, 0.6, (x) => String(x.raw.artic) === 'lhpizz' && (x.raw.note === n.midi || typeof x.raw.note !== 'number'));      // the finger leaves sideways: that is the pluck
    else if (BOUNCE.has(v)) { tp = landing(n.t); if (tp == null) { const m = (rollNotes[i] && rollNotes[i].matched || []).find((x: any) => x.kind === 'stroke_start'); if (m) tp = m.t; } }
    else { const m = rollNotes[i] && rollNotes[i].matched ? (rollNotes[i].matched.find((x: any) => x.kind === 'stroke_start') || rollNotes[i].matched.find((x: any) => x.kind === 'stop')) : null; if (m) tp = m.t; }
    if (e) tp = e.t;
    if (tp == null) { silent++; return; }      // nobody played it: silent in the Performance mode
    let dur = mt.dur; if (HELD.has(v)) { const en = ends.find((x) => x.t > tp! + 0.02); if (en && en.t - tp! < dur * 1.6 + 0.5) dur = Math.max(0.1, en.t - tp!); }
    const ev = mk(n, i, Math.max(0, tp), dur); hits.push(ev);
  });
  hits.sort((a, b) => a.t - b.t);
  for (const list of [midi, hits]) {
    for (let i = 0; i < list.length; i++) { const a = list[i], b = list[i + 1]; a.gap = b ? Math.max(0.04, Math.min(2, b.t - a.t)) : 2;
      // a slur: a note that follows a note of the same slur group joins it (no new bow attack); the one before it crossfades into it
      const p = list[i - 1]; if (p && SUSTAINED.has(a.v) && SUSTAINED.has(p.v) && raw[a.ni].slur > 0 && raw[a.ni].slur === raw[p.ni].slur && a.t - p.t < 3 && a.t - p.t > 0.15) { a.cont = true; p.xf = XF; p.dur = a.t - p.t; } }
  }
  return { midi, hits, unmapped, counts, silent };
}

// ───────── 3. the bank ─────────
type Part = { lib: 'b' | 'v'; file: string; rate: number; off: number; t: number; len: number; rel: number; fin: number; lvl: ['rms' | 'peak', number]; env?: [number, number][]; lp?: number; hp?: number; pk?: [number, number, number]; ls?: [number, number]; vib?: number; noise?: boolean };
const LIBDIR = { b: 'bigcat_cello/', v: 'vsco2ce_cello/' };
export const CREDIT = 'Cello sounds: Karoryfer x bigcat (CC0), VSCO 2 Community Edition by Versilian Studios (CC0)';
const susDb = (v: number) => -15 - 18 * (1 - v / 127);          // the played level: a static target per note (RMS of a sustained sample)
const shortDb = (v: number) => -8 - 18 * (1 - v / 127);         // ... or its PEAK for a short one (staccato, pizzicato, spiccato, knocks)
const KNOCKS: Record<string, number[]> = { 'tip:top': [3, 4, 8, 12], 'tip:rib': [9, 10, 11], 'knuckle:top': [1, 2, 5, 6, 7], 'knuckle:rib': [10, 11, 9] };      // stuk numbers by the spectrum (centroid): the high ones for the rim, the low ones for the knuckle on the plate

export class Bank {
  [k: string]: any;
  constructor() { this.base = ''; this.maps = {}; this.state = 'idle'; this.bufs = new Map(); this.meas = new WeakMap(); this.want = new Set(); this.done = 0; this.failed = 0; this.queue = []; this.active = 0; this.subs = new Set(); this.cuts = new Map(); this.dec = null; this.pend = new Map(); }
  onChange(f: () => void) { this.subs.add(f); return () => this.subs.delete(f); }
  emit() { for (const f of this.subs) f(); }
  get total() { return this.want.size; }
  get loaded() { return this.done + this.failed; }
  async init(base: string) {
    this.base = base.replace(/\/?$/, '/'); this.state = 'loading'; this.emit();
    try {
      const [b, v] = await Promise.all([fetch(this.base + LIBDIR.b + 'map.json').then((r) => { if (!r.ok) throw new Error('bigcat map ' + r.status); return r.json(); }), fetch(this.base + LIBDIR.v + 'map.json').then((r) => { if (!r.ok) throw new Error('vsco map ' + r.status); return r.json(); })]);
      this.maps = { b: b.articulations, v: v.articulations }; this.state = 'ready';
    } catch (e: any) { this.state = 'error'; this.err = e.message; }
    this.emit(); return this.state === 'ready';
  }
  // ---- choosing a sample: the zone by pitch, the layer by velocity, the round robin by the event's index ----
  pick(lib: 'b' | 'v', art: string, midi: number, vel: number, k: number, need = 0) {
    const A = this.maps[lib] && this.maps[lib][art]; if (!A) return null;
    const Z = A.zones as any[]; let z = Z.find((q) => midi >= q.lo_midi && midi <= q.hi_midi); if (!z) z = Z.reduce((a, q) => (Math.abs(q.root_midi - midi) < Math.abs(a.root_midi - midi) ? q : a), Z[0]);
    const L = z.layers as any[]; let l: any;
    if (L[0].vel_lo != null) { l = L.find((q) => vel >= q.vel_lo && vel <= q.vel_hi) || L[L.length - 1]; } else { const s = [...L].sort((a, b) => (a.layer < b.layer ? -1 : 1)); l = s[Math.min(s.length - 1, Math.floor((Math.max(1, vel) - 1) / 127 * s.length))]; }
    const rr = l.round_robin as string[], dd = l.durations_s as number[] | undefined; let i = k % rr.length;
    if (need > 0 && dd) { const ok = rr.map((_, j) => j).filter((j) => dd[j] >= need); if (ok.length) i = ok[k % ok.length]; else i = dd.indexOf(Math.max(...dd)); }       // a long note takes a take that is long enough
    return { lib, file: rr[i] as string, rate: Math.pow(2, (midi - z.root_midi) / 12), layer: l.layer as string };
  }
  knock(k: number, pool: number[]) { const n = pool[k % pool.length]; return { lib: 'b' as const, file: `noises/stuk${String(n).padStart(2, '0')}.mp3` }; }
  // ---- one event -> its parts (a pure function of the event and the maps; also tells which files to fetch) ----
  parts(ev: Ev): Part[] | null {
    if (this.state !== 'ready') return null;
    const P: Part[] = [], v = ev.v, vel = Math.max(1, Math.min(127, ev.vel)), k = ev.k, d = Math.max(0.05, ev.dur);
    const S = (art: string, m: number, vl: number, need = 0) => this.pick('b', art, m, vl, k, need);
    const add = (s: any, o: Partial<Part> & { lvl: ['rms' | 'peak', number] }) => { if (s) P.push({ lib: s.lib, file: s.file, rate: s.rate ?? 1, off: 0, t: 0, len: 0.3, rel: 0.05, fin: 0.004, ...o }); };
    const sus = (o: { m?: number; vl?: number; db?: number; off?: number; t?: number; len?: number; rel?: number; fin?: number; env?: [number, number][]; lp?: number; hp?: number; pk?: [number, number, number]; ls?: [number, number]; vib?: number }) => {
      const need = (o.len ?? d) + (o.rel ?? 0.05) + (o.off ?? 0) + 0.05; const s = S('sustain', o.m ?? ev.midi, o.vl ?? vel, need);
      add(s, { ...o, lvl: ['rms', susDb(vel) + (o.db ?? 0)], len: o.len ?? d, rel: o.rel ?? 0.05 }); };
    const stacP = (m: number, vl: number, o: Partial<Part> & { db?: number }) => add(S('staccato', m, vl), { ...o, lvl: ['peak', shortDb(vel) + (o.db ?? 0)] });
    const pizzP = (o: Partial<Part> & { db?: number }) => add(S('pizzicato', ev.midi, 100), { ...o, lvl: ['peak', shortDb(vel) + (o.db ?? 0)] });
    const snap = (pool: number[], o: Partial<Part> & { db?: number }) => add(this.knock(k, pool), { ...o, lvl: ['peak', shortDb(vel) + (o.db ?? 0)] });
    const vibOf = ev.vib > 0 ? Math.max(4.5, Math.min(7.5, ev.vib)) : 0;
    switch (v) {
      case 'sus': {
        const xfIn = ev.cont ? XF : 0, xfOut = ev.xf > 0 ? XF : 0, short = /^portato$/.test(artKey(ev.art));
        const total = d + xfIn + (short ? 0 : 0), rel = xfOut ? XF : 0.04, len = Math.max(0.05, (short ? total * 0.8 : total) - (xfOut ? XF : 0));
        sus({ t: -xfIn, off: ev.cont ? 0.35 : 0, fin: ev.cont ? XF : 0.006, len, rel, vib: vibOf }); break; }
      case 'stac': { const short = /staccatissimo/.test(artKey(ev.art)); const len = Math.min(0.62, Math.max(0.12, (short ? 0.5 : 1) * (d + 0.08))); stacP(ev.midi, vel, { len, rel: 0.12 }); break; }
      case 'spic': case 'saut': case 'ric': { const f = v === 'spic' ? 1.25 : 1.1; add(this.pick('v', 'spiccato', ev.midi, vel * (v === 'spic' ? 1 : 0.8), k), { len: Math.min(0.32, Math.max(0.09, ev.gap * f)) - 0.05, rel: 0.05, lvl: ['peak', shortDb(vel) + (v === 'spic' ? 0 : -3)] }); break; }
      case 'marc': {      // staccato attack on the sustain; the body eases down after 0.12 s (the library's own marcato recipe)
        const a = Math.max(vel, 100); stacP(ev.midi, a, { len: 0.28, rel: 0.1, db: -1 }); sus({ vl: Math.max(vel, 97), db: -2, fin: 0.01, len: Math.max(0.2, d), rel: 0.08, env: [[0, 1], [0.12, 1], [0.52, 0.55]] }); break; }
      case 'sfz': {       // the same attack, then the sound drops fast (the bow stops on the string)
        stacP(ev.midi, 127, { len: 0.3, rel: 0.1, db: 0 }); sus({ vl: 127, db: -1, fin: 0.01, len: Math.max(0.3, d), rel: 0.1, env: [[0, 1], [0.05, 0.95], [0.2, 0.22], [0.6, 0.07]] }); break; }
      case 'fp': {        // loud attack, a fast drop, then the piano layer carries the note
        stacP(ev.midi, 127, { len: 0.2, rel: 0.08, db: -2 }); sus({ vl: 127, db: -1, fin: 0.01, len: 0.2, rel: 0.1, env: [[0, 1], [0.08, 0.85], [0.2, 0.1]] });
        sus({ vl: 30, db: -8, t: 0.1, off: 0.4, fin: 0.12, len: Math.max(0.2, d - 0.1), rel: 0.1, vib: vibOf }); break; }
      case 'trem': add(this.pick('v', 'tremolo', ev.midi, vel, k), { off: 0.1, fin: 0.03, len: Math.max(0.2, d), rel: 0.08, lvl: ['rms', susDb(vel) - 3] }); break;
      case 'tremm': stacP(ev.midi, Math.min(vel, 85), { len: Math.min(0.2, ev.gap * 1.1) - 0.04, rel: 0.04, db: -5 }); break;      // each stroke a short re-attack at the file's stroke time
      case 'pizz': { const choke = Math.min(2.4, ev.gap + 0.03); pizzP({ len: Math.max(0.2, choke - 0.1), rel: ev.gap < 2 ? 0.08 : 0.3, lp: 1800 + 7200 * Math.pow(vel / 127, 1.5) }); break; }
      case 'thumb': { const choke = Math.min(2.4, ev.gap + 0.03); pizzP({ len: Math.max(0.2, choke - 0.1), rel: ev.gap < 2 ? 0.08 : 0.3, lp: 2300, ls: [250, 4], db: 3 }); break; }
      case 'lhpizz': { pizzP({ len: Math.min(0.7, ev.gap), rel: 0.15, lp: 2800, db: -4 }); break; }
      case 'bartok': { pizzP({ len: 0.5, rel: 0.15, db: 1 }); snap([11, 10], { len: 0.06, rel: 0.05, hp: 1200, db: -6 }); break; }
      case 'knock': { const sp = ev.art === 'knock_knuckle' ? 'knuckle' : 'tip', loc = /rib|rim/.test(ev.spot) ? 'rib' : 'top'; snap(KNOCKS[`${sp}:${loc}`], { len: Math.min(0.5, Math.max(0.15, ev.dur)), rel: 0.08, db: sp === 'knuckle' ? 0 : -2 }); break; }
      case 'clb': { pizzP({ len: 0.05, rel: 0.09, db: -4 }); snap([11, 10, 9], { len: 0.04, rel: 0.04, hp: 800, db: -5 }); break; }
      case 'clt': { sus({ vl: Math.min(vel, 60), db: -4, fin: 0.04, len: Math.max(0.2, d), rel: 0.08, hp: 1100, lp: 6500 }); P.push({ lib: 'b', file: '', rate: 1, off: 0, t: 0, len: Math.max(0.2, d), rel: 0.08, fin: 0.04, lvl: ['rms', susDb(vel) - 12], noise: true }); break; }
      case 'tasto': sus({ vl: vel, db: -2, fin: 0.03, len: d, rel: 0.05, lp: Math.max(500, Math.min(1500, 440 * Math.pow(2, (ev.midi - 69) / 12) * 2.5 + 150)), vib: vibOf }); break;
      case 'pont': sus({ vl: Math.min(127, vel + 25), db: -4, fin: 0.01, len: d, rel: 0.05, hp: 600, pk: [3400, 8, 1.4], ls: [300, -8], vib: vibOf }); break;
      case 'flaut': sus({ vl: vel, db: -4, fin: 0.05, len: d, rel: 0.06, hp: 300, lp: 2600, vib: vibOf }); break;
      default: sus({ len: d });
    }
    return P;
  }
  files(ev: Ev) { return (this.parts(ev) || []).filter((p) => p.file).map((p) => `${p.lib}:${p.file}`); }
  // 1 = every sample of the event is decoded, 0 = still on its way (it is requested now), -1 = one failed to load
  ready(ev: Ev) {
    const fs = this.files(ev); let st = 1;
    for (const f of fs) { const b = this.bufs.get(f); if (b === undefined) { this.load([f]); st = 0; } else if (b === 'bad') return -1; else if (b === 'loading') st = 0; }
    return st;
  }
  // fetch + decode the files (4 at a time); every buffer is kept, so a clip change only fetches what is new
  load(files: Iterable<string>): Promise<void> {
    const ps: Promise<void>[] = [];
    for (const f of files) {
      const old = this.pend.get(f); if (old) { ps.push(old); continue; }
      this.bufs.set(f, 'loading'); this.want.add(f);
      const p = new Promise<void>((res) => this.queue.push({ f, res })); this.pend.set(f, p); ps.push(p);
    }
    this.emit(); this.pump(); return Promise.all(ps).then(() => {});
  }
  pump() {
    while (this.active < 4 && this.queue.length) {
      const { f, res } = this.queue.shift(); this.active++;
      const i = f.indexOf(':'), lib = f.slice(0, i) as 'b' | 'v', rel = f.slice(i + 1);
      fetch(this.base + LIBDIR[lib] + rel).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(String(r.status))))).then((a: ArrayBuffer) => this.decode(a))
        .then((buf: AudioBuffer) => { this.bufs.set(f, buf); this.done++; }).catch(() => { this.bufs.set(f, 'bad'); this.failed++; })
        .finally(() => { this.active--; this.emit(); res(); this.pump(); });
    }
  }
  decode(a: ArrayBuffer): Promise<AudioBuffer> {      // a context of its own for decoding: samples load before the first play (no gesture, no live AudioContext needed)
    if (!this.dec) this.dec = new OfflineAudioContext(2, 1, 44100);
    return new Promise((res, rej) => this.dec.decodeAudioData(a, res, rej)).then((b: any) => { this.measure(b); return b; });
  }
  measure(b: AudioBuffer) {      // the two numbers that make the static gain: RMS of 0.15-1.15 s (a long sample) and the peak
    const n = b.length, sr = b.sampleRate, i0 = Math.min(n - 1, Math.floor(0.15 * sr)), i1 = Math.min(n, Math.floor(1.15 * sr)), ch = [...Array(b.numberOfChannels).keys()].map((c) => b.getChannelData(c));
    let s = 0, pk = 0, cnt = 0; for (let i = 0; i < n; i++) { let m = 0; for (const c of ch) m += c[i]; m /= ch.length; const a = Math.abs(m); if (a > pk) pk = a; if (i >= i0 && i < i1) { s += m * m; cnt++; } }
    if (n < 0.4 * sr) { s = 0; cnt = 0; for (let i = 0; i < n; i++) { let m = 0; for (const c of ch) m += c[i]; m /= ch.length; s += m * m; cnt++; } }
    this.meas.set(b, { rms: Math.sqrt(s / Math.max(1, cnt)) || 1e-4, peak: pk || 1e-4 });
  }
  noiseBuf(ac: BaseAudioContext) { const n = Math.floor(ac.sampleRate); const b = ac.createBuffer(1, n, ac.sampleRate), d = b.getChannelData(0); let s = 7; for (let i = 0; i < n; i++) { s = (s * 16807) % 2147483647; d[i] = (s / 2147483647) * 2 - 1; } return b; }
}

// ───────── the voice: one event -> sources through filters and an envelope, into `dest` ─────────
const curve = (n: number, up: boolean, lvl: number) => { const c = new Float32Array(n); for (let i = 0; i < n; i++) { const x = i / (n - 1); c[i] = lvl * (up ? Math.sin(x * Math.PI / 2) : Math.cos(x * Math.PI / 2)); } return c; };      // equal-power fades
export function voice(ac: BaseAudioContext, dest: AudioNode, bank: Bank, ev: Ev, at: number): AudioScheduledSourceNode[] | null {
  const P = bank.parts(ev); if (!P) return null; const nodes: AudioScheduledSourceNode[] = [], now = ac.currentTime;
  for (const p of P) {
    let buf: AudioBuffer | null = null, mult = 1, noise = false;
    if (p.noise) { if (!(bank as any)._noise || (bank as any)._noiseSr !== ac.sampleRate) { (bank as any)._noise = bank.noiseBuf(ac); (bank as any)._noiseSr = ac.sampleRate; } buf = (bank as any)._noise; noise = true; }
    else { const b = bank.bufs.get(`${p.lib}:${p.file}`); if (!b || typeof b === 'string') continue; buf = b; }
    if (!buf) continue;
    const m = bank.meas.get(buf), lvDb = p.lvl[1], level = noise ? Math.pow(10, lvDb / 20) * 0.1 : Math.min(25, Math.pow(10, lvDb / 20) / (m ? (p.lvl[0] === 'rms' ? m.rms : m.peak) : 1)); mult = level;
    let t0 = at + p.t; if (t0 < now + 0.003) t0 = now + 0.003;
    let len = p.len, rel = p.rel; const avail = noise ? 1e9 : (buf.duration - p.off) / p.rate - 0.01;
    if (len + rel > avail) { const cut = len + rel - avail; len = Math.max(0.04, avail - rel); if (cut > 0.05) bank.cuts.set(p.file, (bank.cuts.get(p.file) || 0) + 1); }
    const fin = Math.max(0.003, Math.min(p.fin, len)), tR = t0 + len, tEnd = tR + rel;
    const src = ac.createBufferSource(); src.buffer = buf; src.playbackRate.value = noise ? 1 : p.rate; if (noise) src.loop = true;
    let last: AudioNode = src;
    const bq = (type: BiquadFilterType, f: number, q: number, g = 0) => { const b = ac.createBiquadFilter(); b.type = type; b.frequency.value = f; b.Q.value = q; b.gain.value = g; last.connect(b); last = b; };
    if (noise) bq('bandpass', 3200, 0.7);
    if (p.hp) bq('highpass', p.hp, 0.7);
    if (p.lp) bq('lowpass', p.lp, 0.7);
    if (p.ls) bq('lowshelf', p.ls[0], 0.7, p.ls[1]);
    if (p.pk) bq('peaking', p.pk[0], p.pk[2], p.pk[1]);
    const g = ac.createGain(); g.gain.value = 0; last.connect(g); last = g;
    if (fin >= 0.02) g.gain.setValueCurveAtTime(curve(16, true, mult), t0, fin); else { g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(mult, t0 + fin); }
    if (rel >= 0.02) g.gain.setValueCurveAtTime(curve(16, false, mult), Math.max(tR, t0 + fin + 1e-4), rel); else { g.gain.setValueAtTime(mult, Math.max(tR, t0 + fin)); g.gain.linearRampToValueAtTime(0, tEnd); }
    if (p.env) { const e = ac.createGain(); e.gain.setValueAtTime(p.env[0][1], t0 + p.env[0][0]); for (let i = 1; i < p.env.length; i++) e.gain.linearRampToValueAtTime(p.env[i][1], t0 + p.env[i][0]); last.connect(e); last = e; }
    last.connect(dest);
    if (p.vib && !noise) { const lfo = ac.createOscillator(), lg = ac.createGain(), dl = ev.cont ? 0 : 0.12, rp = ev.cont ? 0.1 : 0.2; lfo.frequency.value = p.vib; lg.gain.setValueAtTime(0, t0); lg.gain.setValueAtTime(0, t0 + dl); lg.gain.linearRampToValueAtTime(24, t0 + dl + rp); lfo.connect(lg); lg.connect(src.detune); lfo.start(t0); lfo.stop(tEnd + 0.03); nodes.push(lfo); }
    src.start(t0, noise ? 0 : p.off); src.stop(tEnd + 0.02); nodes.push(src);
    src.onended = () => { try { last.disconnect(); } catch { /* gone */ } };
  }
  return nodes;
}
