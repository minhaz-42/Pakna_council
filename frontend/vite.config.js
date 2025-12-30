import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/proposals": "http://localhost:8000",
      "/cycles": "http://localhost:8000",
    },
  },
});
