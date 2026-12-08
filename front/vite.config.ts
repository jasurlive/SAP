import react, { reactCompilerPreset } from '@vitejs/plugin-react'
import babel from '@rolldown/plugin-babel'
import { defineConfig, loadEnv } from 'vite'
import { fileURLToPath } from 'node:url'

// ports come from back/.env
const { BACKEND_PORT, FRONTEND_PORT } = loadEnv('', fileURLToPath(new URL('../back', import.meta.url)), ['BACKEND_PORT', 'FRONTEND_PORT'])

// https://vite.dev/config/
export default defineConfig(() => {
  // dev: /api and /admin go to Django, so the browser sees one origin (same as production behind a reverse proxy)
  const backend = `http://127.0.0.1:${BACKEND_PORT}`

  return {
    server: {
      port: Number(FRONTEND_PORT) || undefined,
      strictPort: true,
      open: true,
      proxy: {
        '/api': backend,
        '/admin': backend,
        '/static': backend,
      },
    },
    build: {
      sourcemap: false,
      chunkSizeWarningLimit: 800,
    },
    plugins: [react(), babel({ presets: [reactCompilerPreset()] })],
  }
})
