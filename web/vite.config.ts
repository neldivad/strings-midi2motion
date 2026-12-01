import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { fileURLToPath } from 'node:url';

// base './': every path stays relative. public/ (the presets, the samples, the android GLB) is NOT copied into dist/ (copyPublicDir off):
// `strings-midi2motion serve` mounts web/public beside web/dist, and `npm run dev` serves it too. On Vercel (VERCEL=1 at build)
// it IS copied, so the deployed dist/ carries the data; .gitignore keeps those copies out of git.
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: { outDir: 'dist', copyPublicDir: !!process.env.VERCEL, assetsDir: 'app', emptyOutDir: true, chunkSizeWarningLimit: 900,
    rollupOptions: { output: { manualChunks: { three: ['three'], react: ['react', 'react-dom'] } } } },
  server: { host: '127.0.0.1', port: 8827 },
  preview: { host: '127.0.0.1', port: 8827 },
});
