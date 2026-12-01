import { useCallback, useRef } from 'react';
import { FileMusic, Pause, Play, SkipBack, SkipForward, Repeat, Volume2, VolumeX, X, Orbit, ScanEye, Tag, Crosshair, Guitar } from 'lucide-react';
import { S, useS } from '@/engine/state';
import { setS, togglePlay, step, setA, setB, clearAB, setCam, setOrbit, bindReadout, attachStage, attachTimeline, attachLane, attachRoll, loadMidi, clearMidi, CREDIT } from '@/engine/player';
import { STRCOL, articOf } from '@/engine/lanes';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Button } from '@/components/ui/button';
import { Toggle } from '@/components/ui/toggle';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { Slider } from '@/components/ui/slider';
import { Tip } from '@/components/ui/tooltip';
import { HandedSwitch, Pick, usePlayer, useSides } from './common';
import { cn } from '@/lib/utils';

// the camera presets for a seated cellist; the two close-ups follow the handle's hands
const CAMS: [string, string, string][] = [['perf', 'Front', 'The cellist from the front'], ['side', 'Side', "From the bow side (the cellist's right)"], ['finger', 'Finger', 'Close-up: the neck and the finger hand (whichever side it is on)'], ['bow', 'Bow', 'Close-up: the bow on the string and the bow hand'], ['top', 'Top', 'From above']];

export function StageView({ className }: { className?: string }) {
  const st = usePlayer((v) => v.stage), clip = usePlayer((v) => v.clip), presets = usePlayer((v) => v.presets), m = usePlayer((v) => v.sel), loadingTitle = usePlayer((v) => v.loadingTitle);
  const { mirrored, handed } = useSides(); const cam = useS((s) => s.cam), views = useS((s) => s.view), orbit = useS((s) => s.orbit), ov = useS((s) => s.ov);
  return (
    <section className={cn('relative min-h-0 overflow-hidden bg-stage', className)} aria-label="Stage">
      <div ref={useCallback((el: HTMLDivElement | null) => attachStage(el), [])} className="absolute inset-0" data-testid="stage" />
      <div ref={useCallback((el: HTMLDivElement | null) => bindReadout('hud', el), [])} aria-live="off" style={{ maxWidth: 'calc(var(--main-w, 100%) * 0.9 - 0.75rem)' }} className="pointer-events-none absolute top-2.5 left-3 rounded bg-black/60 px-2 py-0.5 text-[13px] font-semibold empty:hidden" data-testid="hud" />
      <pre ref={useCallback((el: HTMLPreElement | null) => bindReadout('perf', el), [])} hidden className="pointer-events-none absolute top-2.5 right-2.5 m-0 rounded bg-black/75 px-2 py-1.5 font-mono text-[11.5px] leading-snug text-[#cfe]" />
      {clip && mirrored && <div style={{ right: 'calc(100% - var(--main-w, 100%) + 0.75rem)' }} className="pointer-events-none absolute top-9 z-[1] rounded border border-warn/60 bg-black/70 px-2 py-0.5 text-[12.5px] font-semibold text-warn" data-testid="mirror-label">mirrored preview (not a {handed}-handed solve)</div>}
      {clip && m && <div style={{ right: 'calc(100% - var(--main-w, 100%) + 0.75rem)' }} className="pointer-events-none absolute bottom-14 left-3 z-[1] rounded bg-black/70 px-2.5 py-1 text-[12.5px]" data-testid="sel"><b style={{ color: m.col }}>{String(m.cat || m.kind).toUpperCase()}</b> · {m.t.toFixed(2)} s · {m.piece} · {m.reason}</div>}
      {st.status !== 'ready' && <div className="absolute inset-0 flex items-center justify-center gap-2.5 bg-stage text-muted-foreground">
        {st.status === 'loading' ? <><span className="size-4 animate-spin rounded-full border-2 border-muted-foreground border-t-transparent" />Loading the cellist… {Math.round(st.progress * 100)} %</> : 'Could not load the android model. Reload to try again.'}</div>}
      {st.status === 'ready' && !clip && <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center text-muted-foreground">
        {loadingTitle ? <p>{loadingTitle}</p> : <><p><b className="text-foreground">No clip on stage.</b></p><p>{presets.length ? 'Pick a clip' : 'Drop a .motion.json here'} to see the cellist.</p></>}</div>}
      <div style={{ bottom: 'calc(var(--main-b, 0px) + 0.5rem)', maxWidth: 'calc(var(--main-w, 100%) - 1rem)' }} className="absolute left-2 flex flex-wrap items-center gap-1 rounded-md bg-black/55 p-1 backdrop-blur-sm" data-testid="stage-bar">
        <ToggleGroup type="single" size="sm" aria-label="Camera" value={CAMS.some(([c]) => c === cam) ? cam : ''} onValueChange={(v) => v && setCam(v)} data-testid="cams">
          {CAMS.map(([c, l, t]) => <ToggleGroupItem key={c} value={c} aria-label={`${l} camera`} title={t} data-cam={c}>{l}</ToggleGroupItem>)}
        </ToggleGroup>
        <span className="mx-0.5 h-4 w-px bg-border" />
        <Tip span label="Slowly circle the cellist"><Toggle size="sm" pressed={orbit} onPressedChange={setOrbit} data-testid="orbit"><Orbit /><span className={views === 'three' ? 'sr-only' : ''}>Orbit</span></Toggle></Tip>
        <Tip span label="See-through android"><Toggle size="sm" pressed={ov.xray} onPressedChange={(p) => setS(() => { S.ov.xray = p; })} data-testid="xray"><ScanEye /><span className={views === 'three' ? 'sr-only' : ''}>X-ray</span></Toggle></Tip>
        <Tip span label="Show the cello's body (the strings, neck and bow always show)"><Toggle size="sm" pressed={ov.body} onPressedChange={(p) => setS(() => { S.ov.body = p; })} data-testid="body"><Guitar /><span className={views === 'three' ? 'sr-only' : ''}>Cello body</span></Toggle></Tip>
        <Tip span label="Fingertips (solid) and their targets (open); a red line where a tip misses its target"><Toggle size="sm" pressed={ov.marks} onPressedChange={(p) => setS(() => { S.ov.marks = p; })} data-testid="marks"><Crosshair /><span className={views === 'three' ? 'sr-only' : ''}>Markers</span></Toggle></Tip>
        <Tip span label="Name what each hand is doing at the playhead"><Toggle size="sm" pressed={ov.hud} onPressedChange={(p) => setS(() => { S.ov.hud = p; })} data-testid="names"><Tag /><span className={views === 'three' ? 'sr-only' : ''}>Now</span></Toggle></Tip>
        <span className="mx-0.5 h-4 w-px bg-border" />
        <HandedSwitch />
        <ToggleGroup type="single" size="sm" aria-label="Views" value={views} onValueChange={(v) => v && setS(() => { S.view = v; })} data-testid="views">
          <ToggleGroupItem value="single" data-v="single" title="One view: the camera chosen at the left">Single</ToggleGroupItem>
          <ToggleGroupItem value="three" data-v="three" title="Three views on one playhead: the main camera, a close-up of the stopping fingers and a close-up of the bow at the contact point">Three</ToggleGroupItem>
        </ToggleGroup>
      </div>
    </section>
  );
}

export function Transport() {
  const playing = usePlayer((v) => v.playing), clip = usePlayer((v) => v.clip), audio = usePlayer((v) => v.audio);
  const speed = useS((s) => s.speed), loop = useS((s) => s.loop), ab = useS((s) => s.ab), abA = useS((s) => s.abA), snd = useS((s) => s.sound);
  const lstat = abA != null ? `A ${abA.toFixed(2)} s · set B` : ab ? `A–B ${ab[0].toFixed(2)}–${ab[1].toFixed(2)} s${loop ? '' : ' (loop off)'}` : '';
  const off = snd.muted, nNotes = clip ? clip.snd.midi.length : 0, sv = usePlayer((v) => v.snd);
  const samples = snd.engine === 'samples', loading = sv.state === 'loading' || sv.total > sv.loaded;
  const status = !clip ? (samples ? 'Samples' : 'Plain synth') : !nNotes ? 'this file carries no notes: silent' : !samples ? `Plain synth · ${nNotes} notes` : sv.state === 'error' ? 'Samples unavailable: plain synth' : sv.state !== 'ready' ? 'Samples: reading the library…' : loading ? `Samples loading ${sv.loaded}/${sv.total}` : sv.failed ? `Samples · ${sv.failed} failed (synth covers them)` : `Samples · ${sv.total} loaded · ${nNotes} notes`;
  const statusTitle = `${CREDIT}.${sv.unmapped.length ? ` No sample voice for: ${sv.unmapped.join(', ')} (a plain sustain).` : ''}${sv.silent ? ` ${sv.silent} notes were not played by the motion (silent in Performance).` : ''}`;
  return (
    <div className="grid gap-1.5 border-y bg-card px-3 py-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <Tip label="Play / pause (Space) · ←/→ frame · L loop · H handedness · P perf HUD"><Button size="icon" data-testid="play" aria-label={playing ? 'Pause' : 'Play'} disabled={!clip} onClick={() => togglePlay()}>{playing ? <Pause /> : <Play />}</Button></Tip>
        <Tip label="One frame back (←)"><Button size="icon" variant="ghost" aria-label="One frame back" onClick={() => step(-1)}><SkipBack /></Button></Tip>
        <Tip label="One frame on (→)"><Button size="icon" variant="ghost" aria-label="One frame on" onClick={() => step(1)}><SkipForward /></Button></Tip>
        <div className="flex min-w-[9.5em] items-baseline gap-2 tabular-nums">
          <span ref={useCallback((el: HTMLSpanElement | null) => bindReadout('bb', el), [])} title="bar.beat (when the clip has a tempo)" data-testid="bb">–</span>
          <span ref={useCallback((el: HTMLSpanElement | null) => bindReadout('tt', el), [])} className="text-xs text-muted-foreground" data-testid="tt" />
        </div>
        <ToggleGroup type="single" variant="outline" size="sm" aria-label="Speed" value={String(speed)} onValueChange={(v) => v && setS(() => { S.speed = +v; }, { anchor: true })} data-testid="speed">
          {[['0.25', '¼×'], ['0.5', '½×'], ['1', '1×']].map(([v, l]) => <ToggleGroupItem key={v} value={v} aria-label={`Speed ${l}`} data-v={v}>{l}</ToggleGroupItem>)}
        </ToggleGroup>
        <div className="flex flex-wrap items-center gap-1">
          <Tip span label="Loop (L): the whole clip, or A–B when set"><Toggle variant="outline" size="sm" pressed={loop} onPressedChange={(p) => setS(() => { S.loop = p; }, { anchor: true })} data-testid="loop"><Repeat />Loop</Toggle></Tip>
          <Tip label="Set loop point A at the playhead"><Button variant="outline" size="sm" onClick={setA} data-testid="la">A</Button></Tip>
          <Tip label="Set loop point B at the playhead"><Button variant="outline" size="sm" onClick={setB} data-testid="lb">B</Button></Tip>
          <Tip label="Clear A–B (loop the whole clip)"><Button variant="ghost" size="icon-sm" aria-label="Clear the A–B loop" disabled={!ab && abA == null} onClick={clearAB}><X /></Button></Tip>
          <span className="text-xs text-muted-foreground tabular-nums">{lstat}</span>
        </div>
      </div>
      <div className="cstack h-[76px]" ref={useCallback((el: HTMLDivElement | null) => { if (!el) attachTimeline(null, null); else attachTimeline(el.children[0] as HTMLCanvasElement, el.children[1] as HTMLCanvasElement); }, [])}>
        <canvas /><canvas aria-label="Timeline: drag to scrub" className="cursor-pointer touch-none" data-testid="timeline" />
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <span className="text-xs text-muted-foreground">Sound</span>
        <ToggleGroup type="single" variant="outline" size="sm" aria-label="Sound source" className="shrink-0" value={snd.mode} onValueChange={(v) => v && setS(() => { S.sound.mode = v; }, { anchor: true })} data-testid="sound-mode">
          <ToggleGroupItem value="off" data-v="off" title="Silent">Off</ToggleGroupItem>
          <ToggleGroupItem value="midi" data-v="midi" title="What should sound: the file's notes">MIDI</ToggleGroupItem>
          <ToggleGroupItem value="hits" data-v="hits" title="What was played: a note sounds when its stop or stroke happens (a missed note is silent)">Performance</ToggleGroupItem>
          <ToggleGroupItem value="stack" data-v="stack" title="Stack: MIDI on the left, the performance on the right">Stack</ToggleGroupItem>
        </ToggleGroup>
        <Pick label="Sound engine" testid="sound-engine" className="w-28" value={snd.engine} onChange={(v) => setS(() => { S.sound.engine = v; S.sound.engineUser = true; }, { anchor: true })} items={[['samples', 'Samples'], ['synth', 'Synth']]} />
        <Vol label="MIDI" value={snd.vm} on={(v) => { S.sound.vm = v; }} testid="vol-midi" />
        <Vol label="Played" value={snd.vp} on={(v) => { S.sound.vp = v; }} testid="vol-played" />
        <Tip span label={!audio ? 'Sound starts with the first play' : off ? 'Sound is muted: click to unmute' : 'Mute'}>
          <Toggle size="sm" aria-label="Mute" pressed={off} onPressedChange={(p) => setS(() => { S.sound.muted = p; }, { anchor: true })} data-testid="mute">{off ? <VolumeX /> : <Volume2 />}</Toggle>
        </Tip>
        <span className="text-xs text-muted-foreground tabular-nums" data-testid="snd-status" title={statusTitle}>{status}</span>
        <span className="text-[11px] text-muted-foreground max-lg:hidden" data-testid="snd-credit">{CREDIT}</span>
      </div>
    </div>
  );
}
function Vol({ label, value, on, testid }: { label: string; value: number; on: (v: number) => void; testid: string }) {
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground" title={`${label} volume`}>{label}
      <Slider className="w-20" min={0} max={1.5} step={0.05} value={[value]} aria-label={`${label} volume`} data-testid={testid}
        onValueChange={([v]) => setS(() => on(v))} onValueCommit={([v]) => setS(() => on(v), { anchor: true })} />
    </label>
  );
}

// ───────── the bottom panel: Events | Piano roll | Layered (the 3D view above is always shown) ─────────
// Events = the event lanes; Piano roll = pitch against time; Layered = the roll's bars (dim) behind the event lanes. All on one time axis, the same zoom and playhead.
export function LaneBox({ className }: { className?: string }) {
  const zoom = useS((s) => s.zoom), tab = useS((s) => s.tab), clip = usePlayer((v) => v.clip), src = usePlayer((v) => v.src);
  const fileIn = useRef<HTMLInputElement>(null), none = clip && !clip.roll.notes.length, showRoll = tab !== 'events', showLane = tab !== 'roll';
  const hint = tab === 'events' ? 'a bow lane over a finger lane per string · bar = a stop (finger) or a stroke (bow) · red box = missed its target · click to seek'
    : tab === 'roll' ? 'bar = a note by pitch, colour = string, finger + bow direction inside, red = an event under it missed · click a note, drag to seek'
      : 'dim bars = the notes (the roll), full bars = the strokes and stops · click to seek';
  return (
    <section className={cn('flex min-h-[90px] flex-col bg-stage', className)} aria-label="Event lane and piano roll">
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 px-3 py-1">
        <ToggleGroup type="single" size="sm" aria-label="Bottom view" value={tab} onValueChange={(v) => v && setS(() => { S.tab = v; })} data-testid="tabs">
          {[['events', 'Events'], ['roll', 'Piano roll'], ['layer', 'Layered']].map(([v, l]) => <ToggleGroupItem key={v} value={v} data-v={v} data-testid={`tab-${v}`} className="h-6 px-2">{l}</ToggleGroupItem>)}
        </ToggleGroup>
        <ToggleGroup type="single" size="sm" aria-label="Lane zoom" value={String(zoom)} onValueChange={(v) => v && setS(() => { S.zoom = +v; })} data-testid="zoom">
          {['5', '2.5', '1.25'].map((v) => <ToggleGroupItem key={v} value={v} data-v={v} className="h-6 px-2">{v} s</ToggleGroupItem>)}
        </ToggleGroup>
        {showRoll && <span className="flex items-center gap-1.5 text-xs text-muted-foreground">{['C', 'G', 'D', 'A'].map((s) => <span key={s}><i className="sw" style={{ background: STRCOL[s] }} />{s}</span>)}</span>}
        {clip && (() => { const c: Record<string, number> = {}; let v = 0; for (const n of clip.roll.notes) { if (n.art) c[n.art] = (c[n.art] || 0) + 1; if (n.vib) v++; } const ks = Object.keys(c); return ks.length ? <span className="flex flex-wrap items-center gap-1 text-[10px]" data-testid="artic-legend" title="Articulation of each note (read from the file's notes): a colour strip on the bar and a tag; ~ = vibrato">{ks.map((a) => <span key={a} className="rounded px-1 py-px font-medium text-[#0d0f18]" title={articOf(a)?.name} style={{ background: articOf(a)?.c || '#999' }}>{(() => { const A = articOf(a); return A ? (A.known ? A.tag : A.name) : a; })()} {c[a]}</span>)}{v > 0 && <span className="rounded border px-1 py-px text-muted-foreground">~ vibrato {v}</span>}</span> : null; })()}
        <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground max-md:hidden">{hint}</span>
        {showRoll && <span className="ml-auto flex items-center gap-1.5">
          {src && <span className="text-xs text-muted-foreground" data-testid="src-info" title="Thin outlines behind the played notes: the source .mid. Amber dashed = a source note nobody played (cut, or moved more than 0.15 s).">{src.name}: {src.matched} of {src.total} played{src.outside ? ` · ${src.outside} out of range` : ''} · {src.offset >= 0 ? '+' : ''}{src.offset.toFixed(2)} s</span>}
          <Tip label="Overlay a source .mid behind the played notes (read in this tab only; nothing is uploaded or saved). You can also drop one on the page."><Button size="sm" variant="outline" className="h-6" onClick={() => fileIn.current?.click()} data-testid="btn-mid"><FileMusic />{src ? 'Another .mid' : 'Source .mid'}</Button></Tip>
          {src && <Button size="icon-sm" variant="ghost" aria-label="Remove the source .mid" onClick={clearMidi}><X /></Button>}
          <input ref={fileIn} type="file" hidden accept=".mid,.midi,audio/midi,audio/x-midi" data-testid="file-mid" onChange={(e) => { const f = e.target.files?.[0]; if (f) loadMidi(f); e.target.value = ''; }} />
        </span>}
      </div>
      <div className="relative min-h-0 flex-1">
        <canvas ref={useCallback((el: HTMLCanvasElement | null) => attachRoll(el), [])} aria-label="Piano roll: click a note to select it, drag to seek" className={cn('absolute inset-0 block h-full w-full cursor-pointer touch-none', !showRoll && 'hidden', tab === 'layer' && 'pointer-events-none')} data-testid="roll" />
        <canvas ref={useCallback((el: HTMLCanvasElement | null) => attachLane(el), [])} aria-label="Event lane: click to seek" className={cn('absolute inset-0 block h-full w-full cursor-pointer', !showLane && 'hidden')} data-testid="lane" />
        {none && showRoll && <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-4 text-center text-muted-foreground" data-testid="roll-empty">this clip has no notes (a one-hand test)</div>}
      </div>
    </section>
  );
}
