// lanes.ts: hand colours, the row ids and the transport's timeline: a static base canvas (one row per hand + string, a bar for each
// stop or stroke, a red outline when the event missed) under a thin playhead canvas, scrubbable.
// A row id is `<hand>:<string name>`, e.g. 'L:D' = the left hand's stops on the D string, 'R:A' = the bow on the A string.

// colours belong to the ROLE: the finger hand (stops the strings) is pink, the bow hand is blue, whichever side the player holds them on
export const HCOL: Record<string, string> = { F: '#ff7ac4', B: '#5cc8ff' };
export const BAD = '#ff4f4f', OKC = '#6fdc9c';
// articulation (R-618, widened R-643 round): a colour and a short tag per name, by FAMILY. The lanes, the roll, the legend and the clip cards share this table.
// Families: sustained (blue / green, the bow stays on the string) · bounce (violet: the hair leaves the string) · percussive (red / orange: a strike) ·
// contact (teal / cyan: where or with what the hair meets the string) · pizzicato (gold / yellow: no bow) · ornament (pink / magenta: tremolo, vibrato, trill).
// An unknown name still shows: its family is guessed from the words in it, else a neutral grey, and the raw name is the tag and the label.
export type Artic = { c: string; tag: string; name: string; fam: string; known?: boolean };
export const FAMILY: Record<string, { c: string; name: string }> = {
  sustain: { c: '#8fb7ff', name: 'sustained' }, bounce: { c: '#c79bff', name: 'bounce' }, percussive: { c: '#ff7b5c', name: 'percussive' },
  contact: { c: '#4fd1c5', name: 'contact' }, pizz: { c: '#ffd24a', name: 'pizzicato' }, ornament: { c: '#ff8fd0', name: 'ornament' }, other: { c: '#a3a8bd', name: 'other' },
};
const A = (fam: string, tag: string, name: string, c?: string): Artic => ({ c: c || FAMILY[fam].c, tag, name, fam, known: true });
export const ARTIC: Record<string, Artic> = {
  detache: A('sustain', 'det', 'détaché'), sustain: A('sustain', 'det', 'sustain'), tenuto: A('sustain', 'ten', 'tenuto'), legato: A('sustain', 'leg', 'legato', '#7be0b0'), portato: A('sustain', 'port', 'portato', '#5fb8e8'), staccato: A('sustain', 'stac', 'staccato', '#ffcf6b'),
  spiccato: A('bounce', 'spic', 'spiccato'), sautille: A('bounce', 'saut', 'sautillé', '#e58cff'), ricochet: A('bounce', 'ric', 'ricochet', '#b48cff'), jete: A('bounce', 'jeté', 'jeté', '#a98bff'),
  accent: A('percussive', 'acc', 'accent', '#ff6b6b'), marcato: A('percussive', 'marc', 'marcato', '#ff4f93'), martele: A('percussive', 'mart', 'martelé', '#ff9a52'), swerve: A('percussive', 'swv', 'swerve accent', '#ff8a6b'),
  knock: A('percussive', 'knk', 'knock', '#ffb27a'), col_legno_battuto: A('percussive', 'c.l.b', 'col legno battuto', '#ff9f80'),
  sul_tasto: A('contact', 'tasto', 'sul tasto'), sul_ponticello: A('contact', 'pont', 'sul ponticello', '#2fb8d8'), col_legno_tratto: A('contact', 'c.l.t', 'col legno tratto', '#7fe0c0'), flautando: A('contact', 'flaut', 'flautando', '#74dccb'),
  pizzicato: A('pizz', 'pizz', 'pizzicato'), bartok_pizzicato: A('pizz', 'bart', 'Bartók pizzicato', '#ffb340'), snap_pizzicato: A('pizz', 'snap', 'snap pizzicato', '#ffb340'),
  tremolo: A('ornament', 'trem', 'tremolo'), forearm_vibrato: A('ornament', 'f.vib', 'forearm vibrato', '#ff7ac4'), vibrato: A('ornament', 'vib', 'vibrato', '#ff7ac4'), trill: A('ornament', 'trill', 'trill', '#ff9fd8'),
};
// "Col Legno Battuto", "col-legno battuto", "Bartók pizz." -> a lookup key
const artKey = (a: any) => String(a || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
const ALIAS: Record<string, string> = { bartok: 'bartok_pizzicato', bartok_pizz: 'bartok_pizzicato', snap_pizz: 'snap_pizzicato', pizz: 'pizzicato', jette: 'jete', tasto: 'sul_tasto', ponticello: 'sul_ponticello', pont: 'sul_ponticello', col_legno: 'col_legno_battuto', legno_battuto: 'col_legno_battuto', legno_tratto: 'col_legno_tratto', swerve_accent: 'swerve', accent_swerve: 'swerve', tremolando: 'tremolo', forearm_vib: 'forearm_vibrato', martellato: 'martele' };
const GUESS: [RegExp, string][] = [[/pizz|snap/, 'pizz'], [/legno.*batt|knock|strike|hit|slap|swerve|accent|mart|marc|sfz/, 'percussive'], [/legno|tasto|pont|flaut|harmonic|sul_|scratch|breath/, 'contact'], [/spic|saut|ric|jet|bounc|flying|off/, 'bounce'], [/trem|vib|trill|mord|turn|gliss|ornam|shake/, 'ornament'], [/leg|det|ten|sust|port|stac|slur/, 'sustain']];
export function articOf(a: any): Artic | null {
  const raw = String(a ?? '').trim(); if (!raw) return null;
  const k = artKey(raw), hit = ARTIC[k] || ARTIC[ALIAS[k]]; if (hit) return hit;
  const fam = (GUESS.find(([re]) => re.test(k)) || [null, 'other'])[1];
  return { ...A(fam, raw.length > 5 ? raw.slice(0, 4) + '.' : raw, raw), known: false };
}
export const STRCOL: Record<string, string> = { C: '#ff9f6b', G: '#ffd36b', D: '#b6ec9f', A: '#8fdcff' };      // by string, on the stage and in the piano roll
export const rowHand = (id: string) => id[0];
export const rowString = (id: string) => id.slice(2);
export const rowLabel = (id: string) => `${id[0] === 'B' ? 'Bow' : 'Finger'} · ${id.slice(2)}`;
// the time grid: bars and beats when the clip has a tempo (file `chart`, `meta.bpm`, or a loaded source .mid), else seconds
export type Grid = { lead: number; beat: number; bpb: number; bar0: number } | null;
export function ticks(grid: Grid, t0: number, t1: number, zoom = 5): { t: number; major: boolean; label: string }[] {
  const out: { t: number; major: boolean; label: string }[] = [];
  if (grid) { for (let k = Math.floor((t0 - grid.lead) / grid.beat) - 1; k <= Math.ceil((t1 - grid.lead) / grid.beat) + 1; k++) { const q = k / grid.bpb, major = Math.abs(q - Math.round(q)) < 1e-6; out.push({ t: grid.lead + k * grid.beat, major, label: major ? String(grid.bar0 + Math.round(q)) : '' }); } return out; }
  const step = zoom >= 5 ? 1 : zoom >= 2.5 ? 0.5 : 0.25; for (let s = Math.floor(t0 / step) * step; s <= t1; s += step) out.push({ t: s, major: true, label: `${+s.toFixed(2)} s` }); return out;
}
export const barBeat = (grid: Grid, t: number) => { if (!grid) return '–'; const b = (t - grid.lead) / grid.beat, bar = grid.bar0 + Math.floor(b / grid.bpb), beat = Math.floor(((b % grid.bpb) + grid.bpb) % grid.bpb) + 1; return `${bar}.${beat}`; };
const BG = '#14151d', ROWA = '#191a24', ROWB = '#16171f', TICK = '#2c2e3d', DIM = '#8b8ea6';

// canvas boxes: measured once per (debounced) resize by the player, so drawing a frame never reads layout
const BOX = new WeakMap<HTMLCanvasElement, { w: number; h: number }>();
export function measure(cv: HTMLCanvasElement | null) { if (cv) BOX.set(cv, { w: cv.clientWidth, h: cv.clientHeight }); }
export function box(cv: HTMLCanvasElement) { let b = BOX.get(cv); if (!b) { measure(cv); b = BOX.get(cv)!; } return b; }
export const DPR = () => Math.min(2, devicePixelRatio || 1);
export function fit(cv: HTMLCanvasElement) { const dpr = DPR(), { w, h } = box(cv); if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); } const g = cv.getContext('2d')!; g.setTransform(dpr, 0, 0, dpr, 0, 0); return { g, w, h }; }

// ---- the transport timeline ----
export class Timeline {
  [k: string]: any;
  constructor(base: HTMLCanvasElement, top: HTMLCanvasElement, onSeek: (t: number, phase: string) => void) {
    this.cv = base; this.top = top; this.clip = null; this.dirty = true; this.onSeek = onSeek; this.LX = 14; this.lastX = -1; this.loop = null;
    let drag = false;
    const at = (e: PointerEvent) => { const r = top.getBoundingClientRect(), x = e.clientX - r.left; return this.clip ? Math.max(0, Math.min(1, (x - this.LX) / (r.width - this.LX - 4))) * this.clip.dur : 0; };
    top.addEventListener('pointerdown', (e) => { if (!this.clip) return; drag = true; top.setPointerCapture(e.pointerId); this.onSeek(at(e), 'start'); });
    top.addEventListener('pointermove', (e) => { if (drag) this.onSeek(at(e), 'move'); });
    const up = (e: PointerEvent) => { if (!drag) return; drag = false; this.onSeek(at(e), 'end'); }; top.addEventListener('pointerup', up); top.addEventListener('pointercancel', up);
  }
  // clip: {dur, rows: [ids], marks: [{t, t1, row, cls: 'ok'|'bad', kind}]}
  set(clip: any) { this.clip = clip; this.dirty = true; this.cv.parentElement.style.height = clip ? `${18 + Math.max(3, clip.rows.length) * 7 + 4}px` : '22px'; }
  X(t: number) { return this.LX + (t / this.clip.dur) * (this.w - this.LX - 4); }
  paintBase() {
    const { g, w, h } = fit(this.cv); this.w = w; this.h = h; this.dirty = false; this.lastX = -1; g.fillStyle = BG; g.fillRect(0, 0, w, h); const c = this.clip; if (!c) return;
    const top = 16, rh = (h - top - 3) / Math.max(1, c.rows.length);
    c.rows.forEach((id: string, i: number) => { g.fillStyle = i % 2 ? ROWB : ROWA; g.fillRect(this.LX, top + i * rh, w - this.LX - 4, rh); g.fillStyle = HCOL[rowHand(id)] || DIM; g.fillRect(this.LX - 6, top + i * rh + 0.5, 3, Math.max(1, rh - 1)); });
    g.font = '10px system-ui, sans-serif'; g.textBaseline = 'middle';
    g.fillStyle = DIM; g.fillText(c.grid ? 'bar' : 's', 0, 6);
    if (c.grid) { let lastLab = -1e9; for (const k of ticks(c.grid, 0, c.dur)) { if (k.t < 0 || k.t > c.dur) continue; const x = this.X(k.t); g.fillStyle = k.major ? '#4a4d64' : TICK; g.fillRect(Math.round(x), k.major ? 10 : top, 1, h - (k.major ? 10 : top) - 3); if (k.label && x - lastLab > 26) { g.fillStyle = DIM; g.fillText(k.label, x + 3, 6); lastLab = x; } } }
    else { const step = c.dur > 20 ? 5 : c.dur > 8 ? 2 : 1; for (let s = 0; s <= c.dur + 1e-6; s += step) { const x = this.X(s); g.fillStyle = TICK; g.fillRect(Math.round(x), 10, 1, h - 13); g.fillStyle = DIM; g.fillText(String(s), x + 3, 6); } }
    const ri = Object.fromEntries(c.rows.map((id: string, i: number) => [id, i]));
    for (const m of c.marks) { const i = ri[m.row]; if (i == null) continue; const x = this.X(m.t), x1 = m.t1 != null ? this.X(m.t1) : x, y = top + i * rh + 0.5, hh = Math.max(2, rh - 1);
      g.fillStyle = HCOL[m.role] || DIM; g.globalAlpha = 0.9; g.fillRect(x - 1, y, Math.max(2, x1 - x), hh); g.globalAlpha = 1;
      if (m.cls === 'bad') { g.fillStyle = BAD; g.fillRect(x - 1.5, y - 1, 3, hh + 2); } }
  }
  resized() { this.dirty = true; }
  // the playhead (and the loop span) on the thin top canvas; only when it moved by a pixel
  draw(t: number, loop: number[] | null) {
    if (this.dirty || this.cv.width !== Math.round(box(this.cv).w * DPR())) this.paintBase();
    if (!this.clip) return; const x = Math.round(this.X(t) * 2) / 2;
    if (x === this.lastX && loop === this.loopRef) return; this.lastX = x; this.loopRef = loop;
    const { g, w, h } = fit(this.top); g.clearRect(0, 0, w, h);
    if (loop) { const a = this.X(loop[0]), b = this.X(loop[1]); g.fillStyle = 'rgba(110,205,225,0.10)'; g.fillRect(a, 0, b - a, h); g.fillStyle = '#6ecde1'; g.fillRect(a, 0, b - a, 2); }
    g.fillStyle = 'rgba(255,255,255,0.07)'; g.fillRect(this.LX, 0, x - this.LX, h); g.fillStyle = '#ffffff'; g.fillRect(x - 1, 0, 2, h);
  }
}
