// audio.ts: the page's sound. engine 'samples' = the CC0 cello samples (sounds.ts: a voice per articulation); 'synth' = a plain cello-ish synth
// (a sawtooth through a low-pass, a slow attack), which also covers any note whose samples are not loaded yet or failed to load.
// No AudioContext exists until the first play (to save compute, and the autoplay rules): until then the page is silent. Muted by default.
import { voice, type Bank, type Ev } from './sounds';

export class Synth {
  [k: string]: any;
  constructor() { this.ac = null; this.out = null; this.vol = 0.8; this.muted = true; this.pending = []; this.count = 0; this.vsrc = { midi: 1, hits: 1 }; this.engine = 'samples'; this.bank = null; this.n = { samples: 0, synth: 0, wait: 0 }; }

  // call from a user gesture
  unlock() {
    if (!this.ac) { const AC = window.AudioContext || (window as any).webkitAudioContext; if (!AC) return false; this.ac = new AC(); this.out = this.ac.createGain(); this.out.connect(this.ac.destination); this.applyGain(); }
    if (this.ac.state === 'suspended') this.ac.resume().catch(() => {});
    return true;
  }
  get live() { return !!this.ac && this.ac.state === 'running' && !this.muted; }
  setVolume(v: number) { this.vol = Math.max(0, Math.min(1, v)); this.applyGain(); }
  setMuted(m: boolean) { this.muted = !!m; this.applyGain(); }
  applyGain() { if (this.out) this.out.gain.setTargetAtTime(this.muted ? 0 : this.vol * this.vol, this.ac.currentTime, 0.015); }

  // one note: `at` = the exact AudioContext time to start (the look-ahead scheduler's); o.src = 'midi' (what should sound) | 'hits' (what was played); in stack mode MIDI pans left, the performance right
  note(midi: number, vel: number, dur: number, at: number, o: { src?: string; stack?: boolean } = {}) {
    if (!this.live) return;
    const src = o.src || 'hits', lvl = (this.vsrc as any)[src] ?? 1; if (lvl <= 0) return;
    const a = this.ac, now = a.currentTime, t0 = Math.max(at, now), f = 440 * Math.pow(2, (midi - 69) / 12), amp = 0.5 * (0.25 + 0.5 * Math.max(0, Math.min(1, vel / 127)));
    const g = a.createGain(), lp = a.createBiquadFilter(), o1 = a.createOscillator(), o2 = a.createOscillator(), end = t0 + Math.max(0.12, dur);
    o1.type = 'sawtooth'; o2.type = 'triangle'; o1.frequency.value = f; o2.frequency.value = f; o1.detune.value = 4; o2.detune.value = -4;
    lp.type = 'lowpass'; lp.frequency.value = Math.min(6000, f * 5 + 500); lp.Q.value = 0.7;
    g.gain.setValueAtTime(0.0001, t0); g.gain.linearRampToValueAtTime(amp, t0 + 0.07); g.gain.setValueAtTime(amp, Math.max(t0 + 0.07, end - 0.05)); g.gain.linearRampToValueAtTime(0.0001, end + 0.08);
    o1.connect(lp); o2.connect(lp); lp.connect(g); const bus = a.createGain(); bus.gain.value = lvl; g.connect(bus);
    if (o.stack && a.createStereoPanner) { const pn = a.createStereoPanner(); pn.pan.value = src === 'midi' ? -0.85 : 0.85; bus.connect(pn); pn.connect(this.out); } else bus.connect(this.out);
    o1.start(t0); o2.start(t0); o1.stop(end + 0.1); o2.stop(end + 0.1); this.count++;
    const rec = { t0, nodes: [o1, o2], bus: g }; if (t0 > now + 0.004) { this.pending.push(rec); if (this.pending.length > 256) this.pending = this.pending.filter((p: any) => p.t0 > now); }
  }

  // one sound event (sounds.ts Ev): the sample voice when its samples are decoded, else the plain synth (and the samples are requested)
  play(ev: Ev, at: number, o: { src?: string; stack?: boolean } = {}) {
    if (!this.live) return;
    if (this.engine === 'samples' && this.bank && this.bank.state === 'ready') {
      const r = this.bank.ready(ev); if (r === 1) { this.sample(ev, at, o); return; } if (r === 0) this.n.wait++;
    }
    this.n.synth++; this.note(ev.midi, ev.vel, Math.min(ev.dur, ev.v === 'knock' ? 0.15 : 6), at, o);
  }
  sample(ev: Ev, at: number, o: { src?: string; stack?: boolean }) {
    const src = o.src || 'hits', lvl = (this.vsrc as any)[src] ?? 1; if (lvl <= 0) return;
    const a = this.ac, now = a.currentTime, t0 = Math.max(at, now), bus = a.createGain(); bus.gain.value = lvl;
    if (o.stack && a.createStereoPanner) { const pn = a.createStereoPanner(); pn.pan.value = src === 'midi' ? -0.85 : 0.85; bus.connect(pn); pn.connect(this.out); } else bus.connect(this.out);
    const nodes = voice(a, bus, this.bank as Bank, ev, t0); if (!nodes) { bus.disconnect(); return; }
    this.n.samples++; const rec = { t0, nodes, bus }; if (t0 > now + 0.004) { this.pending.push(rec); if (this.pending.length > 256) this.pending = this.pending.filter((p: any) => p.t0 > now); }
  }
  // drop every voice queued for the future (a seek, a re-anchor, a pause); a sounding note rings out its tail
  flush() { if (!this.ac) return; const now = this.ac.currentTime; for (const p of this.pending) if (p.t0 > now) { for (const n of p.nodes) { try { n.stop(0); } catch { /* not started */ } } try { p.bus.disconnect(); } catch { /* gone */ } } this.pending = []; }
}
