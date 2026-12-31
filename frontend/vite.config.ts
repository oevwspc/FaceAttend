import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Geliştirmede /api istekleri (WebSocket dahil) FastAPI sunucusuna yönlendirilir; böylece CORS gerekmez.
// API adresi tek yerden belirlenir:
//   - VITE_API_PROXY (ortam değişkeni veya frontend/.env.local) verilirse o kullanılır,
//   - `--mode demo` (npm run dev:demo) ise demo API'si: http://127.0.0.1:8001,
//   - aksi hâlde geliştirme API'si: http://localhost:8000.
// Demo API'si yalnızca 127.0.0.1'i dinler; Windows'ta "localhost" önce ::1'e çözülebildiği için IPv4 adresi yazılır.
const TARGETS: Record<string, string> = {
  demo: "http://127.0.0.1:8001",
  development: "http://localhost:8000",
};

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = env.VITE_API_PROXY || TARGETS[mode] || TARGETS.development;
  const proxy = { "/api": { target: apiTarget, changeOrigin: true, ws: true } };
  return {
    plugins: [react()],
    server: { port: 5173, strictPort: true, proxy },
    preview: { port: 4173, proxy },
  };
});
