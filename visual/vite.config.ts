import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// O layout e a vitrine vêm de warehouses/ (fora desta pasta): o servidor de desenvolvimento precisa poder lê-los.
const raiz = fileURLToPath(new URL("../", import.meta.url));

export default defineConfig({
  base: "./",
  server: { fs: { allow: [raiz] } },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 1000 },
});
