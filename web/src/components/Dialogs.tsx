import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';

const KEYS: [string, string][] = [['Space', 'play / pause'], ['← / →', 'one frame back / on'], ['H', 'handedness: right-handed / left-handed'], ['L', 'loop on / off'], ['P', 'the perf HUD (or ?perf in the URL)'], ['Tab', 'move between controls; Enter or Space presses one']];
export function HelpDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader><DialogTitle>How this page works</DialogTitle>
          <DialogDescription>A 3D cellist plays a solved cello motion file. Nothing plays until you press play.</DialogDescription></DialogHeader>
        <div className="grid gap-3 text-sm">
          <ul className="ml-4 grid list-disc gap-1 text-muted-foreground">
            <li><b className="text-foreground">Player: Right-handed | Left-handed</b>: right-handed = the bow in the right hand (the standard). A file says whose solve it is (<code>handedness</code>); if the switch differs, the whole scene is shown <b className="text-foreground">mirrored</b>, labelled as a preview, not a solve. The finger hand (pink) stops the strings, the bow hand (blue) bows; both always show together, so you see them play the same notes.</li>
            <li><b className="text-foreground">Events | Piano roll | Layered</b> (bottom panel; the 3D view is always shown): the event lanes, the notes by pitch, or the notes dimmed behind the lanes, all on one time axis with the same zoom and playhead. Roll bars are coloured by string, carry the finger and the bow direction, and get a red outline when an event under them missed (click one to select it in the Mistakes list). Drop a <code>.mid</code> to draw its notes behind as thin outlines (amber dashed = a source note nobody played); it is read in this tab only and never uploaded or saved. With a source .mid (or a tempo in the file) the ruler counts bars.</li>
            <li><b className="text-foreground">Stage</b>: the cello (semi-transparent body, neck, four strings C G D A, endpin), the bow (hair and stick) and the point where it meets the string. Solid dots are fingertips, open dots their targets; a red line joins a tip to its target when it misses by more than the tolerance (6 mm unless the file says).</li>
            <li><b className="text-foreground">Clips</b>: pick one on the left; hand, filters, camera, speed, loop and sizes stay as you set them.</li>
            <li><b className="text-foreground">Checks</b>: the file's pass / fail list, each check tagged with its hand (bow or finger) and side. Click a failing check to jump to its first frame, when the file names it.</li>
            <li><b className="text-foreground">Mistakes</b>: every event outside its tolerance; click one to jump there at ¼×.</li>
            <li>The state lives in the URL (shareable) and this browser; drag the panel edges to resize, double-click an edge to reset it. Sound is off until you turn it on.</li>
          </ul>
          <table className="text-sm"><tbody>{KEYS.map(([k, v]) => <tr key={k}><td className="py-0.5 pr-4"><kbd className="rounded border bg-muted px-1.5 py-px font-mono text-xs">{k}</kbd></td><td className="text-muted-foreground">{v}</td></tr>)}</tbody></table>
        </div>
      </DialogContent>
    </Dialog>
  );
}
