import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

// Point the dev proxy at the backend you are running.  Set VITE_DEV_API to
// use a natively started backend instead of the Docker one.
const apiTarget = process.env.VITE_DEV_API || "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true,
      },
      "/media": {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
});
