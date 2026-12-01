# strings-midi2motion web

The page: a React + three.js app that plays a `cello.motion/1` file in 3D with sound. The built page is checked in (`dist/`), so `strings-midi2motion serve` needs no Node.

```bash
npm ci
npm run dev        # http://127.0.0.1:8827/ (serves public/ too)
npm run build      # tsc, then vite build into dist/
```

- `public/presets/` the bundled clips and `manifest.json`; `public/sounds/` the cut sample libraries (see `../docs/sounds.md`); `public/assets/android_base.glb` the android model.
- `public/` is not copied into `dist/`: `strings-midi2motion serve` mounts it beside `dist/`.
- Query: `?manifest=`, `?glb=`, `?sounds=` point the page at other data; `?capture=1` makes the canvas fill the window and exposes `window.__capture` (`ready()`, `at(t)`, `cam(name)`, `view(v)`, `raw(pos, tgt)`, `twist(on)`) for stills and the preview video. `?twist=0` shows the android's original forearm skin.
- Drop a `.motion.json` anywhere on the page to play it, or a `.mid` to draw its notes behind the piano roll.
