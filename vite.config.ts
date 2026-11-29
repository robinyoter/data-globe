import { defineConfig } from 'vite';

export default defineConfig({
  // Relative asset paths, so the build works from any folder (e.g. GitHub Pages' /data-globe/).
  base: './',
  build: {
    // MapLibre alone is ~1 MB minified (~300 KB gzip); that's expected.
    chunkSizeWarningLimit: 1500,
  },
});
