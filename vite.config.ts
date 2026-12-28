import { defineConfig } from 'vitest/config';
export default defineConfig({root: 'frontend', server: {proxy: {'/api': {target: 'http://127.0.0.1:8000', rewrite: path => path.replace(/^\/api/, '')}}}, test: {environment: 'jsdom'}});
