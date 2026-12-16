/** Zero-PHI 3-step deterministic AI job failure diagnosis and Vietnamese status formatters. */

export interface AiJobFailureDiagnosis {
  cause: string;
  retryHistory: string;
  recommendation: string;
  dataIssue: boolean;
}

export function formatAiJobStatusLabel(status: string): string {
  switch (status) {
    case "PENDING":
      return "Đang chờ";
    case "RUNNING":
      return "Đang chạy";
    case "COMPLETED":
      return "Hoàn tất";
    default:
      return "Dừng do lỗi";
  }
}

export function formatAiJobTypeLabel(jobType: string): string {
  switch (jobType) {
    case "SUMMARY_GENERATION":
      return "Tổng hợp hồ sơ AI";
    case "ASSISTANT_CHAT":
      return "Trợ lý lâm sàng AI";
    case "EXTERNAL_RX_OCR":
      return "Đọc đơn thuốc ngoài AI";
    default:
      return "Tác vụ AI";
  }
}

export function formatPhiStatusLabel(status: string): string {
  switch (status) {
    case "PENDING_APPROVAL":
      return "Chờ phê duyệt";
    case "ACTIVE":
      return "Đang hiệu lực";
    case "REJECTED":
      return "Đã từ chối";
    case "EXPIRED":
      return "Đã hết hạn";
    case "REVOKED":
      return "Đã thu hồi";
    default:
      return "Đang xử lý";
  }
}

export function formatAuditResultLabel(result: string): string {
  switch (result) {
    case "SUCCESS":
      return "Thành công";
    case "DENIED":
      return "Từ chối";
    default:
      return "Không đạt";
  }
}

export function explainAiJobFailure(params: {
  jobCode: string;
  errorCode: string | null;
  errorSummary: string | null;
  childJobIds: number[];
}): AiJobFailureDiagnosis {
  const code = (params.errorCode || "").trim();
  const summary = (params.errorSummary || "").trim();
  const combined = `${code} ${summary}`.toLowerCase();

  let dataIssue = false;
  let cause = "Tác vụ gặp sự cố kỹ thuật trong quá trình xử lý.";

  if (/fhir_fetch|ehr_context_fetch|extract_failed|code_error|validation_failed/.test(combined)) {
    dataIssue = true;
    cause =
      "Dữ liệu EHR đầu vào chưa đồng bộ hoặc không đạt kiểm tra cấu trúc trước khi tổng hợp.";
  } else if (/ai_job_timeout|timeout/.test(combined)) {
    cause = "Tác vụ vượt quá thời gian chờ xử lý (10 phút) nên đã được hệ thống đóng an toàn.";
  } else if (/summary_block_unavailable|upstream|connection/.test(combined)) {
    cause = "Dịch vụ mô hình AI tạm thời gián đoạn hoặc quá tải.";
  } else if (/summary_pipeline_error|write_failed|last_visit_failed/.test(combined)) {
    cause = "Lỗi xử lý tại một bước trong chuỗi tổng hợp dữ liệu.";
  }

  const retryCount = params.childJobIds.length;
  let retryHistory = "Chưa có lượt chạy lại nào được ghi nhận.";
  if (retryCount > 0) {
    retryHistory = dataIssue
      ? `Đã thử chạy lại ${retryCount} lần. Lượt chạy lại vẫn gặp lỗi dữ liệu từ nguồn EHR.`
      : `Đã thực hiện ${retryCount} lượt chạy lại cho tác vụ này.`;
  }

  const recommendation = dataIssue
    ? "Kiểm tra lại phiên nạp dữ liệu EHR của mã hồ sơ trước khi thực hiện chạy lại."
    : `Nếu lỗi tiếp tục lặp lại, chuyển mã tác vụ ${params.jobCode} và mã lỗi ${code || "N/A"} tới bộ phận kỹ thuật.`;

  return {
    cause,
    retryHistory,
    recommendation,
    dataIssue,
  };
}
