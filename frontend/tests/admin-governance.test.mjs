import assert from "node:assert/strict";
import test from "node:test";

import {
  explainAiJobFailure,
  formatAiJobStatusLabel,
  formatAiJobTypeLabel,
  formatAuditResultLabel,
  formatPhiStatusLabel,
} from "../src/lib/admin-source.ts";
import { computeRemainingSeconds, evaluatePhiScopeGuard } from "../src/lib/phi-scope-guard.ts";

test("Admin Vietnamese status labels never expose raw FAILED status", () => {
  assert.equal(formatAiJobStatusLabel("FAILED"), "Dừng do lỗi");
  assert.equal(formatAiJobStatusLabel("COMPLETED"), "Hoàn tất");
  assert.equal(formatAiJobTypeLabel("SUMMARY_GENERATION"), "Tổng hợp hồ sơ AI");
  assert.equal(formatPhiStatusLabel("PENDING_APPROVAL"), "Chờ phê duyệt");
  assert.equal(formatAuditResultLabel("DENIED"), "Từ chối");
});

test("explainAiJobFailure produces 3-step Zero-PHI diagnosis", () => {
  const dataFail = explainAiJobFailure({
    jobCode: "JOB-0005",
    errorCode: "FHIR_FETCH",
    errorSummary: "Không thể truy xuất dữ liệu.",
    childJobIds: [9],
  });
  assert.equal(dataFail.dataIssue, true);
  assert.ok(dataFail.cause.includes("EHR"));
  assert.ok(dataFail.retryHistory.includes("1 lần"));
  assert.ok(dataFail.recommendation.includes("EHR"));

  const timeoutFail = explainAiJobFailure({
    jobCode: "JOB-0004",
    errorCode: "AI_JOB_TIMEOUT",
    errorSummary: "Quá thời gian chờ",
    childJobIds: [],
  });
  assert.equal(timeoutFail.dataIssue, false);
  assert.ok(timeoutFail.cause.includes("10 phút"));
  assert.ok(timeoutFail.recommendation.includes("JOB-0004"));
  assert.ok(timeoutFail.recommendation.includes("AI_JOB_TIMEOUT"));
});

test("phi-scope-guard stops polling on expiry, revocation, or 401/403/404", () => {
  const now = Date.parse("2026-12-16T08:00:00Z");
  assert.equal(computeRemainingSeconds("2026-12-16T08:05:00Z", now), 300);

  const active = evaluatePhiScopeGuard({
    status: "ACTIVE",
    expiresAt: "2026-12-16T08:05:00Z",
    nowMs: now,
  });
  assert.equal(active.state, "active");
  assert.equal(active.shouldStopPolling, false);

  const expired = evaluatePhiScopeGuard({
    status: "ACTIVE",
    expiresAt: "2026-12-16T07:59:59Z",
    nowMs: now,
  });
  assert.equal(expired.state, "expired");
  assert.equal(expired.shouldStopPolling, true);

  const denied = evaluatePhiScopeGuard({
    status: "ACTIVE",
    expiresAt: "2026-12-16T08:05:00Z",
    httpStatus: 403,
    nowMs: now,
  });
  assert.equal(denied.state, "denied");
  assert.equal(denied.shouldStopPolling, true);
});
