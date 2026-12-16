/** Client-side Vietnamese PII detection and mask-coverage geometry for external prescriptions. */

export interface BoxRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface OcrTextLine {
  text: string;
  bbox: { x0: number; y0: number; x1: number; y1: number };
}

export interface IdentityRegion extends BoxRect {
  kind: "label" | "number" | "signature";
}

export interface DetectedIdentityResult {
  identityRegions: IdentityRegion[];
  autoMasks: BoxRect[];
  foundBody: boolean;
  localName: string | null;
  localBirth: string | null;
  deviceCode: string | null;
}

const IDENTITY_LABELS = [
  "ho ten",
  "ho va ten",
  "ten benh nhan",
  "nguoi benh",
  "ngay sinh",
  "nam sinh",
  "dia chi",
  "dien thoai",
  "so dien thoai",
  "sdt",
  "bhyt",
  "cccd",
  "cmnd",
];

const BODY_MARKERS = ["chan doan", "don thuoc", "chi dinh", "1/", "1."];
const FACILITY_EXEMPT = ["benh vien", "phong kham", "trung tam y te", "so y te"];
const CODE_EXEMPT = ["ma don", "so phieu", "ma phieu"];
const SIGNATURE_MARKERS = ["bac si", "nguoi ke don", "ky ten", "chu ky"];

function normalizeFold(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase()
    .trim();
}

function lineToRect(line: OcrTextLine): BoxRect {
  return {
    x: Math.max(0, line.bbox.x0),
    y: Math.max(0, line.bbox.y0),
    w: Math.max(1, line.bbox.x1 - line.bbox.x0),
    h: Math.max(1, line.bbox.y1 - line.bbox.y0),
  };
}

function intersectArea(a: BoxRect, b: BoxRect): number {
  const x0 = Math.max(a.x, b.x);
  const y0 = Math.max(a.y, b.y);
  const x1 = Math.min(a.x + a.w, b.x + b.w);
  const y1 = Math.min(a.y + a.h, b.y + b.h);
  if (x1 <= x0 || y1 <= y0) {
    return 0;
  }
  return (x1 - x0) * (y1 - y0);
}

/**
 * Compute fraction of `target` covered by the union of `masks` using exact coordinate sweep.
 */
export function computeUnionCoverage(target: BoxRect, masks: BoxRect[]): number {
  const targetArea = target.w * target.h;
  if (targetArea <= 0 || masks.length === 0) {
    return 0;
  }
  const clipped: BoxRect[] = [];
  for (const m of masks) {
    const x0 = Math.max(target.x, m.x);
    const y0 = Math.max(target.y, m.y);
    const x1 = Math.min(target.x + target.w, m.x + m.w);
    const y1 = Math.min(target.y + target.h, m.y + m.h);
    if (x1 > x0 && y1 > y0) {
      clipped.push({ x: x0, y: y0, w: x1 - x0, h: y1 - y0 });
    }
  }
  if (clipped.length === 0) {
    return 0;
  }

  const xs = Array.from(new Set(clipped.flatMap((r) => [r.x, r.x + r.w]))).sort((a, b) => a - b);
  let coveredArea = 0;

  for (let i = 0; i < xs.length - 1; i += 1) {
    const xLeft = xs[i];
    const xRight = xs[i + 1];
    const width = xRight - xLeft;
    if (width <= 0) {
      continue;
    }
    const yIntervals = clipped
      .filter((r) => r.x <= xLeft && r.x + r.w >= xRight)
      .map((r) => [r.y, r.y + r.h] as [number, number])
      .sort((a, b) => a[0] - b[0]);

    if (yIntervals.length === 0) {
      continue;
    }
    let curStart = yIntervals[0][0];
    let curEnd = yIntervals[0][1];
    let yLen = 0;
    for (let j = 1; j < yIntervals.length; j += 1) {
      const [s, e] = yIntervals[j];
      if (s <= curEnd) {
        curEnd = Math.max(curEnd, e);
      } else {
        yLen += curEnd - curStart;
        curStart = s;
        curEnd = e;
      }
    }
    yLen += curEnd - curStart;
    coveredArea += width * yLen;
  }

  return Math.min(1, coveredArea / targetArea);
}

export function findExposedIdentityRegions(
  identityRegions: IdentityRegion[],
  masks: BoxRect[],
  minCoverage = 0.6,
): IdentityRegion[] {
  return identityRegions.filter((region) => computeUnionCoverage(region, masks) < minCoverage);
}

export function findIdentityRegions(
  ocrLines: OcrTextLine[],
  imageWidth: number,
  imageHeight: number,
): DetectedIdentityResult {
  const identityRegions: IdentityRegion[] = [];
  const exemptBoxes: BoxRect[] = [];
  let bodyTopY = imageHeight;
  let foundBody = false;
  let localName: string | null = null;
  let localBirth: string | null = null;
  let deviceCode: string | null = null;

  for (const line of ocrLines) {
    const folded = normalizeFold(line.text);
    const rect = lineToRect(line);

    if (FACILITY_EXEMPT.some((kw) => folded.includes(kw))) {
      exemptBoxes.push(rect);
      continue;
    }

    if (CODE_EXEMPT.some((kw) => folded.includes(kw))) {
      exemptBoxes.push(rect);
      const codeMatch = line.text.match(/[A-Za-z0-9-]{4,}/g);
      if (codeMatch) {
        deviceCode = codeMatch[codeMatch.length - 1];
      }
      continue;
    }

    if (!foundBody && BODY_MARKERS.some((kw) => folded.startsWith(kw) || folded.includes(kw))) {
      foundBody = true;
      bodyTopY = Math.min(bodyTopY, rect.y);
    }

    if (IDENTITY_LABELS.some((kw) => folded.includes(kw))) {
      identityRegions.push({ ...rect, kind: "label" });
      if (folded.includes("ho ten") || folded.includes("ho va ten") || folded.includes("ten benh nhan")) {
        const parts = line.text.split(":");
        if (parts.length > 1) {
          localName = parts.slice(1).join(":").trim() || null;
        }
      }
      if (folded.includes("ngay sinh") || folded.includes("nam sinh")) {
        const birthMatch = line.text.match(/\b(\d{4}|\d{1,2}\/\d{1,2}\/\d{4})\b/);
        if (birthMatch) {
          localBirth = birthMatch[1];
        }
      }
    }

    if (/\d{8,}/.test(line.text.replace(/\s+/g, ""))) {
      identityRegions.push({ ...rect, kind: "number" });
    }

    if (SIGNATURE_MARKERS.some((kw) => folded.includes(kw))) {
      const sigHeight = Math.min(imageHeight - rect.y, rect.h * 8);
      identityRegions.push({
        x: rect.x,
        y: rect.y,
        w: Math.max(rect.w, Math.round(imageWidth * 0.35)),
        h: Math.max(rect.h, sigHeight),
        kind: "signature",
      });
    }
  }

  const autoMasks: BoxRect[] = [];
  if (foundBody && bodyTopY > 0) {
    const topBand: BoxRect = { x: 0, y: 0, w: imageWidth, h: bodyTopY };
    // Add top-band masks carving out exempt facility/code lines
    const hasExemptInside = exemptBoxes.some((ex) => intersectArea(topBand, ex) > 0);
    if (!hasExemptInside) {
      autoMasks.push(topBand);
    } else {
      for (const region of identityRegions) {
        if (region.y < bodyTopY) {
          autoMasks.push({
            x: 0,
            y: Math.max(0, region.y - 4),
            w: imageWidth,
            h: region.h + 8,
          });
        }
      }
    }
  }

  for (const region of identityRegions) {
    if (!foundBody || region.y >= bodyTopY) {
      autoMasks.push({
        x: Math.max(0, region.x - 4),
        y: Math.max(0, region.y - 4),
        w: Math.min(imageWidth, region.w + 8),
        h: region.h + 8,
      });
    }
  }

  return {
    identityRegions,
    autoMasks,
    foundBody,
    localName,
    localBirth,
    deviceCode,
  };
}
