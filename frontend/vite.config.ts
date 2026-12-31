import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, send API calls to the FastAPI backend on port 8000.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/auth": "http://localhost:8000",
      "/events": "http://localhost:8000",
      "/alerts": "http://localhost:8000",
      "/stats": "http://localhost:8000",
      "/health": "http://localhost:8000",
    },
  },
});
