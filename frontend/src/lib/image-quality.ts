/** Client-side JPEG sharpness and dimension utilities. */

export function computeProbeDimensions(
  width: number,
  height: number,
  targetShortSide = 1000,
): { width: number; height: number } {
  if (width <= 0 || height <= 0) {
    return { width: 0, height: 0 };
  }
  const shortSide = Math.min(width, height);
  if (shortSide === targetShortSide) {
    return { width, height };
  }
  const scale = targetShortSide / shortSide;
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

export function fitCanvasDimensions(
  width: number,
  height: number,
  maxSide = 2048,
): { width: number; height: number } {
  if (width <= 0 || height <= 0) {
    return { width: 0, height: 0 };
  }
  const longSide = Math.max(width, height);
  if (longSide <= maxSide) {
    return { width, height };
  }
  const scale = maxSide / longSide;
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

/**
 * Compute discrete 4-neighbor Laplacian variance over an ITU-R 601 grayscale buffer.
 * Images with variance < 40 are flagged as blurry.
 */
export function computeLaplacianVariance(
  grayscale: ArrayLike<number>,
  width: number,
  height: number,
): number {
  if (width < 3 || height < 3 || grayscale.length < width * height) {
    return 0;
  }
  const count = (width - 2) * (height - 2);
  let sum = 0;
  let sumSq = 0;

  for (let y = 1; y < height - 1; y += 1) {
    const rowOffset = y * width;
    for (let x = 1; x < width - 1; x += 1) {
      const idx = rowOffset + x;
      const lap =
        grayscale[idx - width] +
        grayscale[idx - 1] +
        grayscale[idx + 1] +
        grayscale[idx + width] -
        4 * grayscale[idx];
      sum += lap;
      sumSq += lap * lap;
    }
  }

  const mean = sum / count;
  return Math.max(0, sumSq / count - mean * mean);
}

export function assessImageSharpness(variance: number): { ok: boolean; reason?: string } {
  if (variance < 40) {
    return {
      ok: false,
      reason: "Ảnh bị mờ hoặc rung tay, vui lòng chụp lại rõ nét hơn.",
    };
  }
  return { ok: true };
}
