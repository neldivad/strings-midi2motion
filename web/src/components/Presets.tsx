import { useEffect, useMemo, useRef } from 'react';
import { SlidersHorizontal, X } from 'lucide-react';
import { S, save, useS } from '@/engine/state';
import { setS, loadPreset, visiblePresets, type Preset } from '@/engine/player';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Pick, usePlayer } from './common';
import { articOf } from '@/engine/lanes';
import { cn } from '@/lib/utils';

const uniq = (a: any[]) => [...new Set(a.filter((x) => x != null && x !== ''))].sort() as string[];

export function PresetPanel({ phone = false }: { phone?: boolean }) {
  const presets = usePlayer((v) => v.presets), man = usePlayer((v) => v.man), manSrc = usePlayer((v) => v.manSrc);
  const f = useS((s) => s.f), clip = useS((s) => s.clip), open = useS((s) => s.panels.filters);
  const vis = useMemo(() => visiblePresets(presets), [presets, f]); // eslint-disable-line react-hooks/exhaustive-deps
  const kinds = useMemo(() => uniq(presets.map((p) => p.kind)).map((s) => [s, s] as [string, string]), [presets]);
  const anyF = Object.values(f).some(Boolean);
  const setF = (k: keyof typeof S.f, v: string) => setS(() => { S.f[k] = v; });
  const vp = useRef<HTMLDivElement>(null);
  useEffect(() => { if (presets.length && vp.current) vp.current.scrollTop = S.scroll || 0; }, [presets.length]);
  const listRef = useRef<HTMLDivElement>(null);
  const onKey = (e: React.KeyboardEvent, p: Preset) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); loadPreset(p); }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); const i = vis.indexOf(p) + (e.key === 'ArrowDown' ? 1 : -1); const n = vis[i];
      if (n) { (listRef.current?.querySelector(`[data-id="${CSS.escape(n.id)}"]`) as HTMLElement | null)?.focus(); loadPreset(n); } }
  };
  return (
    <aside className="flex h-full min-h-0 flex-col bg-card" aria-label="Clips">
      <Collapsible open={open} onOpenChange={(o) => setS(() => { S.panels.filters = o; })}>
        <div className="flex items-center gap-2 px-3 pt-3 pb-1.5">
          <h2 className="text-sm font-semibold">Clips</h2>
          <span className="text-xs text-muted-foreground tabular-nums">{presets.length ? (vis.length === presets.length ? presets.length : `${vis.length} of ${presets.length}`) : ''}</span>
          <CollapsibleTrigger asChild><Button variant="ghost" size="sm" className="ml-auto text-muted-foreground" aria-label="Show or hide the filters"><SlidersHorizontal />Filters</Button></CollapsibleTrigger>
        </div>
        <CollapsibleContent className="grid gap-1.5 border-b px-3 pb-2.5">
          <Input type="search" data-testid="f-q" placeholder="Search title, test, notes…" autoComplete="off" aria-label="Search clips" value={f.q} onChange={(e) => setF('q', e.target.value.trimStart())} />
          <div className="flex items-center gap-1.5">
            <Pick label="Kind" testid="f-kind" value={f.kind} onChange={(v) => setF('kind', v)} items={[['', 'Any kind'], ...kinds]} className="flex-1" />
            {anyF && <Button variant="ghost" size="sm" data-testid="f-clear" onClick={() => setS(() => { for (const k of Object.keys(S.f)) (S.f as any)[k] = ''; })}><X />Clear</Button>}
          </div>
        </CollapsibleContent>
      </Collapsible>
      <ScrollArea data-testid="preset-list" className={cn('min-h-0 flex-1', phone && 'max-h-80')} viewportRef={vp}
        viewportProps={{ onScroll: (e) => { S.scroll = Math.round((e.target as HTMLElement).scrollTop); save(); } }}>
        <div ref={listRef} role="listbox" aria-label="Clips" className="grid gap-0.5 p-1.5">
          {!presets.length && <div className="p-2 text-sm text-muted-foreground">{man === false ? 'No clips found (presets/manifest.json is missing). Drop a .motion.json to play one.' : 'Loading clips…'}</div>}
          {!!presets.length && !vis.length && <div className="p-2 text-sm text-muted-foreground">No clip matches these filters.</div>}
          {vis.map((p) => <PresetRow key={p.id} p={p} on={p.id === clip} onKey={onKey} />)}
        </div>
      </ScrollArea>
      <div className="m-2 rounded-md border border-dashed p-2.5 text-xs text-muted-foreground">
        <b className="text-foreground">Your own file</b>
        <p className="mt-1">Drop a <code>.motion.json</code> (<code>cello.motion/1</code>) here to play it.</p>
        {manSrc && <p className="mt-1 break-all" data-testid="man-src">Clip list: <code>{manSrc}</code></p>}
      </div>
    </aside>
  );
}

function PresetRow({ p, on, onKey }: { p: Preset; on: boolean; onKey: (e: React.KeyboardEvent, p: Preset) => void }) {
  return (
    <div role="option" tabIndex={0} aria-selected={on} data-id={p.id} onClick={() => loadPreset(p)} onKeyDown={(e) => onKey(e, p)}
      className={cn('grid cursor-pointer gap-y-0.5 rounded-md border border-transparent px-2.5 py-2 outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring/60', on && 'border-[#34406a] bg-accent')}>
      <span className="truncate font-semibold">{p.title || p.id}</span>
      <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
        {p.kind && <Badge variant="secondary" className="bg-[#2b2347] text-[10px] tracking-wide text-[#b8a6ff] uppercase">{p.kind}</Badge>}
        {p.synthetic && <Badge variant="secondary" className="bg-[#3a2d18] text-[10px] tracking-wide text-[#f2c07a] uppercase">made-up phrase</Badge>}
      </span>
      {p.artic && <span className="flex min-w-0 flex-wrap items-center gap-1 text-[10px]" data-testid="artic">{Object.entries(p.artic).map(([a, n]) => <span key={a} className="rounded px-1 py-px font-medium text-[#0d0f18]" style={{ background: (articOf(a) || { c: '#999' }).c }}>{(articOf(a) || { name: a }).name} {n}</span>)}{!!p.vibrato && <span className="rounded border px-1 py-px text-muted-foreground">vibrato {p.vibrato}</span>}</span>}
      {p.notes && <span className="line-clamp-2 text-xs text-muted-foreground">{p.notes}</span>}
    </div>
  );
}
