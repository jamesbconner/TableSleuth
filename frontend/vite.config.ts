import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

const root = path.resolve(import.meta.dirname, '..')

export default defineConfig(({ mode }) => {
  // nginx adds the API key in production, and this development server does the same.
  const key = loadEnv(mode, root, 'TABLESLEUTH_').TABLESLEUTH_API_KEY
  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': path.resolve(import.meta.dirname, 'src') },
    },
    server: {
      // Vite's default, 5173, is Jidou's development port.
      port: 5174,
      strictPort: true,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8193',
          ws: true,
          headers: key ? { 'X-API-Key': key } : {},
        },
      },
    },
  }
})
