import react, { reactCompilerPreset } from '@vitejs/plugin-react'
import babel from '@rolldown/plugin-babel'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // dev: /api and /admin go to Django, so the browser sees one origin (same as production behind a reverse proxy)
  const backend = env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000'

  return {
    server: {
      port: Number(env.PORT) || 1212,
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
