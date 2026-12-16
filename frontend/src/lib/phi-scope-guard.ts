/** Client-side PHI scope expiration and polling-stop guard. */

export type PhiScopeWatchState = "active" | "expired" | "denied";

const HAS_TZ_RE = /(Z|[+-]\d{2}:\d{2})$/i;

function parseUtcMs(value: string | null | undefined): number | null {
  if (!value) {
    return null;
  }
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }
  const normalized = HAS_TZ_RE.test(trimmed) ? trimmed : `${trimmed}Z`;
  const ms = Date.parse(normalized);
  return Number.isNaN(ms) ? null : ms;
}

export function computeRemainingSeconds(
  expiresAt: string | null | undefined,
  nowMs = Date.now(),
): number | null {
  const expMs = parseUtcMs(expiresAt);
  if (expMs === null) {
    return null;
  }
  return Math.max(0, Math.floor((expMs - nowMs) / 1000));
}

export function evaluatePhiScopeGuard(params: {
  status: string | null | undefined;
  expiresAt: string | null | undefined;
  httpStatus?: number | null;
  nowMs?: number;
}): { state: PhiScopeWatchState; shouldStopPolling: boolean } {
  if (params.httpStatus === 401 || params.httpStatus === 403 || params.httpStatus === 404) {
    return { state: "denied", shouldStopPolling: true };
  }
  if (params.status !== "ACTIVE") {
    return {
      state: params.status === "EXPIRED" ? "expired" : "denied",
      shouldStopPolling: true,
    };
  }
  const remaining = computeRemainingSeconds(params.expiresAt, params.nowMs);
  if (remaining !== null && remaining <= 0) {
    return { state: "expired", shouldStopPolling: true };
  }
  return { state: "active", shouldStopPolling: false };
}
