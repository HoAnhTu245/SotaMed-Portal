import { copyFileSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";

const root = resolve(import.meta.dirname, "..");
const targetDir = join(root, "public", "tesseract");

mkdirSync(targetDir, { recursive: true });

function copyIfExists(src, destName) {
  if (existsSync(src)) {
    copyFileSync(src, join(targetDir, destName));
  }
}

// 1. Copy Tesseract.js worker & WASM core from node_modules
const tesseractDist = join(root, "node_modules", "tesseract.js", "dist");
copyIfExists(join(tesseractDist, "worker.min.js"), "worker.min.js");

const coreDir = join(root, "node_modules", "tesseract.js-core");
if (existsSync(coreDir)) {
  for (const file of readdirSync(coreDir)) {
    if (file.endsWith(".wasm.js") || file.endsWith(".wasm")) {
      copyIfExists(join(coreDir, file), file);
    }
  }
}

// 2. Copy Vietnamese traineddata from @tesseract.js-data/vie
const vieDir = join(root, "node_modules", "@tesseract.js-data", "vie", "4.0.0_best_int");
const vieFallbackDir = join(root, "node_modules", "@tesseract.js-data", "vie");
for (const dir of [vieDir, vieFallbackDir]) {
  if (existsSync(dir)) {
    for (const file of readdirSync(dir)) {
      if (file.includes("vie.traineddata")) {
        copyIfExists(join(dir, file), file);
      }
    }
  }
}

console.log("[SotaMed] Tesseract offline assets synced to public/tesseract/");
