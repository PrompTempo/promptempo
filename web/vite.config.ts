import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";

// Module scripts and `crossorigin` break under file:// in Chromium (opaque origin), so the built
// page loads one classic deferred IIFE script instead. The data marker must stay before it.
function classicScript(): Plugin {
  return {
    name: "pt-classic-script",
    apply: "build",
    enforce: "post",
    transformIndexHtml(html) {
      const out = html
        .replace(/<script type="module" crossorigin src="([^"]+)"><\/script>/g, '<script defer src="$1"></script>')
        .replace(/(<link rel="stylesheet") crossorigin( href="[^"]+")/g, "$1$2");
      if (!out.includes("<!--PT_DATA-->")) throw new Error("index.html lost the <!--PT_DATA--> marker");
      if (out.indexOf("<!--PT_DATA-->") > out.indexOf('src="./assets/app.js"')) throw new Error("PT_DATA marker must come before the app script");
      return out;
    },
  };
}

// One JS + one CSS file, relative paths: the build works from file:// (static export)
// and from the local `pt ui` server. The Python package serves/exports src/promptempo/web.
export default defineConfig({
  base: "./",
  server: { fs: { allow: [".."] } }, // icons.json lives in src/promptempo/data
  plugins: [react(), classicScript()],
  build: {
    outDir: "../src/promptempo/web",
    emptyOutDir: true,
    cssCodeSplit: false,
    assetsInlineLimit: 0,
    modulePreload: false,
    target: "es2020",
    rollupOptions: {
      output: {
        format: "iife",
        inlineDynamicImports: true,
        entryFileNames: "assets/app.js",
        assetFileNames: "assets/app[extname]",
      },
    },
  },
});
