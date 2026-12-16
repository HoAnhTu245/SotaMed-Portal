import assert from "node:assert/strict";
import test from "node:test";

import {
  computeUnionCoverage,
  findExposedIdentityRegions,
  findIdentityRegions,
} from "../src/lib/deid-image.ts";
import { findSaveBlockers, maskSendRule } from "../src/lib/external-rx-rules.ts";
import {
  assessImageSharpness,
  computeLaplacianVariance,
  fitCanvasDimensions,
} from "../src/lib/image-quality.ts";

test("image quality detects blurry flat images and fits within 2048px", () => {
  const flat = new Float32Array(10 * 10).fill(128);
  const flatVar = computeLaplacianVariance(flat, 10, 10);
  assert.equal(flatVar, 0);
  assert.equal(assessImageSharpness(flatVar).ok, false);

  const sharp = new Float32Array(10 * 10);
  for (let y = 0; y < 10; y += 1) {
    for (let x = 0; x < 10; x += 1) {
      sharp[y * 10 + x] = (x + y) % 2 === 0 ? 255 : 0;
    }
  }
  const sharpVar = computeLaplacianVariance(sharp, 10, 10);
  assert.ok(sharpVar >= 40);
  assert.equal(assessImageSharpness(sharpVar).ok, true);

  assert.deepEqual(fitCanvasDimensions(4096, 2048, 2048), { width: 2048, height: 1024 });
});

test("findIdentityRegions detects PII bands while exempting facility and prescription code", () => {
  const lines = [
    { text: "Phòng khám Đa khoa Khu vực", bbox: { x0: 40, y0: 20, x1: 420, y1: 45 } },
    { text: "Mã đơn: RX-2026-001", bbox: { x0: 450, y0: 20, x1: 650, y1: 45 } },
    { text: "Họ tên: Trần Văn Hùng", bbox: { x0: 40, y0: 70, x1: 400, y1: 95 } },
    { text: "Ngày sinh: 14/05/1966", bbox: { x0: 40, y0: 105, x1: 350, y1: 130 } },
    { text: "0900112301", bbox: { x0: 40, y0: 140, x1: 220, y1: 165 } },
    { text: "Đơn thuốc:", bbox: { x0: 40, y0: 200, x1: 200, y1: 225 } },
  ];

  const detected = findIdentityRegions(lines, 800, 1000);
  assert.equal(detected.foundBody, true);
  assert.equal(detected.localName, "Trần Văn Hùng");
  assert.equal(detected.localBirth, "14/05/1966");
  assert.equal(detected.deviceCode, "RX-2026-001");
  assert.equal(detected.identityRegions.length, 3);
  assert.equal(findExposedIdentityRegions(detected.identityRegions, detected.autoMasks, 0.6).length, 0);

  // Partial mask (< 60% coverage) triggers exposed region warning
  const halfMask = [{ x: 40, y: 70, w: 120, h: 25 }];
  assert.ok(computeUnionCoverage(detected.identityRegions[0], halfMask) < 0.6);
  assert.ok(findExposedIdentityRegions(detected.identityRegions, halfMask, 0.6).length >= 1);
});

test("maskSendRule and findSaveBlockers enforce privacy and validation gates", () => {
  assert.equal(
    maskSendRule({ maskCount: 0, hasExposed: true, foundBody: true }),
    "cover-first",
  );
  assert.equal(
    maskSendRule({ maskCount: 0, hasExposed: false, foundBody: true }),
    "continuation",
  );
  assert.equal(
    maskSendRule({ maskCount: 2, hasExposed: true, foundBody: true }),
    "review",
  );
  assert.equal(
    maskSendRule({ maskCount: 2, hasExposed: false, foundBody: true }),
    "ready",
  );

  const blockers = findSaveBlockers({
    lines: [{ drug: "Metformin [?]", dose: "1v" }],
    rxDate: "2099-01-01",
    patientCheck: "mismatch",
    patientConfirmed: false,
    duplicateCode: true,
    confirmDuplicate: false,
    todayIso: "2026-12-16",
  });
  assert.equal(blockers.length, 4);

  const clean = findSaveBlockers({
    lines: [{ drug: "Metformin 500mg", dose: "1 viên x 2 lần/ngày" }],
    rxDate: "2026-12-10",
    patientCheck: "match",
    patientConfirmed: true,
    duplicateCode: false,
    confirmDuplicate: false,
    todayIso: "2026-12-16",
  });
  assert.deepEqual(clean, []);
});
