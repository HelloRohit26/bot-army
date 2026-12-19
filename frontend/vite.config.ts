import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run dev` talks to the backend started with `python -m botarmy serve`.
const backend = 'http://127.0.0.1:8800'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': backend, '/artifacts': backend, '/ws': { target: backend, ws: true } },
  },
  build: { chunkSizeWarningLimit: 900 },
})
