// player.ts: the page's engine, driven by React but never re-rendering it per frame. One UI state object (state.ts: S) that clip
// changes never reset; a clip is {motion (cello.motion/1), meta} and loading one swaps only that.
// Query (not state): ?manifest=<url> · ?glb=<url> · ?perf (the perf HUD) · ?capture=1 (headless stills).
// Time: while sound plays, the AudioContext clock is the master (picture = the time being heard); notes are queued ahead by a
// look-ahead scheduler at exact context times. Muted or silent: performance.now() is the clock. Nothing accumulates frame deltas.
// Compute: nothing plays on load or on a selection. A change draws ONE frame; the rAF loop runs only while playing (or an orbit the
// user started), never in a hidden tab. The AudioContext is created on the first play. Readouts are written through element
// refs at <= 15 Hz; React only hears about coarse changes (a clip, play/pause, a selected mistake, the tally when its counts change).
import { toast } from 'sonner';
import { S, loadState, save, notify, onHashChange } from './state';
import { createStage, CAMS, CU, type Stage } from './stage';
import { Synth } from './audio';
import { Bank, buildPlan, CREDIT, type Plan } from './sounds';
import { Timeline, measure, barBeat, type Grid } from './lanes';
import { sourceNotes } from './smf';
import { Roll, buildRoll, alignSource } from './roll';
import { buildReview, judge, listFor, count, CumChart, Lane, cumAt, noteName, isMirrored, sideOf, ROLE_NAME, type Review } from './review';

const Q = new URLSearchParams(location.search);
const here = document.baseURI;
const url = (p: string, base = here) => new URL(p, base).href;
// the data folders sit next to the page (strings-midi2motion serve mounts web/public beside web/dist); ?manifest= ?glb= ?sounds= point the page elsewhere
const MANIFESTS = Q.get('manifest') ? [Q.get('manifest')!] : ['presets/manifest.json'];
const GLBS = Q.get('glb') ? [Q.get('glb')!] : ['assets/android_base.glb'];
async function getJSON(u: string) { const r = await fetch(u); if (!r.ok) throw new Error(`${r.status} ${u}`); return r.json(); }
const setText = (el: HTMLElement | null | undefined, s: string) => { if (el && el.textContent !== s) el.textContent = s; };
async function firstOk<T>(cands: string[], get: (u: string) => Promise<T>): Promise<{ u: string; v: T }> { let err: any; for (const c of cands) { try { return { u: c, v: await get(c) }; } catch (e) { err = e; } } throw err || new Error('nothing to try'); }

export type Preset = { id: string; title?: string; kind?: string; motion: string; notes?: string; credit?: string; synthetic?: boolean; artic?: Record<string, number>; vibrato?: number };
export function matches(p: Preset) {
  const f = S.f; if (f.kind && p.kind !== f.kind) return false;
  if (f.q) { const hay = [p.title, p.kind, p.id, p.notes].join(' ').toLowerCase(); for (const w of f.q.toLowerCase().split(/\s+/).filter(Boolean)) if (!hay.includes(w)) return false; }
  return true;
}
export const visiblePresets = (list: Preset[]) => list.filter(matches);

// ───────── the coarse view React renders (immutable, replaced on change) ─────────
export type Clip = any;
export type View = {
  presets: Preset[]; man: any; manSrc: string; clip: Clip | null; clipSeq: number; playing: boolean; hl: number | null; sel: any; loadingTitle: string;
  stage: { status: 'loading' | 'ready' | 'error'; progress: number }; audio: boolean; snd: { state: string; loaded: number; total: number; failed: number; unmapped: string[]; silent: number; counts: Record<string, number> }; src: null | { name: string; total: number; matched: number; offset: number; outside: number }; tally: ReturnType<typeof count> | null;
};
let view: View = { presets: [], man: null, manSrc: '', clip: null, clipSeq: 0, playing: false, hl: null, sel: null, loadingTitle: '', stage: { status: 'loading', progress: 0 }, audio: false, snd: { state: 'idle', loaded: 0, total: 0, failed: 0, unmapped: [], silent: 0, counts: {} }, src: null, tally: null };
const vsubs = new Set<() => void>();
function setView(p: Partial<View>) { view = { ...view, ...p }; for (const f of vsubs) f(); }
export const viewStore = { get: () => view, subscribe: (f: () => void) => { vsubs.add(f); return () => { vsubs.delete(f); }; } };

// ───────── state ─────────
loadState();
if (Q.has('perf')) S.ov.perf = true;
let PRESETS: Preset[] = [], MAN: any = null, MBASE = here, stage: Stage | null = null, CL: Clip | null = null, Tn = 0, playing = false, HL: any = null, orbitLive = false, ovKey = '', mirKey = false;
export const synth = new Synth(); synth.vsrc = { midi: S.sound.vm, hits: S.sound.vp }; synth.setMuted(S.sound.muted); synth.engine = S.sound.engine;
// the sample bank (sounds.ts): the maps load at boot, the samples a clip's plan names load when the clip is shown (no gesture needed), the 3D view never waits for them
export const bank = new Bank(); synth.bank = bank; export { CREDIT };
const SOUNDS = Q.get('sounds') || 'sounds/';
function sndView(extra: Partial<View['snd']> = {}) { setView({ snd: { ...view.snd, state: bank.state, loaded: bank.loaded, total: bank.total, failed: bank.failed, ...extra } }); }
bank.onChange(() => sndView());
function wantSamples() { if (!CL || S.sound.engine !== 'samples' || bank.state !== 'ready') return; const fs = new Set<string>(); for (const l of [CL.snd.midi, CL.snd.hits]) for (const e of l) for (const f of bank.files(e)) fs.add(f); bank.load(fs); }
bank.init(url(SOUNDS)).then((ok) => { if (!ok) toast.error('The cello samples did not load (' + bank.err + '): the plain synth plays.'); wantSamples(); sndView(); });

// one change to S: React hears it (notify), the engine applies it, the URL + storage follow (debounced)
export function setS(fn: () => void, { now = false, anchor = false } = {}) {
  fn(); notify(); applyEngine(); if (anchor) reanchor(); save(now); markDirty();
}
export const mirroredNow = () => (CL ? isMirrored(CL.M, S.handed) : false);
function applyEngine() {
  synth.vsrc.midi = S.sound.vm; synth.vsrc.hits = S.sound.vp; synth.setMuted(S.sound.muted); synth.engine = S.sound.engine; wantSamples();
  const ok = `${S.ov.xray}|${S.ov.body}|${S.ov.marks}`;
  if (stage && ok !== ovKey) { ovKey = ok; stage.setXray(S.ov.xray); stage.setView({ body: S.ov.body, marks: S.ov.marks }); }
  if (stage) stage.setThree(S.view !== 'single');
  applyMirror();
  if (!S.ov.hud) setText(R.hud, ''), (hudKey = '');
  if (R.perf) R.perf.hidden = !S.ov.perf;
  tallyKey = '';
}
// the handedness switch against the file's own handedness: a difference mirrors the whole scene (android, cello, bow, markers) and the named cameras
function applyMirror() {
  const m = mirroredNow(); if (!stage || m === mirKey) return; mirKey = m; stage.setMirror(m); labelsNow();
  if (S.cam === 'custom' && S.camPos && S.camTgt) { S.camPos = [-S.camPos[0], S.camPos[1], S.camPos[2]]; S.camTgt = [-S.camTgt[0], S.camTgt[1], S.camTgt[2]]; stage.setCamRaw(S.camPos, S.camTgt); } else stage.setCam(S.cam);
}
// the close-up labels name the hand each one follows, on the side it is shown (a mirrored preview swaps them)
function labelsNow() { if (!stage || !CL) return; const mir = mirroredNow(); stage.setLabels({ finger: `Finger · ${sideOf(CL.M, 'F', mir)} hand`, bow: `Bow · ${sideOf(CL.M, 'B', mir)} hand` }); }
// the rows of a clip (a bow lane over a finger lane per string); built once per clip
function rebuildRows() {
  if (!CL) return; const rows = CL.R.rows, marks = CL.R.ev.map((e: any) => ({ t: e.t, t1: e.t1, row: e.row, role: e.role, kind: e.kind, cls: e.ok ? 'ok' : 'bad' }));
  CL.grid = gridOf(CL.M, CL.roll.notes); CL.tl = { dur: CL.dur, rows, marks, grid: CL.grid }; timeline?.set(CL.tl); if (timeline) { measure(timeline.cv); measure(timeline.top); } lane?.setRows(rows); cum?.set(CL.R, CL.dur);
  mistPastKey = -1; tallyKey = '';
}

// ───────── element refs (React mounts them; the engine writes into them) ─────────
const R: { bb?: HTMLElement | null; tt?: HTMLElement | null; hud?: HTMLElement | null; perf?: HTMLElement | null; mlist?: HTMLElement | null } = {};
export function bindReadout(k: keyof typeof R, el: HTMLElement | null) { R[k] = el; if (el) { if (k === 'perf') el.hidden = !S.ov.perf; markDirty(); } if (k === 'mlist') mistPastKey = -1; }

let stageBox: HTMLElement | null = null;
// ?capture=1 (headless stills and the preview video only): the canvas fills the window and window.__capture.at(t) seeks and draws that frame at once, so frames can be grabbed off-line
const capBox: HTMLElement | null = Q.has('capture') ? Object.assign(document.body.appendChild(document.createElement('div')), { style: 'position:fixed;inset:0;z-index:9999;background:#101118' }) : null;
export function attachStage(el: HTMLElement | null) { if (capBox) el = capBox; stageBox = el; if (el && stage) { stage.attach(el); markDirty(); } }

// the canvases: their boxes are measured on a debounced resize (never per frame), then redrawn once
let roll: Roll | null = null, timeline: Timeline | null = null, lane: Lane | null = null, cum: CumChart | null = null, scrubWasPlaying = false;
const canvases = new Set<HTMLCanvasElement>(); let roT: any = 0;
const ro = new ResizeObserver(() => { clearTimeout(roT); roT = setTimeout(resized, 100); });
function watch(...cv: HTMLCanvasElement[]) { for (const c of cv) { canvases.add(c); measure(c); ro.observe(c); } }
function unwatch(...cv: (HTMLCanvasElement | undefined)[]) { for (const c of cv) if (c) { canvases.delete(c); ro.unobserve(c); } }
function resized() { for (const c of canvases) measure(c); timeline?.resized(); cum?.resized(); lane?.resized(); roll?.resized(); markDirty(); }
export function attachTimeline(base: HTMLCanvasElement | null, top: HTMLCanvasElement | null) {
  unwatch(timeline?.cv, timeline?.top); timeline = null; if (!base || !top) return;
  timeline = new Timeline(base, top, (t, phase) => { if (phase === 'start') { scrubWasPlaying = playing; if (playing) setPlay(false); } seek(t); if (phase === 'end' && scrubWasPlaying) setPlay(true); });
  watch(base, top); if (CL) { timeline.set(CL.tl); measure(base); measure(top); } markDirty();
}
export function attachLane(cv: HTMLCanvasElement | null) { unwatch(lane?.cv); lane = null; if (!cv) return; lane = new Lane(cv, (t) => seek(t)); watch(cv); if (CL) { lane.set(CL.R, CL.M); lane.setRows(CL.tl.rows); } markDirty(); }
export function attachRoll(cv: HTMLCanvasElement | null) {
  unwatch(roll?.cv); roll = null; if (!cv) return;
  roll = new Roll(cv, (t, phase) => { if (phase === 'start') { scrubWasPlaying = playing; if (playing) setPlay(false); } seek(t); if (phase === 'end' && scrubWasPlaying) setPlay(true); },
    (n) => { if (n.mist) jumpTo(n.mist); else seek(n.t - 0.3); });
  watch(cv); if (CL) { roll.set(CL.roll); roll.setSource(SRC, SRC_AL); } markDirty();
}
export function attachCum(base: HTMLCanvasElement | null, top: HTMLCanvasElement | null) { unwatch(cum?.cv, cum?.top); cum = null; if (!base || !top) return; cum = new CumChart(base, top); watch(base, top); if (CL) cum.set(CL.R, CL.dur); markDirty(); }

// ───────── clips (motion fetched only when selected; decoded once per clip) ─────────
const cache = new Map<string, any>(); let loadSeq = 0;
// a manifest's motion path is read relative to the manifest, then to the page
const motionCands = (p: string) => [...new Set([url(p, MBASE), url(p)])];
export async function loadPreset(p: Preset) {
  const seq = ++loadSeq; setS(() => { S.clip = p.id; }, { now: true });      // the hash names the clip at once (a quick reload keeps it)
  try {
    let M = cache.get(p.id);
    if (!M) { setView({ loadingTitle: `Loading ${p.title || p.id}…` }); M = (await firstOk(motionCands(p.motion), getJSON)).v; cache.set(p.id, M); if (cache.size > 6) cache.delete(cache.keys().next().value!); }
    if (seq !== loadSeq) return;
    showClip({ M, meta: p, kind: 'preset' });
  } catch (e: any) { if (seq === loadSeq) { setView({ loadingTitle: '' }); toast.error(`Could not load “${p.title || p.id}”: ${e.message}`); } }
}
let pendingClip: any = null;
// the sound sources (sounds.ts buildPlan): MIDI = the file's notes as written; hits = what the solved motion sounded, at the time of the bow's landing / the pluck, snap or knock event / the finger's stop (a note nobody played is silent)
const warned = new Set<string>();
// the bar grid: the file's `chart` ({lead, bar_s, bars}), else meta.bpm / bpm, else "at N bpm" in meta.piece; a loaded source .mid overrides it (its tempo, lined up by the alignment offset)
function gridOf(M: any, notes: any[]): Grid {
  if (SRC && SRC_AL) return { lead: SRC_AL.offset, beat: 60 / SRC.bpm, bpb: SRC.bpb, bar0: 1 };
  const c = M.chart, m = M.meta || {}, bpb = +(m.beats_per_bar || M.bpb || 4);
  if (c && c.bar_s) return { lead: c.lead || 0, beat: c.bar_s / bpb, bpb, bar0: (c.bars || [1])[0] };
  let bpm = +(m.bpm || M.bpm || 0); if (!bpm) { const x = /(\d+(?:\.\d+)?)\s*bpm/i.exec(String(m.piece || '')); if (x) bpm = +x[1]; }
  return bpm ? { lead: m.lead != null ? +m.lead : notes.length ? notes[0].t : 0, beat: 60 / bpm, bpb, bar0: 1 } : null;
}
// a clip on stage: the first frame drawn once, paused at 0 (nothing autoplays)
function showClip(c: any) {
  if (!stage) { pendingClip = c; return; }
  try { stage.setClip(c.M); } catch (e: any) { toast.error('This motion file does not fit the cellist: ' + e.message); return; }
  stopSound(); if (playing) setPlay(false); HL = null;
  const M = c.M, dur = Math.max(0.001, (M.frames - 1) / M.fps), RV = buildReview(M), roll0 = buildRoll(M, RV);
  judge(M, RV, roll0.notes);
  const snd: Plan = buildPlan(M, RV, roll0.notes), evT = [...RV.judged.map((j: any) => j.t), ...RV.ext.map((x: any) => x.t)].sort((a, b) => a - b);
  CL = { ...c, dur, R: RV, snd, evT, roll: roll0, tl: { dur, rows: [], marks: [] } };
  stage.setView({ body: S.ov.body, marks: S.ov.marks }); ovKey = `${S.ov.xray}|${S.ov.body}|${S.ov.marks}`; mirKey = mirroredNow(); stage.setMirror(mirKey); labelsNow(); if (!(S.cam === 'custom' && S.camPos)) stage.setCam(CAMS[S.cam] ? S.cam : 'perf');
  roll?.set(CL.roll); realign(); lane?.set(RV, M);
  tallyKey = ''; mistPastKey = -1; Tn = 0; reanchor();
  const un = Object.keys(snd.unmapped); if (un.length) { const k = un.sort().join(','); if (!warned.has(k)) { warned.add(k); console.info(`[cello sound] no sample voice for: ${un.map((x) => `${x} x${snd.unmapped[x]}`).join(', ')} (played as a plain sustain)`); } }
  wantSamples(); sndView({ unmapped: un, silent: snd.silent, counts: snd.counts });
  setView({ clip: CL, clipSeq: view.clipSeq + 1, hl: null, sel: null, loadingTitle: '', playing: false });
  markDirty();
}

// ───────── the source .mid (local only: parsed in this tab, held in memory, never uploaded or saved) ─────────
let SRC: any = null, SRC_AL: any = null;
function realign() {
  SRC_AL = SRC && CL && CL.roll.notes.length ? alignSource(CL.roll.notes, SRC) : null;
  if (SRC_AL && CL) { const lo = CL.roll.lo, hi = CL.roll.hi; SRC_AL.outside = SRC.notes.filter((s: any) => s.midi < lo - 14 || s.midi > hi + 14).length; }
  roll?.setSource(SRC, SRC_AL); if (CL) rebuildRows();
  setView({ src: SRC ? { name: SRC.name, total: SRC.notes.length, matched: SRC_AL ? SRC_AL.n : 0, offset: SRC_AL ? SRC_AL.offset : 0, outside: SRC_AL ? SRC_AL.outside : 0 } : null }); markDirty();
}
export async function loadMidi(f: File) {
  try { SRC = sourceNotes(await f.arrayBuffer(), f.name); } catch (e: any) { toast.error(`Could not read ${f.name}: ${e.message}`); return; }
  if (!SRC.notes.length) { toast.error(`${f.name} has no notes.`); SRC = null; return; }
  realign(); toast.success(`${f.name}: ${SRC.notes.length} source notes drawn behind the played ones (this tab only, nothing is uploaded or saved).`);
}
export function clearMidi() { SRC = null; realign(); }

// ───────── the tally to the playhead (React renders it; recomputed only when its counts change, <= 15 Hz) ─────────
let tallyKey = '';
function updateTally(t: number) {
  if (!CL) return; const key = `${cumAt(CL.evT, t)}|${view.clipSeq}`; if (key === tallyKey) return; tallyKey = key;
  setView({ tally: count(CL.R, t) });
}
let mistPastKey = -1;
function markPast(t: number) {      // the list's past rows: a data attribute on the (memoised) rows, no React render
  const el = R.mlist; if (!el || !CL) return; const k = Math.floor(t * 20); if (k === mistPastKey) return; mistPastKey = k;
  for (const row of el.querySelectorAll<HTMLElement>('[data-t]')) row.toggleAttribute('data-past', +row.dataset.t! < t - 0.05);
}
export function remarkPast() { mistPastKey = -1; markPast(Tn); }
export function jumpTo(m: any) {
  if (!CL || !m) return; HL = m;
  setView({ hl: m.i, sel: m }); S.speed = 0.25; setPlay(false); seek(m.t - 0.4); setS(() => {});
}
export function jumpFrame(fr: number | null) { if (!CL || fr == null) return; setPlay(false); seek(fr / CL.M.fps); }
export const selected = () => HL;

// ───────── transport: the clock, loops, the look-ahead scheduler ─────────
const LOOKAHEAD = 0.2, TICK_MS = 25, LEAD = 0.03;      // a 25 ms timer queues the next 200 ms while playing (the frame loop tops it up too)
const clock: any = { src: 'perf', u0: 0, ac0: 0, pf0: 0, sched: 0 };       // song time u = u0 + (clock - anchor) * speed; the clip time is u wrapped into the loop
let LR: number[] | null = null, LRkey = '';
export function loopRange() { const k = CL ? `${S.loop}|${S.ab}|${CL.dur}` : ''; if (k !== LRkey) { LRkey = k; LR = null; if (CL && S.loop) { LR = [0, CL.dur]; if (S.ab) { const a = Math.max(0, Math.min(S.ab[0], CL.dur)), b = Math.min(CL.dur, S.ab[1]); if (b - a >= 0.1) LR = [a, b]; } } } return LR; }
function wrap(u: number) { const L = loopRange(); if (!L) return Math.min(u, CL.dur); const [a, b] = L; return u < b ? u : a + ((u - a) % (b - a)); }
const audioMaster = () => !!synth.ac && synth.ac.state === 'running' && !S.sound.muted && S.sound.mode !== 'off';
function heardAc() {      // the context time being heard right now (output latency taken off)
  const a = synth.ac; if (a.getOutputTimestamp) { const ts = a.getOutputTimestamp(); if (ts && ts.contextTime > 0 && ts.performanceTime > 0) return ts.contextTime + (performance.now() - ts.performanceTime) / 1000; }
  return a.currentTime - (a.outputLatency || a.baseLatency || 0);
}
function songNow() {
  if (clock.src === 'ac') return clock.u0 + Math.max(0, heardAc() - clock.ac0) * S.speed;
  return clock.u0 + (Math.max(0, performance.now() - clock.pf0) / 1000) * S.speed;
}
// a new anchor at the current picture time: seeks, speed, loop and sound changes; queued notes are dropped and re-queued
function reanchor() {
  synth.flush(); clock.u0 = Tn; clock.pf0 = performance.now(); clock.src = playing && audioMaster() ? 'ac' : 'perf';
  if (synth.ac) clock.ac0 = synth.ac.currentTime + LEAD; clock.sched = Tn; clock.start = { u0: clock.u0, ac0: clock.ac0, speed: S.speed };
  if (playing && clock.src === 'ac') schedule();
}
const acAt = (u: number) => clock.ac0 + (u - clock.u0) / S.speed;
function lowerT(a: any[], t: number) { let lo = 0, hi = a.length; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m].t < t) lo = m + 1; else hi = m; } return lo; }
function schedule() {
  if (!playing || clock.src !== 'ac' || !CL) return;
  const uEnd = clock.u0 + Math.max(0, synth.ac.currentTime + LOOKAHEAD - clock.ac0) * S.speed; let s = clock.sched; if (uEnd <= s) return;
  const L = loopRange(), mode = S.sound.mode, stack = mode === 'stack', lists: [string, any[]][] = mode === 'midi' ? [['midi', CL.snd.midi]] : mode === 'hits' ? [['hits', CL.snd.hits]] : stack ? [['midi', CL.snd.midi], ['hits', CL.snd.hits]] : []; let guard = 0;
  while (s < uEnd && guard++ < 64) {
    const c = wrap(s); let rem = L ? L[1] - c : CL.dur - c; if (rem <= 1e-9) { if (!L) break; rem = L[1] - L[0]; }
    const seg = Math.min(uEnd - s, rem), c1 = c + seg;
    for (const [src, arr] of lists) for (let i = lowerT(arr, c); i < arr.length && arr[i].t < c1; i++) { const n = arr[i], u = s + (n.t - c); synth.play(S.speed === 1 ? n : { ...n, dur: n.dur / S.speed, gap: n.gap / S.speed }, acAt(u), { src, stack }); }
    s += seg; if (!L && c1 >= CL.dur) break;
  }
  clock.sched = uEnd;
}
let schedTimer: any = 0;      // runs only while something sounds: no idle timer wake-ups
function schedOn(on: boolean) { if (on && !schedTimer) schedTimer = setInterval(schedule, TICK_MS); else if (!on && schedTimer) { clearInterval(schedTimer); schedTimer = 0; } }
function stopSound() { synth.flush(); }
export function setPlay(p: boolean) {
  const was = playing; playing = !!p && !!CL;
  if (playing && !was) { const L = loopRange(); if (L && S.ab && (Tn < L[0] || Tn >= L[1])) Tn = L[0]; if (!S.loop && Tn >= CL.dur - 1e-3) Tn = 0; }
  reanchor(); schedOn(playing);
  if (was !== playing) setView({ playing });
  markDirty();
}
// the play button: the first play creates the AudioContext (silent while muted)
let starting = false;
function waitLoaded() { return new Promise<void>((res) => { const w = () => (bank.total <= bank.loaded ? res() : setTimeout(w, 40)); w(); }); }
export async function togglePlay() {
  if (!CL) return; if (playing) { setPlay(false); return; }
  if (!synth.ac) { if (synth.unlock()) setView({ audio: true }); } else synth.unlock();
  if (S.sound.engine === 'samples' && bank.state === 'ready' && bank.total > bank.loaded && !starting) { starting = true; try { await Promise.race([waitLoaded(), new Promise((r) => setTimeout(r, 1500))]); } finally { starting = false; } }      // the first play waits (up to 1.5 s) for the clip's samples, so its first notes are not the synth
  setPlay(true);
}
export function seek(t: number) { if (!CL) return; Tn = Math.max(0, Math.min(CL.dur, t)); reanchor(); markDirty(); }
export function step(d: number) { if (!CL) return; setPlay(false); seek(Math.round(Tn * CL.M.fps + d) / CL.M.fps); }
export const now = () => Tn;
export function setA() { if (!CL) return; setS(() => { S.abA = +Tn.toFixed(3); }); }
export function setB() { if (!CL) return; const a = S.abA ?? 0, b = +Tn.toFixed(3); setS(() => { if (Math.abs(b - a) >= 0.1) { S.ab = [Math.min(a, b), Math.max(a, b)]; S.loop = true; } S.abA = null; }, { anchor: true }); }
export function clearAB() { setS(() => { S.ab = null; S.abA = null; }, { anchor: true }); }
export function loopMistake() { if (!HL || !CL) return; setS(() => { S.ab = [Math.max(0, +(HL.t - 1).toFixed(3)), Math.min(CL.dur, +(HL.end + 1).toFixed(3))]; S.abA = null; S.loop = true; }); seek(S.ab![0]); if (!playing) togglePlay(); }
export function setCam(name: string) { setS(() => { S.cam = name; S.orbit = false; orbitLive = false; if (stage) stage.setCam(name); }); }
export function setOrbit(on: boolean) { orbitLive = on; setS(() => { S.orbit = on; if (!on && stage) { const c = stage.getCam(); S.cam = 'custom'; S.camPos = c.pos; S.camTgt = c.tgt; } }); }
export const setHanded = (h: string) => setS(() => { S.handed = h; });

// ───────── the frame loop: on demand only ─────────
let raf = 0, dirty = true, lastFrame = 0, lastText = 0, ticks = 0;
const PF: any = { iv: new Float32Array(240), work: new Float32Array(240), n: 0, dropped: 0, drift: 0, lastHud: 0 };
const animating = () => playing || (S.orbit && orbitLive);
export function markDirty() { dirty = true; if (!raf && !document.hidden) raf = requestAnimationFrame(loop); }
function loop(nowMs: number) {
  raf = 0; ticks++; const iv = lastFrame ? nowMs - lastFrame : 16.7; lastFrame = nowMs;
  const w0 = performance.now();
  if (playing && CL) {
    schedule(); const u = songNow(), L = loopRange();
    PF.lastU = u; PF.lastNow = performance.now();
    if (!L && u >= CL.dur) { Tn = CL.dur; setPlay(false); } else Tn = wrap(u);
    if (clock.src === 'ac') { const d = ((clock.u0 + Math.max(0, heardAc() - clock.ac0) * S.speed - u) * 1000) / S.speed; PF.drift = d; PF.driftMax = Math.max(PF.driftMax || 0, Math.abs(d)); }
  }
  if (stage && S.orbit && orbitLive) { stage.orbit(Math.min(0.1, iv / 1000)); dirty = true; }
  if (dirty || playing) { dirty = false; frame(nowMs); }
  const work = performance.now() - w0;
  if (playing || (S.orbit && orbitLive)) { const i = PF.n++ % 240; PF.iv[i] = iv; PF.work[i] = work; if (PF.n > 2 && iv > 1.6 * (PF.ivMed || 16.7)) PF.dropped++; }
  if (nowMs - PF.lastHud > 500) { PF.lastHud = nowMs; perfStats(); if (S.ov.perf) perfHud(); }
  if (animating() && !document.hidden) raf = requestAnimationFrame(loop);
  else lastFrame = 0;
}
const LO: any = { zoom: 5, loop: null, hl: null, grid: null, layered: false }; let hudKey = '';
// the "now" label: the stops and the bow stroke that are live at the playhead, for the chosen hand(s)
function nowText(t: number) {
  const out: string[] = [], mir = mirroredNow();
  for (const e of CL.R.ev) { if (e.t1 == null || e.t > t || t >= e.t1) continue; const who = `${ROLE_NAME[e.role]} (${sideOf(CL.M, e.role, mir)})`;
    if (e.kind === 'stop') out.push(`${who} · finger ${e.finger ?? '?'} on ${e.sname}${e.note ? ' · ' + e.note : ''}${e.ok ? '' : ' · MISS'}`);
    else if (e.kind === 'stroke_start') { const c = stage && stage.last && stage.last.contact; out.push(`${who} · ${e.raw.dir || (e.raw.pos === 'down' || e.raw.pos === 'up' ? e.raw.pos : 'stroke')} on ${e.sname}${c ? ` · ${(c.dist * 100).toFixed(0)} cm from the frog` : ''}${e.ok ? '' : ' · MISS'}`); } }
  return out.join('  ·  ');
}
function frame(nowMs: number) {
  if (!stage) return;
  const L = loopRange(), ab = L && S.ab ? L : null; LO.zoom = S.zoom; LO.loop = ab; LO.hl = HL; LO.grid = CL ? CL.grid : null; LO.layered = S.tab === 'layer';
  stage.draw(Tn); timeline?.draw(Tn, ab);
  if (S.tab === 'events') lane?.draw(Tn, LO); else if (S.tab === 'roll') roll?.draw(Tn, LO); else { roll?.draw(Tn, LO); lane?.draw(Tn, LO); }      // only the bottom views in use draw
  cum?.draw(Tn);
  if (!playing || nowMs - lastText > 66) { lastText = nowMs;      // text at <= 15 Hz while playing, and only when it changed
    if (CL) { setText(R.bb, barBeat(CL.grid, Tn)); setText(R.tt, `${Tn.toFixed(2)} / ${CL.dur.toFixed(2)} s`); updateTally(Tn); markPast(Tn);
      const hud = S.ov.hud ? nowText(Tn) : ''; if (hud !== hudKey) { hudKey = hud; setText(R.hud, hud); } } }
}
const qn = (a: number[], p: number) => a[Math.min(a.length - 1, Math.floor(p * (a.length - 1)))];
function perfStats() { const n = Math.min(PF.n, 240); if (n < 8) return; const iv = Array.from(PF.iv.subarray(0, n) as Float32Array).sort((a, b) => a - b), wk = Array.from(PF.work.subarray(0, n) as Float32Array).sort((a, b) => a - b);
  PF.ivMed = qn(iv, 0.5); PF.ivP95 = qn(iv, 0.95); PF.wkMed = qn(wk, 0.5); PF.wkP95 = qn(wk, 0.95); }
function perfHud() {
  if (!R.perf) return; if (!PF.ivMed) { setText(R.perf, 'perf: play to measure'); return; }
  const f1 = (x: number) => x.toFixed(1);
  setText(R.perf, `fps ${(1000 / PF.ivMed).toFixed(0)}  frame p50 ${f1(PF.ivMed)} p95 ${f1(PF.ivP95)} ms\nwork p50 ${f1(PF.wkMed)} p95 ${f1(PF.wkP95)} ms  render ${stage ? f1(stage.renderMs) : '-'} ms\n` +
    `dropped ${PF.dropped}  px ratio ${stage ? stage.renderer.getPixelRatio() : '-'}\nclock ${clock.src}  audio-picture drift ${clock.src === 'ac' ? f1(PF.drift) + ' ms' : 'n/a (silent clock)'}`);
}
// a hidden tab draws nothing (the sound, already queued ahead, keeps going); back in view, one frame, then the loop if playing
document.addEventListener('visibilitychange', () => { if (document.hidden) { if (raf) cancelAnimationFrame(raf); raf = 0; lastFrame = 0; } else markDirty(); });

// ───────── keys ─────────
const skipKeys = (el: any) => !!el && el.closest && !!el.closest('input, textarea, select, [contenteditable=true], [role=slider], [role=radio], [role=tab], [role=option], [role=combobox], [role=listbox], [role=dialog], [role=checkbox]');
window.addEventListener('keydown', (e) => {
  if (skipKeys(e.target) || e.ctrlKey || e.metaKey || e.altKey || document.querySelector('[role=dialog]')) return;
  if (e.code === 'Space') { e.preventDefault(); if (!e.repeat) togglePlay(); }
  else if (e.code === 'ArrowLeft') { e.preventDefault(); step(-1); }
  else if (e.code === 'ArrowRight') { e.preventDefault(); step(1); }
  else if (e.code === 'KeyL') setS(() => { S.loop = !S.loop; }, { anchor: true });
  else if (e.code === 'KeyH') setHanded(S.handed === 'right' ? 'left' : 'right');
  else if (e.code === 'KeyP') setS(() => { S.ov.perf = !S.ov.perf; });
});
window.addEventListener('keyup', (e) => { if (e.code === 'Space' && !skipKeys(e.target) && !document.querySelector('[role=dialog]')) e.preventDefault(); });      // a focused button must not also click on Space

// ───────── files: a dropped motion file ─────────
const isMotion = (o: any) => o && typeof o === 'object' && (String(o.schema || '').startsWith('cello.motion') || (o.delta && o.names && o.instrument));
export async function handleFiles(files: File[]) {
  const mids = files.filter((f) => /\.midi?$/i.test(f.name)); if (mids.length) { loadMidi(mids[0]); if (S.tab !== 'roll') setS(() => { S.tab = 'roll'; }); }
  const jsons = files.filter((f) => /\.json$/i.test(f.name));
  if (!jsons.length) { if (files.length && !mids.length) toast('Drop a .motion.json (cello.motion/1) or a .mid (source notes for the piano roll).'); return; }
  for (const f of jsons) { let o; try { o = JSON.parse(await f.text()); } catch { toast.error(`${f.name} is not valid JSON.`); continue; }
    if (isMotion(o)) { setS(() => { S.clip = ''; }); showClip({ M: o, meta: { title: o.title || f.name.replace(/\.json$/i, ''), file: f.name }, kind: 'file' }); toast.success(`${f.name} on stage: press play.`); return; }
    toast.error(`${f.name} is not a cello.motion/1 file.`); }
}

// ───────── boot ─────────
window.addEventListener('pagehide', () => save(true));      // a pending debounced save is not lost on a reload or close
onHashChange(() => {
  applyEngine();
  if (stage) { if (S.cam === 'custom' && S.camPos && S.camTgt) stage.setCamRaw(S.camPos, S.camTgt); else stage.setCam(S.cam); }
  const p = PRESETS.find((x) => x.id === S.clip); if (p && (!CL || CL.meta !== p)) loadPreset(p); else reanchor();
  save(true); markDirty();
});

const manifestReady = (async () => {
  try {
    const r = await firstOk(MANIFESTS.map((m) => url(m)), async (u) => { const m = await getJSON(u); if (!m || !Array.isArray(m.presets) || !m.presets.some((p: any) => p && p.id && p.motion)) throw new Error('no clips in ' + u); return m; });
    MAN = r.v; MBASE = r.u; PRESETS = (MAN.presets || []).filter((p: any) => p && p.id && p.motion);
  } catch { MAN = false; PRESETS = []; }
  setView({ presets: PRESETS, man: MAN, manSrc: MAN ? MBASE.replace(/^https?:\/\/[^/]+/, '') : '' });
})();

(async () => {
  let glb = '';
  try { glb = (await firstOk(GLBS.map((g) => url(g)), async (u) => { const r = await fetch(u, { method: 'HEAD' }); if (!r.ok) throw new Error(String(r.status)); return u; })).u; } catch { glb = url(GLBS[0]); }
  try {
    stage = await createStage(glb, (f) => setView({ stage: { status: 'loading', progress: f } }), () => markDirty());
  } catch (e: any) { setView({ stage: { status: 'error', progress: 0 } }); toast.error('The 3D model did not load: ' + e.message); return; }
  stage.setThree(S.view !== 'single'); if (stageBox) stage.attach(stageBox);
  stage.setXray(S.ov.xray); stage.setView({ body: S.ov.body, marks: S.ov.marks }); ovKey = `${S.ov.xray}|${S.ov.body}|${S.ov.marks}`;
  if (S.cam === 'custom' && S.camPos && S.camTgt) stage.setCamRaw(S.camPos, S.camTgt); else stage.setCam(CAMS[S.cam] ? S.cam : 'perf');
  stage.controls.addEventListener('start', () => { if (S.orbit) { orbitLive = false; setS(() => { S.orbit = false; }); } });
  stage.controls.addEventListener('change', () => markDirty());
  stage.controls.addEventListener('end', () => { const c = stage!.getCam(); setS(() => { S.cam = 'custom'; S.camPos = c.pos; S.camTgt = c.tgt; }); });
  setView({ stage: { status: 'ready', progress: 1 } });
  await manifestReady;
  if (pendingClip) { showClip(pendingClip); pendingClip = null; }
  else { const p = PRESETS.find((x) => x.id === S.clip) || visiblePresets(PRESETS)[0] || PRESETS[0]; if (p) await loadPreset(p); }
  markDirty();
})();

if (capBox) (window as any).__capture = { ready: () => !!(stage && CL), twist: (on: boolean) => { if (stage) { stage.setTwist(on); frame(performance.now()); } }, twistInfo: () => stage && stage.twistInfo(), twistBench: (n: number) => stage && stage.benchTwist(n), twistDiff: () => stage && stage.twistDiff(), CU, at: (t: number) => { if (!stage || !CL) return false; seek(t); frame(performance.now()); return true; }, cam: (n: string) => { setCam(n); frame(performance.now()); }, view: (v: string) => { setS(() => { S.view = v; }); frame(performance.now()); }, raw: (pos: number[], tgt: number[]) => { if (stage) { stage.setCamRaw(pos, tgt); frame(performance.now()); } } };
export { S };
