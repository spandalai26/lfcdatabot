import { defineConfig } from 'vite';

export default defineConfig({
  // Relative base ensures seamless deployment to GitHub Pages subpaths or custom domains
  base: './',
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    sourcemap: false,
  },
  server: {
    port: 5173,
    open: false,
  },
});
