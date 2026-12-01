import { useSyncExternalStore } from 'react';
import { viewStore, type View } from '@/engine/player';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { cn } from '@/lib/utils';
import { S, useS } from '@/engine/state';
import { setS } from '@/engine/player';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { isMirrored, sideOf } from '@/engine/review';

export function usePlayer<T>(sel: (v: View) => T): T { return useSyncExternalStore(viewStore.subscribe, () => sel(viewStore.get())); }

const phoneQ = typeof matchMedia === 'function' ? matchMedia('(max-width: 760px)') : null;
const subPhone = (f: () => void) => { phoneQ?.addEventListener('change', f); return () => phoneQ?.removeEventListener('change', f); };
export function useIsPhone() { return useSyncExternalStore(subPhone, () => !!phoneQ?.matches); }

// a shadcn Select over [value, label] pairs; '' (the "any" option) is carried as a sentinel since Radix items cannot hold ''
const ANY = '__any';
export function Pick({ value, onChange, items, label, testid, className, size = 'sm' }: { value: string; onChange: (v: string) => void; items: [string, string][]; label: string; testid?: string; className?: string; size?: 'sm' | 'default' }) {
  return (
    <Select value={value === '' ? ANY : value} onValueChange={(v) => onChange(v === ANY ? '' : v)}>
      <SelectTrigger size={size} aria-label={label} data-testid={testid} className={cn('w-full min-w-0', className)}><SelectValue /></SelectTrigger>
      <SelectContent>{items.map(([v, l]) => <SelectItem key={v || ANY} value={v === '' ? ANY : v}>{l}</SelectItem>)}</SelectContent>
    </Select>
  );
}

export function Chip({ k, v, tone }: { k: string; v: React.ReactNode; tone?: 'ok' | 'warn' | 'bad' | '' }) {
  if (v == null || v === '') return null;
  return <span className="rounded-full border border-border bg-muted px-2.5 py-0.5 text-xs tabular-nums">{k} <b className={cn('font-semibold', tone === 'ok' && 'text-ok', tone === 'warn' && 'text-warn', tone === 'bad' && 'text-bad')}>{v}</b></span>;
}

// The player's handedness (key H). Right-handed = the bow in the right hand (the standard). A file declares its own `handedness`; when this switch
// differs from it the whole scene is a mirrored preview, not a solve. The lanes and lists always show both hands together.
export function HandedSwitch({ className }: { className?: string }) {
  const handed = useS((s) => s.handed);
  return (
    <ToggleGroup type="single" variant="outline" size="sm" aria-label="Handedness" value={handed} onValueChange={(v) => v && setS(() => { S.handed = v; })} data-testid="handed" className={className}>
      <ToggleGroupItem value="right" data-v="right" className="min-w-0 px-2" title="Bow in the right hand (the standard). H switches.">Right-handed</ToggleGroupItem>
      <ToggleGroupItem value="left" data-v="left" className="min-w-0 px-2" title="Bow in the left hand. H switches.">Left-handed</ToggleGroupItem>
    </ToggleGroup>
  );
}
// the clip on stage shown mirrored? (the switch differs from the file's handedness) and which side each role's hand is on in what is shown
export function useSides() {
  const clip = usePlayer((v) => v.clip), handed = useS((s) => s.handed);
  const mirrored = !!clip && isMirrored(clip.M, handed);
  return { clip, mirrored, handed, side: (role: string) => (clip ? sideOf(clip.M, role, mirrored) : role === 'B' ? (handed === 'right' ? 'right' : 'left') : (handed === 'right' ? 'left' : 'right')) };
}
