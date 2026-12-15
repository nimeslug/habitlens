/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Geliştirmede /api ile başlayan istekleri FastAPI'ye ilet:
    // /api/months -> http://127.0.0.1:8000/months
    // Tarayıcı her şeyi aynı adresten aldığı için CORS ayarı gerekmiyor.
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
  },
})
