import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const stripEChartsZhLocale: Plugin = {
  name: "strip-echarts-zh-locale",
  enforce: "pre",
  transform(code, id) {
    const file = id.replace(/\\/g, "/");
    if (file.endsWith("/echarts/lib/i18n/langZH.js")) {
      return { code: "export { default } from './langEN.js';", map: null };
    }
    const cjkWidthProbe = String.fromCharCode(0x56fd);
    const fullWidthProbe = String.fromCharCode(0xff2d);
    if (file.includes("/zrender/lib/") && code.includes(cjkWidthProbe)) {
      return { code: code.replaceAll(cjkWidthProbe, fullWidthProbe), map: null };
    }
    return null;
  },
};

export default defineConfig({
  plugins: [stripEChartsZhLocale, react()],
  build: {
    outDir: "../src/minion_xray/static",
    emptyOutDir: true,
    chunkSizeWarningLimit: 800,
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom"],
          echarts: ["echarts"],
          icons: ["lucide-react"],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8787",
        changeOrigin: true,
      },
      "/ws": {
        target: "ws://127.0.0.1:8787",
        ws: true,
      },
    },
  },
});
