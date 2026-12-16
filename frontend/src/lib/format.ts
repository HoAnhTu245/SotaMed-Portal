/** Vietnamese UTC+7 date, number, duration, and accent-folding formatters. */

const DATE_ONLY_RE = /^\d{4}-\d{2}-\d{2}$/;
const HAS_TZ_RE = /(Z|[+-]\d{2}:\d{2})$/i;

const calendarDateFormatter = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "UTC",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

const vnDateFormatter = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

const vnDateTimeFormatter = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour12: false,
});

const vnDateTimeSecondsFormatter = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

const vnNumberFormatter = new Intl.NumberFormat("vi-VN", {
  maximumFractionDigits: 2,
});

export function utcTimestamp(value: string | Date | null | undefined): Date | null {
  if (!value) {
    return null;
  }
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? null : value;
  }
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }
  if (DATE_ONLY_RE.test(trimmed)) {
    const parsed = new Date(`${trimmed}T00:00:00Z`);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }
  const normalized = HAS_TZ_RE.test(trimmed) ? trimmed : `${trimmed}Z`;
  const parsed = new Date(normalized);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

/** Format YYYY-MM-DD calendar date in UTC so birth dates never shift across timezones. */
export function formatCalendarDate(value: string | null | undefined): string {
  if (!value) {
    return "—";
  }
  const dt = utcTimestamp(value);
  if (!dt) {
    return "—";
  }
  return calendarDateFormatter.format(dt);
}

/** Format timestamp as dd/mm/yyyy in Asia/Ho_Chi_Minh (UTC+7). */
export function formatDateVn(value: string | Date | null | undefined): string {
  if (typeof value === "string" && DATE_ONLY_RE.test(value.trim())) {
    return formatCalendarDate(value);
  }
  const dt = utcTimestamp(value);
  if (!dt) {
    return "—";
  }
  return vnDateFormatter.format(dt);
}

/** Format timestamp as HH:mm dd/mm/yyyy in Asia/Ho_Chi_Minh (UTC+7). */
export function formatDateTimeVn(value: string | Date | null | undefined): string {
  const dt = utcTimestamp(value);
  if (!dt) {
    return "—";
  }
  return vnDateTimeFormatter.format(dt);
}

/** Format timestamp as dd/mm/yyyy HH:mm:ss (UTC+7). */
export function formatDateTimeFullVn(value: string | Date | null | undefined): string {
  const dt = utcTimestamp(value);
  if (!dt) {
    return "—";
  }
  return `${vnDateTimeSecondsFormatter.format(dt)} (UTC+7)`;
}

export function formatNumberVn(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return vnNumberFormatter.format(value);
}

export function formatDurationVn(durationMs: number | null | undefined): string {
  if (durationMs === null || durationMs === undefined || durationMs < 0) {
    return "—";
  }
  if (durationMs < 100) {
    return "< 0,1 giây";
  }
  const seconds = Math.round((durationMs / 1000) * 10) / 10;
  return `${vnNumberFormatter.format(seconds)} giây`;
}

export function foldAccents(input: string): string {
  return input
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase()
    .trim();
}
