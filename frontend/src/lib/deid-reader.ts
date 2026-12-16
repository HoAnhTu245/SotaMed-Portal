/** Browser-side Tesseract.js reader using offline assets in /tesseract/. */

import { findIdentityRegions, type DetectedIdentityResult, type OcrTextLine } from "./deid-image";

const LOAD_TIMEOUT_MS = 60_000;
const READ_TIMEOUT_MS = 30_000;

function withTimeout<T>(promise: Promise<T>, ms: number, timeoutMessage: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(timeoutMessage)), ms);
    promise.then(
      (val) => {
        clearTimeout(timer);
        resolve(val);
      },
      (err) => {
        clearTimeout(timer);
        reject(err);
      },
    );
  });
}

function upscaleForOcr(canvas: HTMLCanvasElement): HTMLCanvasElement {
  const shortSide = Math.min(canvas.width, canvas.height);
  if (shortSide >= 720 || shortSide <= 0) {
    return canvas;
  }
  const scale = Math.min(3, 1200 / shortSide);
  const scaled = document.createElement("canvas");
  scaled.width = Math.round(canvas.width * scale);
  scaled.height = Math.round(canvas.height * scale);
  const ctx = scaled.getContext("2d");
  if (ctx) {
    ctx.drawImage(canvas, 0, 0, scaled.width, scaled.height);
  }
  return scaled;
}

export async function readPage(canvas: HTMLCanvasElement): Promise<DetectedIdentityResult> {
  const ocrCanvas = upscaleForOcr(canvas);
  const scaleX = canvas.width / ocrCanvas.width;
  const scaleY = canvas.height / ocrCanvas.height;

  const tesseract = await import("tesseract.js");
  const worker = await withTimeout(
    tesseract.createWorker("vie", tesseract.OEM.LSTM_ONLY, {
      workerPath: "/tesseract/worker.min.js",
      corePath: "/tesseract/tesseract-core.wasm.js",
      langPath: "/tesseract",
      gzip: true,
    }),
    LOAD_TIMEOUT_MS,
    "Hết thời gian tải bộ nhận dạng ngoại tuyến.",
  );

  try {
    const result = await withTimeout(
      worker.recognize(ocrCanvas, { rotateAuto: true }),
      READ_TIMEOUT_MS,
      "Hết thời gian quét thông tin định danh trên ảnh.",
    );

    const blocks = result.data.blocks ?? [];
    const lines: OcrTextLine[] = [];
    for (const block of blocks) {
      for (const para of block.paragraphs ?? []) {
        for (const line of para.lines ?? []) {
          if (!line.text?.trim()) {
            continue;
          }
          lines.push({
            text: line.text,
            bbox: {
              x0: line.bbox.x0 * scaleX,
              y0: line.bbox.y0 * scaleY,
              x1: line.bbox.x1 * scaleX,
              y1: line.bbox.y1 * scaleY,
            },
          });
        }
      }
    }

    return findIdentityRegions(lines, canvas.width, canvas.height);
  } finally {
    await worker.terminate();
  }
}
