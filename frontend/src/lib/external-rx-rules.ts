/** Rules for safe masked prescription upload and line-by-line save blockers. */

export type MaskSendState = "cover-first" | "continuation" | "review" | "ready";

export function maskSendRule(params: {
  maskCount: number;
  hasExposed: boolean;
  foundBody: boolean;
}): MaskSendState {
  const { maskCount, hasExposed, foundBody } = params;
  if (maskCount === 0 && hasExposed) {
    return "cover-first";
  }
  if (maskCount === 0 && !hasExposed) {
    return "continuation";
  }
  if (maskCount > 0 && (hasExposed || !foundBody)) {
    return "review";
  }
  return "ready";
}

export interface RxLineDraft {
  drug?: string;
  dose?: string;
  duration?: string;
  uncertain?: boolean;
  [key: string]: unknown;
}

export function findSaveBlockers(params: {
  lines: RxLineDraft[];
  rxDate: string;
  patientCheck: "match" | "mismatch" | "missing";
  patientConfirmed: boolean;
  duplicateCode: boolean;
  confirmDuplicate: boolean;
  todayIso?: string;
}): string[] {
  const blockers: string[] = [];
  if (params.lines.length === 0) {
    blockers.push("Cần ít nhất một dòng thuốc trước khi lưu đơn.");
  }

  const hasUncertain = params.lines.some((line) => {
    if (line.uncertain) {
      return true;
    }
    return Object.values(line).some(
      (val) => typeof val === "string" && val.includes("[?]"),
    );
  });
  if (hasUncertain) {
    blockers.push("Vui lòng rà soát và xóa hết ký hiệu [?] trước khi lưu.");
  }

  if (params.rxDate) {
    const today = params.todayIso ?? new Date().toISOString().slice(0, 10);
    if (params.rxDate > today) {
      blockers.push("Ngày kê đơn không được lớn hơn ngày hiện tại.");
    }
  }

  if (params.patientCheck !== "match" && !params.patientConfirmed) {
    blockers.push("Cần xác nhận đúng người bệnh trước khi lưu đơn thuốc ngoài.");
  }

  if (params.duplicateCode && !params.confirmDuplicate) {
    blockers.push("Mã đơn thuốc đã tồn tại; cần xác nhận lưu bản sao nếu muốn tiếp tục.");
  }

  return blockers;
}
