"use client";

import { useEffect, useState } from "react";
import { doctorApi, type PhiRequestOut } from "@/lib/api";
import { formatDateTimeVn } from "@/lib/format";

function statusMeta(status: string): { label: string; cls: string } {
  switch (status) {
    case "PENDING_APPROVAL":
      return { label: "Chờ phê duyệt", cls: "badge badge-warning" };
    case "ACTIVE":
      return { label: "Đang hiệu lực", cls: "badge badge-success" };
    case "REJECTED":
      return { label: "Đã từ chối", cls: "badge badge-critical" };
    case "EXPIRED":
      return { label: "Đã hết hạn", cls: "badge badge-info" };
    case "REVOKED":
      return { label: "Đã thu hồi", cls: "badge badge-critical" };
    default:
      return { label: "Đang xử lý", cls: "badge badge-info" };
  }
}

export function DoctorPhiApprovals() {
  const [requests, setRequests] = useState<PhiRequestOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const rows = await doctorApi.listDoctorPhiRequests();
      setRequests(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    doctorApi
      .listDoctorPhiRequests()
      .then((rows) => {
        if (active) {
          setRequests(rows);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu.");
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

  async function handleDecision(id: number, approve: boolean) {
    setBusyId(id);
    setError(null);
    try {
      await doctorApi.decidePhiRequest(id, approve, notes[id]);
      await load();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể cập nhật quyết định phê duyệt.",
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleRevoke(id: number) {
    setBusyId(id);
    setError(null);
    try {
      await doctorApi.revokePhiRequest(id, notes[id]);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thu hồi quyền truy cập.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Phê duyệt truy cập khẩn cấp</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Xử lý các yêu cầu mở khóa tạm thời đối với hồ sơ người bệnh mà bạn giữ quyền phê duyệt.
          </p>
        </div>
        <div className="admin-toolbar-actions">
          <button type="button" className="secondary-button" onClick={() => void load()}>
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

      {loading ? (
        <div className="card text-center py-8 text-sm" style={{ color: "var(--text-muted)" }}>
          Đang tải danh sách yêu cầu...
        </div>
      ) : requests.length === 0 ? (
        <div className="card text-center py-8 text-sm" style={{ color: "var(--text-muted)" }}>
          Hiện không có yêu cầu truy cập khẩn cấp nào trong phạm vi phụ trách.
        </div>
      ) : (
        <div className="space-y-3">
          {requests.map((req) => {
            const meta = statusMeta(req.status);
            const isPending = req.status === "PENDING_APPROVAL";
            const isActive = req.status === "ACTIVE";

            return (
              <article key={req.id} className="card space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold tabular-nums">{req.incident_code}</span>
                    <span className="badge badge-info tabular-nums">{req.patient_id}</span>
                    <span className={meta.cls}>{meta.label}</span>
                  </div>
                  <span className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                    Tạo lúc: {formatDateTimeVn(req.created_at)} • Thời lượng: {req.duration_minutes}{" "}
                    phút
                  </span>
                </div>

                <div className="text-sm space-y-1">
                  <p>
                    <span className="font-semibold">Người yêu cầu:</span>{" "}
                    {req.requester_username || `Tài khoản #${req.requester_id}`}
                  </p>
                  <p>
                    <span className="font-semibold">Lý do:</span> {req.reason}
                  </p>
                  {req.expires_at && (
                    <p className="tabular-nums">
                      <span className="font-semibold">Hết hạn lúc:</span>{" "}
                      {formatDateTimeVn(req.expires_at)}
                    </p>
                  )}
                </div>

                {(isPending || isActive) && (
                  <div className="flex flex-col sm:flex-row gap-2 pt-2">
                    <input
                      type="text"
                      className="field-input flex-1"
                      placeholder="Ghi chú quyết định (không bắt buộc)..."
                      value={notes[req.id] ?? ""}
                      onChange={(e) =>
                        setNotes((prev) => ({ ...prev, [req.id]: e.target.value }))
                      }
                    />
                    {isPending && (
                      <>
                        <button
                          type="button"
                          disabled={busyId === req.id}
                          className="primary-button"
                          onClick={() => void handleDecision(req.id, true)}
                        >
                          Chấp thuận
                        </button>
                        <button
                          type="button"
                          disabled={busyId === req.id}
                          className="danger-button"
                          onClick={() => void handleDecision(req.id, false)}
                        >
                          Từ chối
                        </button>
                      </>
                    )}
                    {isActive && (
                      <button
                        type="button"
                        disabled={busyId === req.id}
                        className="danger-button"
                        onClick={() => void handleRevoke(req.id)}
                      >
                        Thu hồi ngay
                      </button>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
