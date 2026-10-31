import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// Vite 配置
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      // 路径别名：@ 指向 src 目录，import 时可以写 @/components/...
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 5173,
    open: true,  // 启动时自动打开浏览器
    proxy: {
      // 开发环境代理：前端请求 /api 时转发到后端 FastAPI
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      }
    }
  }
})
