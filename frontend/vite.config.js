import { defineConfig } from 'vite';

const api = process.env.SAFETRAJ_API_ORIGIN || 'http://127.0.0.1:8000';

export default defineConfig({
  server: { host: '127.0.0.1', proxy: { '/api': api, '/media': api } },
});
