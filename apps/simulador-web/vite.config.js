import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": process.env.SIMULADOR_API || "http://127.0.0.1:8010",
    },
  },
  build: {
    rollupOptions: {
      output: { manualChunks: { escena: ["three"] } },
    },
    chunkSizeWarningLimit: 600,
  },
});
