import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev-mode proxy to the FastAPI backend. The production build is served by
// FastAPI itself, so everything is same-origin there.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    proxy: {
      "/api": "http://localhost:8000",
      "/photos": "http://localhost:8000",
    },
  },
});
