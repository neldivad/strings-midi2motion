import { memo, useCallback, useLayoutEffect, useMemo } from 'react';
import { ChevronDown, Repeat, Check, X as XIcon } from 'lucide-react';
import { S, useS } from '@/engine/state';
import { setS, jumpTo, jumpFrame, loopMistake, attachCum, bindReadout, remarkPast, CREDIT } from '@/engine/player';
import { listFor, checksFor, series, tolOf, CATS, CAT_LABEL, EXT, COL, TYPES } from '@/engine/review';
import { HCOL, BAD, barBeat } from '@/engine/lanes';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Tip } from '@/components/ui/tooltip';
import { Chip, usePlayer, useSides } from './common';
import { cn } from '@/lib/utils';

export function ReviewPanel({ phone = false }: { phone?: boolean }) {
  if (phone) return (
    <div className="grid gap-2 p-2"><Info /><TallyCard /><ChecksCard /><Mistakes phone /></div>
  );
  return (
    <aside className="flex h-full min-h-0 flex-col gap-2 bg-background p-2" aria-label="Check">
      <ScrollArea className="max-h-[58%] shrink-0"><div className="grid gap-2"><Info /><TallyCard /><ChecksCard /></div></ScrollArea>
      <Mistakes />
    </aside>
  );
}

function Info() {
  const { side } = useSides(); const clip = usePlayer((v) => v.clip), presets = usePlayer((v) => v.presets), loadingTitle = usePlayer((v) => v.loadingTitle), open = useS((s) => s.panels.info);
  const body = useMemo(() => {
    if (!clip) return null;
    const { M, meta, R } = clip, m = meta || {}, I = M.instrument || {}, nF = R.ev.filter((e: any) => e.role === 'F').length, nB = R.ev.filter((e: any) => e.role === 'B').length;
    const pass = R.checks.filter((c: any) => c.pass).length;
    return { title: m.title || M.title || 'Motion', lines: [m.synthetic || M.synthetic ? 'A made-up phrase written for this project, solved like any score.' : '', typeof m.notes === 'string' ? m.notes : '', clip.kind === 'file' ? `Your file: ${m.file}` : '', m.credit ? `Source: ${m.credit}${m.licence && !String(m.credit).includes(m.licence) ? ` (${m.licence})` : ''}` : '', m.planner ? `Solver: ${m.planner}` : '', CREDIT].filter(Boolean), scale: I.scale, nF, nB, pass, nChecks: R.checks.length, tol: tolOf(M, 'L') === tolOf(M, 'R') ? `${tolOf(M, 'L')} mm` : `${tolOf(M, 'L')} / ${tolOf(M, 'R')} mm`, solve: M.handedness === 'left' ? 'left-handed' : 'right-handed', n: R.mist.length };
  }, [clip]);
  return (
    <Card className="gap-1.5 py-2.5">
      <Collapsible open={open} onOpenChange={(o) => setS(() => { S.panels.info = o; })}>
        <CardHeader>
          <CardTitle className="min-w-0 flex-1 truncate" data-testid="ititle">{body ? body.title : loadingTitle || (presets.length ? 'Pick a clip' : 'No clip yet')}</CardTitle>
          <CollapsibleTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={open ? 'Hide the clip details' : 'Show the clip details'}><ChevronDown className={cn('transition-transform', !open && '-rotate-90')} /></Button></CollapsibleTrigger>
        </CardHeader>
        <CollapsibleContent>
          {body && <CardContent className="grid gap-2 pt-1.5">
            <div className="grid gap-0.5 text-xs text-muted-foreground">{body.lines.map((x, i) => <div key={i}>{x}</div>)}</div>
            <div className="flex flex-wrap gap-1.5">
              <Chip k="length" v={`${clip.dur.toFixed(1)} s`} /><Chip k="bow events" v={body.nB} /><Chip k="finger events" v={body.nF} /><Chip k="solved for" v={body.solve} />
              <Chip k="mistakes" v={body.n} tone={body.n ? 'bad' : 'ok'} /><Chip k="checks passed" v={body.nChecks ? `${body.pass} / ${body.nChecks}` : null} tone={body.nChecks && body.pass < body.nChecks ? 'warn' : 'ok'} />
              <Chip k="cello" v={body.scale != null ? (body.scale === 1 ? 'full size' : `${body.scale} size`) : null} /><Chip k="miss limit" v={body.tol} />
            </div>
            <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span><i className="sw" style={{ background: HCOL.F }} />Finger hand ({side('F')}): stops the strings</span><span><i className="sw" style={{ background: HCOL.B }} />Bow hand ({side('B')})</span>
              <span><i className="sw" style={{ background: BAD }} />missed its target</span><span><i className="sw" style={{ background: '#ffcf4a' }} />bow meets string</span>
            </div>
          </CardContent>}
        </CollapsibleContent>
      </Collapsible>
    </Card>
  );
}

function ChecksCard() {
  const { clip, side } = useSides();
  const list = useMemo(() => (clip ? checksFor(clip.R) : []), [clip]);
  const np = list.filter((c) => c.pass).length;
  const fmt = (v: any) => (typeof v === 'number' ? +v.toFixed(2) : v ?? '');
  return (
    <Card className="gap-1.5 py-2.5" data-testid="checks">
      <CardHeader><CardTitle className="flex-1">Checks <span className="font-normal text-muted-foreground" data-testid="nchecks">{clip ? `(${np} of ${list.length} pass)` : ''}</span></CardTitle><span className="text-xs text-muted-foreground">both hands</span></CardHeader>
      <CardContent className="grid gap-0.5">
        {clip && !list.length && <div className="text-xs text-muted-foreground">This file carries no checks.</div>}
        {list.map((c) => (
          <div key={c.name} data-testid="check" data-pass={c.pass ? '1' : '0'} onClick={() => c.first != null && jumpFrame(c.first)} title={c.first != null ? 'Click: jump to the first frame it fails' : undefined}
            className={cn('grid grid-cols-[1.2em_minmax(0,1fr)_auto] items-baseline gap-x-1.5 rounded px-1 py-0.5 text-[12.5px]', c.first != null && !c.pass && 'cursor-pointer hover:bg-muted')}>
            {c.pass ? <Check className="size-3.5 translate-y-0.5 text-ok" aria-label="pass" /> : <XIcon className="size-3.5 translate-y-0.5 text-bad" aria-label="fail" />}
            <span className={cn('break-words', !c.pass && 'font-semibold')}>{c.name}{c.nframes ? <span className="font-normal text-muted-foreground"> · {c.nframes} frame{c.nframes > 1 ? 's' : ''}</span> : null}</span>
            <span className="flex items-center gap-1.5 tabular-nums text-muted-foreground">{c.value != null ? <span className={c.pass ? '' : 'text-bad'}>{fmt(c.value)}{c.limit != null ? ` / ${fmt(c.limit)}` : ''}</span> : null}
              <span className="rounded px-1 text-[10.5px] leading-4 font-semibold whitespace-nowrap" style={{ background: c.role === 'body' ? '#2a2c3b' : HCOL[c.role] + '33', color: c.role === 'body' ? '#8b8ea6' : HCOL[c.role] }}>{c.role === 'body' ? 'body' : `${c.role === 'B' ? 'bow' : 'finger'} · ${side(c.role)}`}</span></span>
          </div>))}
      </CardContent>
    </Card>
  );
}

const EXTK: Record<string, string> = { drift: 'drift', wrist: 'wrist', collision: 'collision' };
function TallyCard() {
  const { clip, side } = useSides(), T = usePlayer((v) => v.tally), tview = useS((s) => s.tview);
  const legend = useMemo(() => { const s = clip ? series(clip.R) : {}; return TYPES.filter(([k]) => s[k] && s[k].length).map(([k, l, c]) => ({ k, l, c, n: s[k].length })); }, [clip]);
  const cumRef = useCallback((el: HTMLDivElement | null) => { if (!el) attachCum(null, null); else attachCum(el.children[0] as HTMLCanvasElement, el.children[1] as HTMLCanvasElement); }, []);
  return (
    <Card className="gap-1.5 py-2.5" data-testid="tally">
      <Tabs value={tview} onValueChange={(v) => setS(() => { S.tview = v; })} className="gap-1.5">
        <CardHeader><CardTitle className="flex-1">Tally to the playhead</CardTitle>
          <TabsList aria-label="Tally view"><TabsTrigger value="cat">By category</TabsTrigger><TabsTrigger value="hand">Per hand</TabsTrigger></TabsList></CardHeader>
        <CardContent>
          {!clip ? null : T && <>
            <TabsContent value="cat">
              <table className="tally w-full border-collapse text-[12.5px] tabular-nums"><tbody>
                {pairs([...CATS.map((k) => [k, CAT_LABEL[k], T.c[k]] as [string, string, number]), ...EXT.map(([k, l]) => [k, l, T.ext[EXTK[k]]] as [string, string, number])]).map((row, i) => (
                  <tr key={i}>{row.map((c, j) => c ? [<td key={j + 'a'} className={c[2] ? '' : 'z'}><span className="sw" style={{ background: COL[c[0]] }} />{c[1]}</td>, <td key={j + 'b'} className={cn('n', !c[2] && 'z')}>{c[2]}</td>] : [<td key={j + 'a'} />, <td key={j + 'b'} />])}</tr>))}
                <tr className="sum"><td colSpan={3}>notes judged so far · played</td><td className="n">{T.notes} · {T.acc.toFixed(1)} %</td></tr>
              </tbody></table>
            </TabsContent>
            <TabsContent value="hand">
              <table className="tally w-full border-collapse text-[12.5px] tabular-nums"><tbody>
                <tr><th>hand</th><th>on target</th><th>off target</th><th>missed</th><th>wrong</th></tr>
                {(['B', 'F'] as const).map((h) => <tr key={h}><td><span className="sw" style={{ background: HCOL[h] }} />{h === 'B' ? 'bow' : 'finger'} ({side(h)})</td><td className="n">{T.lb[h][0]}</td><td className="n">{T.lb[h][1]}</td><td className="n">{T.lb[h][2]}</td><td className="n">{T.lb[h][3]}</td></tr>)}
              </tbody></table>
            </TabsContent>
          </>}
          <div className="cstack mt-2 h-[110px] overflow-hidden rounded" ref={cumRef}><canvas /><canvas /></div>
          <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">{legend.map((x) => <span key={x.k}><i className="sw" style={{ background: x.c }} />{x.l} {x.n}</span>)}</div>
        </CardContent>
      </Tabs>
    </Card>
  );
}
const pairs = <T,>(a: T[]) => { const o: (T | null)[][] = []; for (let i = 0; i < a.length; i += 2) o.push([a[i], a[i + 1] ?? null]); return o; };

const MF: [keyof typeof S.mf, string, string?][] = [['col', 'collisions'], ['ext', 'bow drift / wrist clamp'], ['good', 'good (inside the tolerance)', 'List every judged event, not only the mistakes']];
function Mistakes({ phone = false }: { phone?: boolean }) {
  const clip = usePlayer((v) => v.clip), hl = usePlayer((v) => v.hl), mf = useS((s) => s.mf), mfKey = useS((s) => Object.values(s.mf).join());
  const shown = useMemo(() => (clip ? listFor(clip.R, S.mf) : []), [clip, mfKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const nBad = shown.filter((m: any) => m.ok === false).length;
  useLayoutEffect(() => { remarkPast(); if (hl != null) document.querySelector(`[data-testid=mist-list] [data-i="${hl}"]`)?.scrollIntoView({ block: 'nearest' }); }, [shown, hl]);
  const listRef = useCallback((el: HTMLDivElement | null) => bindReadout('mlist', el), []);
  return (
    <Card className={cn('min-h-0 gap-1.5 py-2.5', !phone && 'flex-1')}>
      <CardHeader><CardTitle>Mistakes <span className="font-normal text-muted-foreground" data-testid="nmist">{clip ? `(${nBad})` : ''}</span></CardTitle><span className="ml-auto text-xs text-muted-foreground">click: jump there at ¼×</span></CardHeader>
      <CardContent className="grid gap-1.5">
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
          {MF.map(([k, l, t]) => <label key={k} className="flex items-center gap-1.5" title={t}><Checkbox checked={mf[k]} onCheckedChange={(c) => setS(() => { S.mf[k] = c === true; })} data-testid={`mf-${k}`} />{l}</label>)}
        </div>
        <Tip label="Loop 1 s before to 1 s after the selected mistake"><Button variant="outline" size="sm" className="justify-self-start" disabled={hl == null} onClick={loopMistake} data-testid="mloop"><Repeat />Loop ±1 s around the selected mistake</Button></Tip>
      </CardContent>
      <ScrollArea className={cn('min-h-0', phone ? 'h-72' : 'flex-1')} data-testid="mist-list">
        <div ref={listRef} role="list" className="px-2">
          {clip && !shown.length && <div className="px-1 py-2 text-xs text-muted-foreground">{clip.R.ev.length ? 'No mistakes under these filters.' : 'This file carries no events.'}</div>}
          {shown.map((m: any) => <MistRow key={m.i} m={m} cur={hl === m.i} grid={clip.grid} />)}
        </div>
      </ScrollArea>
    </Card>
  );
}
// memoised rows: a selection re-renders two of them; the "past" marks are a data attribute the engine sets (no render)
const MistRow = memo(function MistRow({ m, cur, grid }: { m: any; cur: boolean; grid: any }) {
  return (
    <div role="listitem" tabIndex={0} data-i={m.i} data-t={m.t} data-role={m.hand} data-cur={cur || undefined} onClick={() => jumpTo(m)} onKeyDown={(e) => { if (e.key === 'Enter') jumpTo(m); }}
      className="mi grid cursor-pointer grid-cols-[3.6em_2.6em_minmax(0,1fr)] gap-x-1.5 border-b border-[#1f2130] px-1 py-1 text-[12.5px] tabular-nums outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/60">
      <span>{m.t.toFixed(2)}</span><span className="text-muted-foreground">{barBeat(grid, m.t)}</span>
      <span className="truncate"><span className="sw" style={{ background: m.col }} /><span className="font-semibold tracking-wide" style={{ color: m.col }}>{m.cat}</span> {m.piece}</span>
      {m.reason && <span className="col-start-3 text-[11.5px] break-words text-muted-foreground">{m.reason}</span>}
    </div>
  );
});
