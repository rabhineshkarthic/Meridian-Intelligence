import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
  server: {
    port: 5173,
    open: false,
    // The FastAPI backend holds the Anthropic key; the browser only ever talks to /api.
    proxy: { '/api': { target: process.env.MERIDIAN_API_URL ?? 'http://127.0.0.1:8000', changeOrigin: true } },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          react: ['react', 'react-dom', 'react-router-dom'],
          charts: ['recharts'],
          ui: ['@radix-ui/react-tooltip', '@radix-ui/react-dropdown-menu', '@radix-ui/react-dialog', 'lucide-react'],
        },
      },
    },
  },
})
