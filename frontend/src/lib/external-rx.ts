/** Browser canvas preparation, grayscale sharpness probe, and black-box JPEG burn-in. */

import type { BoxRect } from "./deid-image";
import {
  assessImageSharpness,
  computeLaplacianVariance,
  computeProbeDimensions,
  fitCanvasDimensions,
} from "./image-quality";

export interface PreparedImage {
  canvas: HTMLCanvasElement;
  width: number;
  height: number;
  sharpnessVariance: number;
}

export async function prepareImage(file: File): Promise<PreparedImage> {
  if (!file.type.startsWith("image/")) {
    throw new Error("Vui lòng chọn tệp hình ảnh hợp lệ.");
  }

  const bitmap = await createImageBitmap(file);
  try {
    // 1. Grayscale probe on 1000px short side
    const probeSize = computeProbeDimensions(bitmap.width, bitmap.height, 1000);
    const probeCanvas = document.createElement("canvas");
    probeCanvas.width = probeSize.width;
    probeCanvas.height = probeSize.height;
    const probeCtx = probeCanvas.getContext("2d");
    if (!probeCtx) {
      throw new Error("Trình duyệt không hỗ trợ xử lý ảnh.");
    }
    probeCtx.drawImage(bitmap, 0, 0, probeSize.width, probeSize.height);
    const rgba = probeCtx.getImageData(0, 0, probeSize.width, probeSize.height).data;
    const gray = new Float32Array(probeSize.width * probeSize.height);
    for (let i = 0; i < gray.length; i += 1) {
      const offset = i * 4;
      gray[i] = 0.299 * rgba[offset] + 0.587 * rgba[offset + 1] + 0.114 * rgba[offset + 2];
    }

    const variance = computeLaplacianVariance(gray, probeSize.width, probeSize.height);
    const sharpness = assessImageSharpness(variance);
    if (!sharpness.ok) {
      throw new Error(sharpness.reason ?? "Ảnh bị mờ.");
    }

    // 2. Fit full-resolution image into 2048x2048 local canvas
    const fitted = fitCanvasDimensions(bitmap.width, bitmap.height, 2048);
    const canvas = document.createElement("canvas");
    canvas.width = fitted.width;
    canvas.height = fitted.height;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Không thể khởi tạo khung vẽ ảnh.");
    }
    ctx.drawImage(bitmap, 0, 0, fitted.width, fitted.height);

    return {
      canvas,
      width: fitted.width,
      height: fitted.height,
      sharpnessVariance: variance,
    };
  } finally {
    bitmap.close();
  }
}

export function maskedJpegBase64(sourceCanvas: HTMLCanvasElement, masks: BoxRect[]): string {
  const output = document.createElement("canvas");
  output.width = sourceCanvas.width;
  output.height = sourceCanvas.height;
  const ctx = output.getContext("2d");
  if (!ctx) {
    throw new Error("Không thể tạo ảnh đã che thông tin.");
  }
  ctx.drawImage(sourceCanvas, 0, 0);
  ctx.fillStyle = "#000000";
  for (const rect of masks) {
    ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
  }
  const dataUrl = output.toDataURL("image/jpeg", 0.9);
  const approxBytes = Math.ceil(((dataUrl.length - dataUrl.indexOf(",") - 1) * 3) / 4);
  if (approxBytes > 3 * 1024 * 1024) {
    throw new Error("Ảnh sau khi che vượt quá giới hạn 3 MB.");
  }
  return dataUrl;
}
