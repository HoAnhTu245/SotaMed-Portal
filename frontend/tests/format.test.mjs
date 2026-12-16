import assert from "node:assert/strict";
import test from "node:test";

import {
  foldAccents,
  formatCalendarDate,
  formatDateTimeFullVn,
  formatDateTimeVn,
  formatDurationVn,
  formatNumberVn,
  utcTimestamp,
} from "../src/lib/format.ts";

test("calendar DATE_ONLY strings never shift across timezones", () => {
  assert.equal(formatCalendarDate("1966-05-14"), "14/05/1966");
  assert.equal(formatCalendarDate(null), "—");
});

test("offset-free UTC timestamps convert accurately to Asia/Ho_Chi_Minh (UTC+7)", () => {
  const dt = utcTimestamp("2026-12-16T18:30:00");
  assert.ok(dt instanceof Date);
  assert.equal(dt.toISOString(), "2026-12-16T18:30:00.000Z");

  // 18:30 UTC -> 01:30 on 17/12/2026 in UTC+7
  const formattedShort = formatDateTimeVn("2026-12-16T18:30:00");
  assert.ok(formattedShort.includes("17/12/2026"));
  assert.ok(formattedShort.includes("01:30"));

  const formattedFull = formatDateTimeFullVn("2026-12-16T18:30:00Z");
  assert.ok(formattedFull.endsWith("(UTC+7)"));
  assert.ok(formattedFull.includes("17/12/2026"));
});

test("Vietnamese number, duration, and accent-folding helpers", () => {
  assert.equal(formatNumberVn(8.1), "8,1");
  assert.equal(formatDurationVn(45), "< 0,1 giây");
  assert.equal(formatDurationVn(1500), "1,5 giây");
  assert.equal(foldAccents("Trần Văn Hùng"), "tran van hung");
  assert.equal(foldAccents("Đỗ Thị Mai"), "do thi mai");
});
