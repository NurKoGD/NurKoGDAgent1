import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      // 把 /api 开头的请求转发给后端，避免跨域问题
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
})
