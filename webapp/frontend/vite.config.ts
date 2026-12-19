// Vite config for the web UI (spec §13.1). `npm run dev` serves on 5173 and proxies /api to
// the backend (`cad serve`, port 8765); `npm run build` writes dist/, which `cad serve` serves.
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.CAD_BACKEND_URL ?? "http://localhost:8765";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": new URL("./src", import.meta.url).pathname } },
  server: {
    port: 5173,
    host: "0.0.0.0",
    strictPort: true,
    // The backend refuses foreign Host/Origin headers (D-039); the proxy rewrites them.
    proxy: { "/api": { target: backend, changeOrigin: true } },
  },
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 3000 },
});
