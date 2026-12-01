// roll.ts: the piano roll tab: pitch (rows, a keyboard strip with note names) against time. It shares the events lane's time axis EXACTLY (same label
// strip width, same NOW position, same seconds-per-width), so the two line up vertically. Notes come from the file's `notes`
// [t, midi, velocity, string, finger]; the bow direction and the ok flag come from the matching events. An optional source .mid is drawn
// behind as thin outlines (local only, see smf.ts).
import { STRCOL, BAD, box, DPR, ticks, articOf, type Grid } from './lanes';
import { noteName, SNAMES, type Review } from './review';

// ───────── the played notes, matched to the events ─────────
export function buildRoll(M: any, R: Review) {
  const SN = R.names.length ? R.names : SNAMES, sIdx = (v: any) => (typeof v === 'number' ? v : typeof v === 'string' ? SN.indexOf(v.toUpperCase()) : -1);
  const raw = (M.notes || []).map((n: any) => ({ t: +n[0], midi: +n[1], vel: +n[2] || 80, str: sIdx(n[3]), finger: Number.isFinite(+n[4]) ? +n[4] : null, art: typeof n[5] === 'string' ? n[5] : '', slur: +n[6] || 0, vib: +n[7] || 0 })).sort((a: any, b: any) => a.t - b.t);
  const ends = R.ev.filter((e) => e.kind === 'stroke_end'), starts = R.ev.filter((e) => e.kind === 'stroke_start');
  const notes = raw.map((n: any, i: number) => {
    const next = i + 1 < raw.length ? raw[i + 1].t : Infinity;
    const st = starts.find((e) => Math.abs(e.t - n.t) < 0.2 && (typeof e.raw.note !== 'number' || e.raw.note < 0 || e.raw.note === n.midi));
    const en = ends.find((e) => e.t > n.t + 0.02 && e.t <= next + 0.05);
    const dur = en ? en.t - n.t : Number.isFinite(next) ? Math.min(2, Math.max(0.12, next - n.t - 0.02)) : 0.6;
    const matched = R.ev.filter((e) => ['stop', 'stroke_start', 'crossing', 'shift'].includes(e.kind) && Math.abs(e.t - n.t) < 0.25 && (e.kind === 'crossing' ? Math.abs(e.t - n.t) < 0.2 : typeof e.raw.note !== 'number' || e.raw.note < 0 || e.raw.note === n.midi));
    const pos = st && st.raw.pos, dir = st ? (st.raw.dir || (pos === 'down' || pos === 'up' ? pos : '')) : '';
    return { ...n, dur: Math.max(0.05, dur), dir, ok: true, matched, mist: null as any };
  });
  const mids = notes.map((n: any) => n.midi);
  return { notes, names: SN, lo: mids.length ? Math.min(...mids) : 48, hi: mids.length ? Math.max(...mids) : 72 };
}

// ───────── the source .mid against the played notes: the offset (the clip may start at a lead-in or an excerpt) and which source notes were played ─────────
export function alignSource(played: any[], src: { notes: any[] }) {
  const S = src.notes; if (!played.length || !S.length) return { offset: 0, matched: [] as boolean[], n: 0, outside: 0 };
  const score = (off: number) => { let k = 0; for (const p of played) { if (S.some((s) => s.midi === p.midi && Math.abs(s.t + off - p.t) < 0.15)) k++; } return k; };
  let best = played[0].t - S[0].t, bk = -1;
  for (const p of played.slice(0, 3)) for (const s of S.slice(0, 80)) { if (s.midi !== p.midi) continue; const off = p.t - s.t, k = score(off); if (k > bk) { bk = k; best = off; } }
  const matched = S.map((s) => played.some((p) => p.midi === s.midi && Math.abs(s.t + best - p.t) < 0.15));
  return { offset: best, matched, n: matched.filter(Boolean).length, outside: 0 };
}

// ───────── the canvas ─────────
const BG = '#101118', GRID = '#2a2c3a', DIM = '#8b8ea6';
export class Roll {
  [k: string]: any;
  constructor(cv: HTMLCanvasElement, onSeek: (t: number, phase: string) => void, onPick: (n: any) => void) {
    this.cv = cv; this.XL = 74; this.R = null; this.roll = null; this.src = null; this.align = null; this.t = 0; this.key = ''; this.hits = []; this.onSeek = onSeek; this.onPick = onPick; this.w = 1; this.zoom = 5;
    let drag = false;
    const tAt = (e: PointerEvent) => { const r = cv.getBoundingClientRect(); return this.t + ((e.clientX - r.left) - this.XN()) / this.PPS(); };
    cv.addEventListener('pointerdown', (e) => { if (!this.roll) return; const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      const hit = this.hits.find((h: any) => x >= h.x0 && x <= h.x1 && y >= h.y0 && y <= h.y1); if (hit) { this.onPick(hit.n); return; }
      drag = true; cv.setPointerCapture(e.pointerId); this.onSeek(tAt(e), 'start'); });
    cv.addEventListener('pointermove', (e) => { if (drag) this.onSeek(tAt(e), 'move'); });
    const up = (e: PointerEvent) => { if (!drag) return; drag = false; this.onSeek(tAt(e), 'end'); }; cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
  }
  set(roll: any) { this.roll = roll; this.key = ''; }
  setSource(src: any, align: any) { this.src = src; this.align = align; this.key = ''; }
  resized() { this.key = ''; }
  XN() { return this.XL + (this.w - this.XL) * 0.32; }
  PPS() { return (this.w - this.XL) / this.zoom; }
  // the visible pitch rows: the clip's notes (+ 2 either side, at least 14 rows), never below C2 unless a note is lower
  range() { const r = this.roll; let lo = Math.min(r.lo - 2, r.hi - 12), hi = Math.max(r.hi + 2, r.lo + 12); lo = Math.max(lo, Math.min(36, r.lo)); if (hi - lo < 13) hi = lo + 13; return [lo, hi]; }
  draw(t: number, o: { zoom: number; loop: number[] | null; hl: any; grid: Grid; layered: boolean }) {
    const cv = this.cv, dpr = DPR(), { w, h } = box(cv); if (!w || !h) return;
    const key = `${w}x${h}@${dpr}|${o.zoom}|${o.layered}`; if (key !== this.key) { this.key = key; cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); this.drawn = null; }
    this.w = w; this.h = h; this.zoom = o.zoom; this.t = t;
    if (this.drawn && t === this.lt && o.loop === this.ll && o.hl === this.lh && o.grid === this.lg) return; this.drawn = true; this.lt = t; this.ll = o.loop; this.lh = o.hl; this.lg = o.grid;
    const g = cv.getContext('2d')!; g.setTransform(dpr, 0, 0, dpr, 0, 0); g.fillStyle = BG; g.fillRect(0, 0, w, h); this.hits = []; const roll = this.roll; if (!roll || !roll.notes.length) return;
    const TOP = 20, BOT = 4, XL = this.XL, xn = this.XN(), pps = this.PPS(), X = (tt: number) => xn + (tt - t) * pps, [lo, hi] = this.range(), nr = hi - lo + 1, rh = (h - TOP - BOT) / nr, Y = (p: number) => TOP + (hi - p) * rh;
    const black = (p: number) => [1, 3, 6, 8, 10].includes(((p % 12) + 12) % 12);
    // rows (a darker band for the black keys) and the octave lines
    for (let p = lo; p <= hi; p++) { g.fillStyle = black(p) ? '#14151d' : '#181922'; g.fillRect(XL, Y(p), w - XL, rh); if (p % 12 === 0) { g.fillStyle = '#3a3d52'; g.fillRect(XL, Y(p) + rh - 1, w - XL, 1); } }
    g.font = '10px system-ui, sans-serif'; g.textBaseline = 'middle';
    for (const k of ticks(o.grid, t - (xn - XL) / pps, t + (w - xn) / pps, this.zoom)) { const x = X(k.t); if (x < XL) continue; g.fillStyle = k.major ? '#4a4d64' : GRID; g.fillRect(Math.round(x), TOP, 1, h - TOP - BOT); if (k.label) { g.fillStyle = DIM; g.fillText(k.label, x + 3, 8); } }
    if (o.loop) { const xa = Math.max(XL, X(o.loop[0])), xb = Math.min(w, X(o.loop[1])); if (xb > xa) { g.fillStyle = 'rgba(110,205,225,0.08)'; g.fillRect(xa, TOP, xb - xa, h - TOP - BOT); g.fillStyle = '#6ecde1'; g.fillRect(xa, TOP - 2, xb - xa, 2); } }
    // the source .mid behind: thin outlines; the ones nobody played (cut, or moved past 0.15 s) dashed in amber
    if (this.src) { const off = this.align ? this.align.offset : 0; g.lineWidth = 1;
      this.src.notes.forEach((s: any, i: number) => { if (s.midi < lo || s.midi > hi) return; const x = X(s.t + off), x1 = X(s.t + off + s.dur); if (x1 < XL || x > w) return; const miss = this.align && !this.align.matched[i];
        g.strokeStyle = miss ? '#ffb04a' : 'rgba(180,184,210,0.55)'; g.setLineDash(miss ? [3, 2] : []); g.strokeRect(Math.max(XL, x) + 0.5, Y(s.midi) + 0.5, Math.max(3, x1 - Math.max(XL, x)), Math.max(3, rh - 1)); }); g.setLineDash([]); }
    // the played notes: colour = string, opacity = velocity, finger number + bow direction inside, a red outline when an event under it is not ok
    for (const n of roll.notes) { if (n.midi < lo || n.midi > hi) continue; const x = X(n.t), x1 = X(n.t + n.dur); if (x1 < XL || x > w) continue; const xa = Math.max(XL, x), y = Y(n.midi) + 1, hh = Math.max(4, rh - 2), ww = Math.max(4, x1 - xa);
      const col = STRCOL[roll.names[n.str]] || '#cccccc'; g.globalAlpha = (0.35 + 0.65 * Math.min(1, n.vel / 127)) * (o.layered ? 0.4 : 1); g.fillStyle = col; g.fillRect(xa, y, ww, hh); g.globalAlpha = 1;
      const on = n.t <= t + 1e-6 && t < n.t + n.dur; if (on) { g.strokeStyle = '#fff'; g.lineWidth = 1; g.strokeRect(xa + 0.5, y + 0.5, ww - 1, hh - 1); }
      if (!n.ok) { g.strokeStyle = BAD; g.lineWidth = 2; g.strokeRect(xa - 1, y - 1, ww + 2, hh + 2); g.lineWidth = 1; }
      if (o.hl && n.mist === o.hl) { g.strokeStyle = '#fff'; g.setLineDash([3, 3]); g.strokeRect(xa - 3, y - 3, ww + 6, hh + 6); g.setLineDash([]); }
      if (o.layered) { g.lineWidth = 1; this.hits.push({ x0: xa, x1: xa + ww, y0: y, y1: y + hh, n }); continue; }
      let tx = xa + 3; const my = y + hh / 2; g.strokeStyle = '#0d0f18'; g.lineWidth = 1.5;
      if (n.dir && hh >= 8 && ww >= 18) { const s = Math.min(4, hh / 2 - 1); g.beginPath(); if (n.dir === 'down') { g.moveTo(tx, my + s); g.lineTo(tx, my - s); g.lineTo(tx + 2 * s, my - s); g.lineTo(tx + 2 * s, my + s); } else { g.moveTo(tx, my - s); g.lineTo(tx + s, my + s); g.lineTo(tx + 2 * s, my - s); } g.stroke(); tx += 2 * s + 4; }
      const A = articOf(n.art); if (A) { g.fillStyle = A.c; g.fillRect(xa, y, ww, 3); }                                        // articulation: a colour strip on top of the note
      if (n.vib) { g.strokeStyle = '#0d0f18'; g.lineWidth = 1.2; g.beginPath(); for (let k = 0; k <= ww; k += 2) { const yy = y + hh - 3 + 1.6 * Math.sin((k / pps) * 2 * Math.PI * n.vib); k ? g.lineTo(xa + k, yy) : g.moveTo(xa, yy); } g.stroke(); g.lineWidth = 1; }       // vibrato: a wave along the bottom of the note
      if (hh >= 8 && x1 - tx > 8 && n.finger != null) { g.fillStyle = '#0d0f18'; g.font = 'bold 10px system-ui, sans-serif'; g.fillText(n.finger === 0 ? 'o' : String(n.finger), tx, my + 0.5); tx += 10; g.font = '10px system-ui, sans-serif'; }
      if (A && hh >= 8 && x1 - tx > 22) { g.fillStyle = '#0d0f18'; g.font = 'bold 9px system-ui, sans-serif'; g.fillText(A.tag + (n.vib ? ' ~' : ''), tx, my + 0.5); g.font = '10px system-ui, sans-serif'; }
      g.lineWidth = 1; this.hits.push({ x0: xa, x1: xa + ww, y0: y, y1: y + hh, n }); }
    // the keyboard strip: white / black keys, note names
    g.fillStyle = BG; g.fillRect(0, 0, XL, h); if (o.layered) { g.fillStyle = '#fff'; g.fillRect(xn, TOP - 4, 2, h - TOP); return; }
    const played = new Set(roll.notes.map((n: any) => n.midi));
    for (let p = lo; p <= hi; p++) { const y = Y(p); g.fillStyle = black(p) ? '#23242f' : '#cfd2e2'; g.fillRect(black(p) ? 0 : 0, y + 0.5, black(p) ? XL * 0.55 : XL - 4, Math.max(1, rh - 1));
      if (rh >= 9 && (p % 12 === 0 || played.has(p) || (rh >= 12 && !black(p)))) { g.fillStyle = black(p) ? '#cfd2e2' : '#262838'; g.font = `${played.has(p) ? 'bold ' : ''}10px system-ui, sans-serif`; g.textAlign = black(p) ? 'left' : 'right'; g.fillText(noteName(p), black(p) ? 3 : XL - 8, y + rh / 2 + 0.5); g.textAlign = 'left'; } }
    g.fillStyle = '#fff'; g.fillRect(xn, TOP - 4, 2, h - TOP);
  }
}
