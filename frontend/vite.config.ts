import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Geliştirmede /api istekleri (WebSocket dahil) FastAPI sunucusuna yönlendirilir; böylece CORS gerekmez.
const apiTarget = process.env.VITE_API_PROXY ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: apiTarget, changeOrigin: true, ws: true } },
  },
  preview: {
    port: 4173,
    proxy: { "/api": { target: apiTarget, changeOrigin: true, ws: true } },
  },
});
