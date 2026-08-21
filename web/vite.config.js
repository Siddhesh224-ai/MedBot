import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    allowedHosts: [
      'book-limelight-scooter.ngrok-free.dev',
    ],
    proxy: {
      // Everything under /api goes to the Python server. Same-origin in the
      // browser, so no CORS and no API base URL to configure anywhere.
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
