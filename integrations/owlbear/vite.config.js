import { defineConfig } from "vite";

export default defineConfig({
  optimizeDeps: {
    noDiscovery: true,
    include: [],
  },
  server: {
    headers: { "Cache-Control": "no-store" },
    cors: {
      origin: ["https://www.owlbear.rodeo", "https://owlbear.rodeo"],
    },
  },
});
