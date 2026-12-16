"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  adminApi,
  type AiJobStatsOut,
  type AuditLogOut,
  type IngestRunOut,
} from "@/lib/admin-api";
import { formatAuditResultLabel } from "@/lib/admin-source";
import { formatDateTimeVn, formatDurationVn, formatNumberVn } from "@/lib/format";

interface OverviewSnapshot {
  activeUsers: number;
  activeAssignments: number;
  pendingPhi: number;
  anomalyAlerts: number;
  jobStats: AiJobStatsOut;
  recentAudits: AuditLogOut[];
  ingestRuns: IngestRunOut[];
}

export function AdminOverview() {
  const [data, setData] = useState<OverviewSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    setLoading(true);
    setError(null);
    try {
      const [users, assignments, pendingPhi, anomalies, jobStats, recentAudits, ingestRuns] =
        await Promise.all([
          adminApi.listUsers({ is_active: "true" }),
          adminApi.listAssignments({ active_only: true }),
          adminApi.listPhiRequests({ status: "PENDING_APPROVAL" }),
          adminApi.listAuditLogs({ anomaly_only: true, limit: 50 }),
          adminApi.getAiJobStats(),
          adminApi.listAuditLogs({ limit: 8 }),
          adminApi.listIngestRuns(10),
        ]);
      setData({
        activeUsers: users.length,
        activeAssignments: assignments.length,
        pendingPhi: pendingPhi.length,
        anomalyAlerts: anomalies.length,
        jobStats,
        recentAudits,
        ingestRuns,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải bảng tổng quan quản trị.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([
      adminApi.listUsers({ is_active: "true" }),
      adminApi.listAssignments({ active_only: true }),
      adminApi.listPhiRequests({ status: "PENDING_APPROVAL" }),
      adminApi.listAuditLogs({ anomaly_only: true, limit: 50 }),
      adminApi.getAiJobStats(),
      adminApi.listAuditLogs({ limit: 8 }),
      adminApi.listIngestRuns(10),
    ])
      .then(([users, assignments, pendingPhi, anomalies, jobStats, recentAudits, ingestRuns]) => {
        if (active) {
          setData({
            activeUsers: users.length,
            activeAssignments: assignments.length,
            pendingPhi: pendingPhi.length,
            anomalyAlerts: anomalies.length,
            jobStats,
            recentAudits,
            ingestRuns,
          });
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải bảng tổng quan quản trị.");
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
  }, []);

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Tổng quan quản trị hệ thống</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Giám sát tài khoản, phân công điều trị, yêu cầu PHI, tác vụ AI và Audit Log không chứa
            dữ liệu định danh người bệnh.
          </p>
        </div>

        <div className="admin-toolbar-actions">
          <button type="button" className="secondary-button" onClick={() => void refresh()}>
            Làm mới số liệu
          </button>
        </div>
      </div>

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

      {loading || !data ? (
        <div className="card text-center py-8 text-sm" style={{ color: "var(--text-muted)" }}>
          Đang tổng hợp số liệu quản trị...
        </div>
      ) : (
        <>
          <section
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
            aria-label="Chỉ số tổng quan"
          >
            <Link href="/admin/users" className="admin-card block hover:opacity-90">
              <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
                Tài khoản hoạt động
              </p>
              <p className="text-3xl font-extrabold tabular-nums mt-2">
                {formatNumberVn(data.activeUsers)}
              </p>
              <p className="text-xs mt-1 tabular-nums" style={{ color: "var(--text-secondary)" }}>
                Phân công hiệu lực: {formatNumberVn(data.activeAssignments)}
              </p>
            </Link>

            <Link href="/admin/phi-requests" className="admin-card block hover:opacity-90">
              <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
                Yêu cầu PHI chờ duyệt
              </p>
              <p className="text-3xl font-extrabold tabular-nums mt-2">
                {formatNumberVn(data.pendingPhi)}
              </p>
              <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                Kiểm soát mở khóa tạm thời
              </p>
            </Link>

            <Link href="/admin/ai-jobs" className="admin-card block hover:opacity-90">
              <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
                Tác vụ AI
              </p>
              <p className="text-3xl font-extrabold tabular-nums mt-2">
                {formatNumberVn(data.jobStats.completed)} / {formatNumberVn(data.jobStats.total)}
              </p>
              <p className="text-xs mt-1 tabular-nums" style={{ color: "var(--text-secondary)" }}>
                Hôm nay: {formatNumberVn(data.jobStats.today_total)} • Gặp lỗi:{" "}
                {formatNumberVn(data.jobStats.failed)}
              </p>
            </Link>

            <Link href="/admin/audit-logs" className="admin-card block hover:opacity-90">
              <p className="text-xs font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
                Cảnh báo truy cập bất thường
              </p>
              <p
                className="text-3xl font-extrabold tabular-nums mt-2"
                style={{
                  color: data.anomalyAlerts > 0 ? "var(--critical-fg)" : "var(--success-fg)",
                }}
              >
                {formatNumberVn(data.anomalyAlerts)}
              </p>
              <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                Sự kiện vượt ngưỡng trong Audit Log
              </p>
            </Link>
          </section>

          <div className="summary-grid">
            <section className="admin-card space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-lg font-bold">Audit Log gần đây</h2>
                <Link href="/admin/audit-logs" className="secondary-button">
                  Xem toàn bộ
                </Link>
              </div>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Thời điểm</th>
                      <th>Tác nhân</th>
                      <th>Hành động</th>
                      <th>Kết quả</th>
                      <th>Thời lượng</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recentAudits.map((row) => (
                      <tr key={row.id}>
                        <td className="tabular-nums text-xs">{formatDateTimeVn(row.ts)}</td>
                        <td className="font-semibold">
                          {row.username || (row.user_id ? `Tài khoản #${row.user_id}` : "Hệ thống")}
                        </td>
                        <td>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-mono text-xs">{row.action}</span>
                            {row.anomaly_burst && (
                              <span className="badge badge-critical">Truy cập bất thường</span>
                            )}
                          </div>
                        </td>
                        <td>
                          <span
                            className={
                              row.result === "SUCCESS"
                                ? "badge badge-success"
                                : row.result === "DENIED"
                                  ? "badge badge-warning"
                                  : "badge badge-critical"
                            }
                          >
                            {formatAuditResultLabel(row.result)}
                          </span>
                        </td>
                        <td className="tabular-nums text-xs">{formatDurationVn(row.duration_ms)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="admin-card space-y-3">
              <h2 className="text-lg font-bold">Lịch sử nạp dữ liệu EHR</h2>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Mã hồ sơ</th>
                      <th>Trạng thái</th>
                      <th>Tài nguyên</th>
                      <th>Thời điểm</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.ingestRuns.map((run) => (
                      <tr key={run.id}>
                        <td className="font-bold tabular-nums">{run.patient_id || "—"}</td>
                        <td>
                          <span
                            className={
                              run.status === "ACCEPTED"
                                ? "badge badge-success"
                                : run.status === "SKIPPED"
                                  ? "badge badge-info"
                                  : "badge badge-critical"
                            }
                          >
                            {run.status === "ACCEPTED"
                              ? "Đã tiếp nhận"
                              : run.status === "SKIPPED"
                                ? "Bỏ qua trùng lặp"
                                : "Từ chối"}
                          </span>
                        </td>
                        <td className="tabular-nums">
                          {formatNumberVn(run.resource_count)} (+{formatNumberVn(run.new_versions)})
                        </td>
                        <td className="tabular-nums text-xs">{formatDateTimeVn(run.started_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
