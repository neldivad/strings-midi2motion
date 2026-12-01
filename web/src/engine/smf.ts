// smf.ts: a small Standard MIDI File reader (from the drum app's smf.ts: format 0/1, ticks-per-quarter division, running status), cut down to
// plain notes in seconds, for the piano roll's SOURCE overlay. The file is read in this browser tab and kept in memory only: never uploaded, never saved.
export function parseSMF(buf: ArrayBuffer) {
  const d = new DataView(buf); let p = 0;
  const str = (n: number) => { let s = ''; for (let i = 0; i < n; i++) s += String.fromCharCode(d.getUint8(p + i)); p += n; return s; };
  const u32 = () => { const v = d.getUint32(p); p += 4; return v; }, u16 = () => { const v = d.getUint16(p); p += 2; return v; };
  if (buf.byteLength < 14 || str(4) !== 'MThd') throw new Error('not a MIDI file (no MThd header)');
  const hl = u32(), format = u16(), ntr = u16(), div = u16(); p = 8 + hl;
  if (div & 0x8000) throw new Error('SMPTE-timed MIDI files are not supported');
  const notes: any[] = [], tempos: any[] = [], sigs: any[] = [];
  for (let t = 0; t < ntr && p + 8 <= buf.byteLength; t++) {
    const id = str(4), len = u32(), end = Math.min(buf.byteLength, p + len);
    if (id !== 'MTrk') { p = end; continue; }
    let tick = 0, run = 0; const open = new Map();
    const vlq = () => { let v = 0, b; do { b = d.getUint8(p++); v = (v << 7) | (b & 0x7f); } while (b & 0x80 && p < end); return v; };
    while (p < end) {
      tick += vlq(); let st = d.getUint8(p);
      if (st < 0x80) st = run; else { p++; if (st < 0xf0) run = st; }
      if (st === 0xff) { const type = d.getUint8(p++), n = vlq(), s = p; p += n;
        if (type === 0x51 && n === 3) tempos.push({ tick, uspq: (d.getUint8(s) << 16) | (d.getUint8(s + 1) << 8) | d.getUint8(s + 2) });
        else if (type === 0x58 && n >= 2) sigs.push({ tick, num: d.getUint8(s), den: 2 ** d.getUint8(s + 1) });
        else if (type === 0x2f) { p = end; }
        continue; }
      if (st === 0xf0 || st === 0xf7) { p += vlq(); continue; }
      const hi = st & 0xf0, ch = st & 0x0f;
      if (hi === 0xc0 || hi === 0xd0) { p += 1; continue; }
      const a = d.getUint8(p++), b = d.getUint8(p++);
      if (hi === 0x90 && b > 0) { const n = { tick, ch, pitch: a, vel: b, dur: 0 }; notes.push(n); open.set(ch * 128 + a, n); }
      else if (hi === 0x80 || (hi === 0x90 && b === 0)) { const n = open.get(ch * 128 + a); if (n) { n.dur = tick - n.tick; open.delete(ch * 128 + a); } }
    }
    p = end;
  }
  notes.sort((x, y) => x.tick - y.tick); tempos.sort((x, y) => x.tick - y.tick);
  return { format, tpq: div, notes, tempos, sigs };
}
// seconds at a tick, from the tempo map
function timer(tpq: number, tempos: any[]) {
  const segs: any[] = []; let t = 0, lastTick = 0, us = 500000;
  for (const x of tempos) { t += ((x.tick - lastTick) * us) / tpq / 1e6; segs.push({ tick: x.tick, t, us: x.uspq }); lastTick = x.tick; us = x.uspq; }
  return (tick: number) => { let s = { tick: 0, t: 0, us: 500000 }; for (const x of segs) { if (x.tick <= tick) s = x; else break; } return s.t + ((tick - s.tick) * s.us) / tpq / 1e6; };
}
// the pitched notes in seconds (channel 10 is drums: left out when anything else is there)
export function sourceNotes(buf: ArrayBuffer, name: string) {
  const smf = parseSMF(buf), sec = timer(smf.tpq, smf.tempos), pitched = smf.notes.filter((n) => n.ch !== 9), use = pitched.length ? pitched : smf.notes;
  const notes = use.map((n) => ({ t: sec(n.tick), dur: Math.max(0.05, sec(n.tick + (n.dur || smf.tpq / 4)) - sec(n.tick)), midi: n.pitch, vel: n.vel }));
  const sig = smf.sigs[0] || { num: 4, den: 4 }, bpm = smf.tempos.length ? 60e6 / smf.tempos[0].uspq : 120;
  return { name, notes, bpm, bpb: (sig.num * 4) / sig.den };      // bpb: quarter notes per bar
}
