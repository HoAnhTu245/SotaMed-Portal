"use client";

import { useEffect, useState } from "react";
import { adminApi, type AuditLogOut, type IngestRunOut } from "@/lib/admin-api";
import { formatAuditResultLabel } from "@/lib/admin-source";
import { formatDateTimeFullVn, formatDurationVn, formatNumberVn } from "@/lib/format";

export function AdminAuditAndIngestPanel() {
  const [logs, setLogs] = useState<AuditLogOut[]>([]);
  const [ingestRuns, setIngestRuns] = useState<IngestRunOut[]>([]);
  const [q, setQ] = useState("");
  const [action, setAction] = useState("");
  const [result, setResult] = useState("");
  const [anomalyOnly, setAnomalyOnly] = useState(false);
  const [fromLocal, setFromLocal] = useState("");
  const [toLocal, setToLocal] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function reload() {
    setLoading(true);
    setError(null);
    try {
      const fromTs = fromLocal ? new Date(fromLocal).toISOString() : undefined;
      const toTs = toLocal ? new Date(toLocal).toISOString() : undefined;
      const [auditRows, ingestRows] = await Promise.all([
        adminApi.listAuditLogs({
          q: q.trim() || undefined,
          action: action.trim() || undefined,
          result: result || undefined,
          anomaly_only: anomalyOnly,
          from_ts: fromTs,
          to_ts: toTs,
          limit: 100,
        }),
        adminApi.listIngestRuns(50),
      ]);
      setLogs(auditRows);
      setIngestRuns(ingestRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải Audit Log hoặc lịch sử EHR.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    const fromTs = fromLocal ? new Date(fromLocal).toISOString() : undefined;
    const toTs = toLocal ? new Date(toLocal).toISOString() : undefined;

    Promise.all([
      adminApi.listAuditLogs({
        q: q.trim() || undefined,
        action: action.trim() || undefined,
        result: result || undefined,
        anomaly_only: anomalyOnly,
        from_ts: fromTs,
        to_ts: toTs,
        limit: 100,
      }),
      adminApi.listIngestRuns(50),
    ])
      .then(([auditRows, ingestRows]) => {
        if (active) {
          setLogs(auditRows);
          setIngestRuns(ingestRows);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải Audit Log hoặc lịch sử EHR.");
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
  }, [q, action, result, anomalyOnly, fromLocal, toLocal]);

  return (
    <div className="space-y-6">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Audit Log và Nạp dữ liệu EHR</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Nhật ký bất biến chỉ ghi nhận mã kỹ thuật đã lọc sạch, tuyệt đối không chứa thông tin
            nhận dạng người bệnh.
          </p>
        </div>

        <div className="admin-toolbar-actions">
          <button type="button" className="secondary-button" onClick={() => void reload()}>
            Làm mới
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

      <section className="admin-card space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <input
            type="search"
            className="field-input"
            aria-label="Tìm trong Audit Log"
            placeholder="Tìm tác nhân, SYN-..., tài nguyên..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <input
            type="text"
            className="field-input"
            aria-label="Lọc mã hành động"
            placeholder="Hành động (ví dụ: LOGIN)"
            value={action}
            onChange={(e) => setAction(e.target.value)}
          />
          <select
            aria-label="Lọc kết quả"
            className="field-select"
            value={result}
            onChange={(e) => setResult(e.target.value)}
          >
            <option value="">Tất cả kết quả</option>
            <option value="SUCCESS">Thành công</option>
            <option value="DENIED">Từ chối</option>
            <option value="FAIL">Không đạt</option>
          </select>
          <input
            type="datetime-local"
            aria-label="Từ thời điểm"
            className="field-input tabular-nums"
            value={fromLocal}
            onChange={(e) => setFromLocal(e.target.value)}
          />
          <input
            type="datetime-local"
            aria-label="Đến thời điểm"
            className="field-input tabular-nums"
            value={toLocal}
            onChange={(e) => setToLocal(e.target.value)}
          />
        </div>

        <label className="inline-flex items-center gap-2 text-sm font-medium cursor-pointer">
          <input
            type="checkbox"
            checked={anomalyOnly}
            onChange={(e) => setAnomalyOnly(e.target.checked)}
          />
          <span>Chỉ hiển thị cảnh báo truy cập bất thường</span>
        </label>

        {loading ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Đang tải Audit Log...
          </p>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Thời điểm (UTC+7)</th>
                  <th>Tác nhân</th>
                  <th>Hành động</th>
                  <th>Kết quả</th>
                  <th>Mã hồ sơ</th>
                  <th>Chi tiết kỹ thuật</th>
                  <th>Thời lượng</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((row) => (
                  <tr key={row.id}>
                    <td className="tabular-nums text-xs">{formatDateTimeFullVn(row.ts)}</td>
                    <td className="font-semibold">
                      {row.username || (row.user_id ? `USR-${row.user_id}` : "Hệ thống")}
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
                    <td className="font-bold tabular-nums">{row.patient_id || "—"}</td>
                    <td className="font-mono text-xs">{row.detail || row.resource || "—"}</td>
                    <td className="tabular-nums text-xs">{formatDurationVn(row.duration_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="admin-card space-y-3">
        <h2 className="text-lg font-bold">Lịch sử nạp gói dữ liệu EHR</h2>
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>Phiên nạp</th>
                <th>Mã hồ sơ</th>
                <th>Nguồn tệp</th>
                <th>Trạng thái</th>
                <th>Số tài nguyên</th>
                <th>Thời điểm</th>
              </tr>
            </thead>
            <tbody>
              {ingestRuns.map((run) => (
                <tr key={run.id}>
                  <td className="tabular-nums font-semibold">#{run.id}</td>
                  <td className="font-bold tabular-nums">{run.patient_id || "—"}</td>
                  <td className="font-mono text-xs">{run.source_file}</td>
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
                  <td className="tabular-nums text-xs">{formatDateTimeFullVn(run.started_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
