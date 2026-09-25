import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // 固定端口，且不许自动换。
    // 为什么不许换？—— 因为启动脚本和文档都写着 5173，
    // 如果 vite 悄悄换到 5175，用户按说明打开 5173 会看到别的东西或打不开，
    // 而且完全不知道发生了什么。宁可明确报错。
    port: 5173,
    strictPort: true,
    proxy: {
      // 把 /api 开头的请求转发给后端，避免跨域
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
})
