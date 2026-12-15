import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
  build: {
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        // Vite 8 (Rolldown) 用 advancedChunks 取代对象式 manualChunks
        advancedChunks: {
          groups: [
            { name: 'echarts', test: /node_modules[\\/]+echarts/ },
            { name: 'antd', test: /node_modules[\\/]+(antd|@ant-design|rc-[a-z-]+)/ },
            { name: 'vendor', test: /node_modules[\\/]+(react|react-dom|scheduler|@tanstack|dayjs)/ },
          ],
        },
      },
    },
  },
})
