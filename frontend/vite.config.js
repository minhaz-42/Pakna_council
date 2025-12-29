import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  define: {
    "import.meta.env.VITE_API_BASE": JSON.stringify("http://localhost:8000"),
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/proposals": "http://localhost:8000",
      "/cycles": "http://localhost:8000",
    },
  },
});
