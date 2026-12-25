import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ command }) => ({
  plugins: [react()],
  base: './',
  // public/ may hold a real recap while developing. It must never reach the checked-in page.
  publicDir: command === 'build' ? false : 'public',
  // Checked in beside the app, so the skill works without Node.
  // Minifying drops the licenses of the libraries inside, so they are written beside it.
  build: { outDir: '../page', emptyOutDir: true, license: { fileName: 'THIRD-PARTY-LICENSES.md' } },
}));
