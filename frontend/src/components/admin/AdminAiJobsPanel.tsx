"use client";

import { useEffect, useState } from "react";
import {
  adminApi,
  type AiJobDetailOut,
  type AiJobOut,
  type AiJobStatsOut,
} from "@/lib/admin-api";
import {
  explainAiJobFailure,
  formatAiJobStatusLabel,
  formatAiJobTypeLabel,
} from "@/lib/admin-source";
import { formatDateTimeFullVn, formatDurationVn, formatNumberVn } from "@/lib/format";

function jobStatusBadge(status: string): string {
  switch (status) {
    case "COMPLETED":
      return "badge badge-success";
    case "RUNNING":
    case "PENDING":
      return "badge badge-info";
    default:
      return "badge badge-critical";
  }
}

export function AdminAiJobsPanel() {
  const [stats, setStats] = useState<AiJobStatsOut | null>(null);
  const [jobs, setJobs] = useState<AiJobOut[]>([]);
  const [selected, setSelected] = useState<AiJobDetailOut | null>(null);
  const [windowFilter, setWindowFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function reload() {
    setLoading(true);
    setError(null);
    try {
      const [statsRes, jobsRes] = await Promise.all([
        adminApi.getAiJobStats(),
        adminApi.listAiJobs({
          window: windowFilter,
          status: statusFilter || undefined,
          q: q.trim() || undefined,
        }),
      ]);
      setStats(statsRes);
      setJobs(jobsRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách tác vụ AI.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([
      adminApi.getAiJobStats(),
      adminApi.listAiJobs({
        window: windowFilter,
        status: statusFilter || undefined,
        q: q.trim() || undefined,
      }),
    ])
      .then(([statsRes, jobsRes]) => {
        if (active) {
          setStats(statsRes);
          setJobs(jobsRes);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải danh sách tác vụ AI.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [windowFilter, statusFilter, q]);

  async function openDetail(jobId: number) {
    setError(null);
    try {
      const detail = await adminApi.getAiJobDetail(jobId);
      setSelected(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải chi tiết tác vụ AI.");
    }
  }

  async function handleRetry(jobId: number) {
    setRetryingId(jobId);
    setError(null);
    setNotice(null);
    try {
      const child = await adminApi.retryAiJob(jobId);
      setNotice(
        `Đã khởi chạy lại tác vụ ${child.job_code} (${formatAiJobStatusLabel(child.status)}).`,
      );
      await reload();
      const refreshed = await adminApi.getAiJobDetail(jobId);
      setSelected(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể chạy lại tác vụ AI.");
    } finally {
      setRetryingId(null);
    }
  }

  const diagnosis = selected
    ? explainAiJobFailure({
        jobCode: selected.job_code,
        errorCode: selected.error_code,
        errorSummary: selected.error_summary,
        childJobIds: selected.child_job_ids,
      })
    : null;

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Giám sát tác vụ AI</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Theo dõi trạng thái xử lý, tự động đối soát tác vụ treo quá 10 phút và chẩn đoán lỗi 3
            bước không chứa dữ liệu lâm sàng.
          </p>
        </div>

        <div className="admin-toolbar-actions">
          <button type="button" className="secondary-button" onClick={() => void reload()}>
            Đối soát & Làm mới
          </button>
        </div>
      </div>

      {notice && (
        <div
          role="status"
          className="p-3 rounded-lg text-sm font-medium"
          style={{
            background: "var(--success-bg)",
            color: "var(--success-fg)",
            border: "1px solid var(--success-border)",
          }}
        >
          {notice}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="p-3 rounded-lg text-sm"
          style={{
            background: "var(--critical-bg)",
            color: "var(--critical-fg)",
            border: "1px solid var(--critical-border)",
          }}
        >
          {error}
        </div>
      )}

      {stats && (
        <section
          className="grid grid-cols-2 lg:grid-cols-5 gap-3"
          aria-label="Thống kê tác vụ AI"
        >
          <div className="admin-card">
            <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
              Tổng số tác vụ
            </p>
            <p className="text-2xl font-extrabold tabular-nums mt-1">
              {formatNumberVn(stats.total)}
            </p>
          </div>
          <div className="admin-card">
            <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
              Hoàn tất
            </p>
            <p
              className="text-2xl font-extrabold tabular-nums mt-1"
              style={{ color: "var(--success-fg)" }}
            >
              {formatNumberVn(stats.completed)}
            </p>
          </div>
          <div className="admin-card">
            <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
              Đang xử lý
            </p>
            <p className="text-2xl font-extrabold tabular-nums mt-1">
              {formatNumberVn(stats.running + stats.pending)}
            </p>
          </div>
          <div className="admin-card">
            <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
              Dừng do lỗi
            </p>
            <p
              className="text-2xl font-extrabold tabular-nums mt-1"
              style={{ color: "var(--critical-fg)" }}
            >
              {formatNumberVn(stats.failed)}
            </p>
          </div>
          <div className="admin-card">
            <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
              Đã đóng do quá hạn
            </p>
            <p className="text-2xl font-extrabold tabular-nums mt-1">
              {formatNumberVn(stats.reconciled_stale)}
            </p>
          </div>
        </section>
      )}

      <div className="admin-card space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <input
            type="search"
            className="field-input"
            aria-label="Tìm tác vụ AI"
            placeholder="Tìm theo JOB-..., SYN-..., mã lỗi..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select
            aria-label="Lọc trạng thái tác vụ"
            className="field-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">Tất cả trạng thái</option>
            <option value="COMPLETED">Hoàn tất</option>
            <option value="RUNNING">Đang chạy</option>
            <option value="PENDING">Đang chờ</option>
            <option value="FAILED">Dừng do lỗi</option>
          </select>
          <select
            aria-label="Lọc theo khoảng thời gian"
            className="field-select"
            value={windowFilter}
            onChange={(e) => setWindowFilter(e.target.value)}
          >
            <option value="all">Toàn thời gian</option>
            <option value="today">Hôm nay (UTC+7)</option>
            <option value="24h">24 giờ qua</option>
            <option value="7d">7 ngày qua</option>
          </select>
        </div>

        {loading ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Đang tải danh sách tác vụ AI...
          </p>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Mã tác vụ</th>
                  <th>Phân loại</th>
                  <th>Mã hồ sơ</th>
                  <th>Trạng thái</th>
                  <th>Mã lỗi</th>
                  <th>Thời lượng</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="font-bold tabular-nums">{job.job_code}</td>
                    <td>{formatAiJobTypeLabel(job.job_type)}</td>
                    <td className="font-bold tabular-nums">{job.patient_id || "—"}</td>
                    <td>
                      <span className={jobStatusBadge(job.status)}>
                        {formatAiJobStatusLabel(job.status)}
                      </span>
                    </td>
                    <td className="font-mono text-xs">{job.error_code || "—"}</td>
                    <td className="tabular-nums text-xs">{formatDurationVn(job.duration_ms)}</td>
                    <td>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => void openDetail(job.id)}
                      >
                        Chẩn đoán & Chi tiết
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selected && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: "rgba(9, 30, 66, 0.55)" }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="ai-job-detail-title"
        >
          <div className="card max-w-2xl w-full max-h-[85vh] overflow-y-auto space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 id="ai-job-detail-title" className="text-lg font-bold tabular-nums">
                  Chi tiết tác vụ {selected.job_code}
                </h2>
                <p className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                  Hồ sơ: {selected.patient_id || "—"} • Tạo lúc:{" "}
                  {formatDateTimeFullVn(selected.created_at)}
                </p>
              </div>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setSelected(null)}
              >
                Đóng
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <span className="font-semibold">Loại:</span>{" "}
                {formatAiJobTypeLabel(selected.job_type)}
              </div>
              <div>
                <span className="font-semibold">Trạng thái:</span>{" "}
                <span className={jobStatusBadge(selected.status)}>
                  {formatAiJobStatusLabel(selected.status)}
                </span>
              </div>
              <div>
                <span className="font-semibold">Mã lỗi:</span>{" "}
                <span className="font-mono text-xs">{selected.error_code || "Không có"}</span>
              </div>
              <div>
                <span className="font-semibold">Phiên bản pipeline:</span>{" "}
                {selected.pipeline_version}
              </div>
            </div>

            {selected.error_summary && (
              <div
                className="p-3 rounded-lg text-sm"
                style={{
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-subtle)",
                }}
              >
                <span className="font-semibold">Tóm tắt kỹ thuật:</span> {selected.error_summary}
              </div>
            )}

            {diagnosis && selected.status === "FAILED" && (
              <section
                className="p-4 rounded-lg space-y-2 text-sm"
                style={{
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-subtle)",
                }}
              >
                <h3 className="font-bold">Chẩn đoán lỗi 3 bước</h3>
                <p>
                  <span className="font-semibold">1. Nguyên nhân dừng tác vụ:</span>{" "}
                  {diagnosis.cause}
                </p>
                <p>
                  <span className="font-semibold">2. Lịch sử chạy lại:</span>{" "}
                  {diagnosis.retryHistory}
                </p>
                <p>
                  <span className="font-semibold">3. Hướng xử lý khuyến nghị:</span>{" "}
                  {diagnosis.recommendation}
                </p>
              </section>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
              <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                {selected.retry_eligibility.eligible
                  ? "Tác vụ đủ điều kiện chạy lại đồng bộ."
                  : selected.retry_eligibility.reason || "Không thể chạy lại."}
              </p>

              <button
                type="button"
                disabled={!selected.retry_eligibility.eligible || retryingId === selected.id}
                title={selected.retry_eligibility.reason ?? undefined}
                className="primary-button"
                onClick={() => void handleRetry(selected.id)}
              >
                {retryingId === selected.id ? "Đang chạy lại..." : "Chạy lại tác vụ"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
