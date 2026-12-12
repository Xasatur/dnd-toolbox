import { defineConfig } from "vite";

export default defineConfig({
  publicDir: false,
  // Immer references this Node global unless the production environment is inlined.
  define: {
    "process.env.NODE_ENV": JSON.stringify("production"),
  },
  build: {
    lib: {
      entry: "src/main.js",
      name: "ToolboxOwlbear",
      formats: ["iife"],
      fileName: () => "app.js",
    },
    outDir: "public/generated",
    emptyOutDir: true,
  },
});
