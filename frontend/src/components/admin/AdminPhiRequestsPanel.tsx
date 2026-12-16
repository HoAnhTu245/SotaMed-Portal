"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  adminApi,
  type AdminPhiRequestOut,
  type PhiScopeOut,
} from "@/lib/admin-api";
import { formatPhiStatusLabel } from "@/lib/admin-source";
import { getCachedUser } from "@/lib/auth";
import { formatDateTimeVn } from "@/lib/format";
import { computeRemainingSeconds, evaluatePhiScopeGuard } from "@/lib/phi-scope-guard";

const PHI_RESOURCE_TYPES = [
  "Patient",
  "Condition",
  "Observation",
  "MedicationRequest",
  "Encounter",
  "DocumentReference",
];

function badgeClassForPhi(status: string): string {
  switch (status) {
    case "ACTIVE":
      return "badge badge-success";
    case "PENDING_APPROVAL":
      return "badge badge-warning";
    case "REJECTED":
    case "REVOKED":
      return "badge badge-critical";
    default:
      return "badge badge-info";
  }
}

export function AdminPhiRequestsPanel() {
  const [requests, setRequests] = useState<AdminPhiRequestOut[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [approveMinutes, setApproveMinutes] = useState<Record<number, number>>({});

  // Create modal
  const [createOpen, setCreateOpen] = useState(false);
  const [patientId, setPatientId] = useState("SYN-001");
  const [incidentCode, setIncidentCode] = useState("");
  const [durationMinutes, setDurationMinutes] = useState(60);
  const [resources, setResources] = useState<string[]>(["Patient", "Condition"]);
  const [reason, setReason] = useState("");
  const [creating, setCreating] = useState(false);

  // Zero-PHI Scope Drawer
  const [scopeRequestId, setScopeRequestId] = useState<number | null>(null);
  const [scopeData, setScopeData] = useState<PhiScopeOut | null>(null);
  const [scopeStatus, setScopeStatus] = useState<"active" | "expired" | "denied">("active");
  const [scopeError, setScopeError] = useState<string | null>(null);
  const [remainingSec, setRemainingSec] = useState<number | null>(null);

  const currentAdmin = getCachedUser();

  async function reload() {
    setLoading(true);
    setError(null);
    try {
      const rows = await adminApi.listPhiRequests({
        status: statusFilter || undefined,
        q: q.trim() || undefined,
      });
      setRequests(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu PHI.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    adminApi
      .listPhiRequests({
        status: statusFilter || undefined,
        q: q.trim() || undefined,
      })
      .then((rows) => {
        if (active) {
          setRequests(rows);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải danh sách yêu cầu PHI.");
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
  }, [statusFilter, q]);

  // Scope visible polling + client countdown timer
  useEffect(() => {
    if (scopeRequestId === null) {
      return;
    }
    let active = true;
    let stopped = false;

    const pollScope = () => {
      if (stopped || document.visibilityState === "hidden") {
        return;
      }
      adminApi
        .getPhiScope(scopeRequestId)
        .then((res) => {
          if (!active) {
            return;
          }
          const guard = evaluatePhiScopeGuard({
            status: res.status,
            expiresAt: res.expires_at,
          });
          setScopeData(res);
          setScopeStatus(guard.state);
          setRemainingSec(computeRemainingSeconds(res.expires_at));
          if (guard.shouldStopPolling) {
            stopped = true;
          }
        })
        .catch((err) => {
          if (!active) {
            return;
          }
          const httpStatus =
            err instanceof Error && "status" in err ? (err as { status: number }).status : 403;
          const guard = evaluatePhiScopeGuard({
            status: "REVOKED",
            expiresAt: null,
            httpStatus,
          });
          setScopeStatus(guard.state);
          setScopeError(err instanceof Error ? err.message : "Phạm vi PHI không còn hiệu lực.");
          stopped = true;
        });
    };

    pollScope();
    const pollTimer = window.setInterval(pollScope, 10_000);
    const tickTimer = window.setInterval(() => {
      if (!active || !scopeData?.expires_at) {
        return;
      }
      const rem = computeRemainingSeconds(scopeData.expires_at);
      setRemainingSec(rem);
      if (rem !== null && rem <= 0) {
        setScopeStatus("expired");
        stopped = true;
      }
    }, 1000);

    return () => {
      active = false;
      window.clearInterval(pollTimer);
      window.clearInterval(tickTimer);
    };
  }, [scopeRequestId, scopeData?.expires_at]);

  function openScopeDrawer(reqId: number) {
    setScopeData(null);
    setScopeError(null);
    setScopeStatus("active");
    setRemainingSec(null);
    setScopeRequestId(reqId);
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      await adminApi.createPhiRequest({
        patient_id: patientId.trim().toUpperCase(),
        incident_code: incidentCode.trim() || undefined,
        reason: reason.trim(),
        resources,
        duration_minutes: durationMinutes,
      });
      setCreateOpen(false);
      setIncidentCode("");
      setReason("");
      setNotice("Đã tạo yêu cầu truy cập PHI khẩn cấp.");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo yêu cầu PHI.");
    } finally {
      setCreating(false);
    }
  }

  async function handleApprove(req: AdminPhiRequestOut) {
    setError(null);
    setNotice(null);
    try {
      const mins = approveMinutes[req.id] ?? req.duration_minutes;
      await adminApi.approvePhiRequest(req.id, { duration_minutes: mins });
      setNotice(`Đã phê duyệt yêu cầu ${req.incident_code} (${mins} phút).`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể phê duyệt yêu cầu PHI.");
    }
  }

  async function handleReject(req: AdminPhiRequestOut) {
    setError(null);
    setNotice(null);
    try {
      await adminApi.rejectPhiRequest(req.id, "Từ chối bởi quản trị viên");
      setNotice(`Đã từ chối yêu cầu ${req.incident_code}.`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể từ chối yêu cầu PHI.");
    }
  }

  async function handleRevoke(req: AdminPhiRequestOut) {
    setError(null);
    setNotice(null);
    try {
      await adminApi.revokePhiRequest(req.id, "Thu hồi bởi quản trị viên");
      setNotice(`Đã thu hồi yêu cầu ${req.incident_code}.`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thu hồi yêu cầu PHI.");
    }
  }

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Quản lý yêu cầu truy cập PHI</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Theo dõi yêu cầu mở khóa khẩn cấp, phê duyệt hoặc thu hồi với thời hạn UTC+7 và kiểm
            tra phạm vi tài nguyên không lộ dữ liệu lâm sàng.
          </p>
        </div>

        <div className="admin-toolbar-actions">
          <button
            type="button"
            className="primary-button"
            onClick={() => {
              setError(null);
              setCreateOpen(true);
            }}
          >
            Tạo yêu cầu PHI khẩn cấp
          </button>
          <button type="button" className="secondary-button" onClick={() => void reload()}>
            Làm mới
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

      <div className="admin-card space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <input
            type="search"
            className="field-input"
            aria-label="Tìm yêu cầu PHI"
            placeholder="Tìm theo mã sự cố hoặc mã hồ sơ (SYN-...)..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select
            aria-label="Lọc theo trạng thái"
            className="field-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">Tất cả trạng thái</option>
            <option value="PENDING_APPROVAL">Chờ phê duyệt</option>
            <option value="ACTIVE">Đang hiệu lực</option>
            <option value="EXPIRED">Đã hết hạn</option>
            <option value="REJECTED">Đã từ chối</option>
            <option value="REVOKED">Đã thu hồi</option>
          </select>
        </div>

        {loading ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Đang tải danh sách yêu cầu PHI...
          </p>
        ) : requests.length === 0 ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Không có yêu cầu PHI nào phù hợp.
          </p>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Mã sự cố</th>
                  <th>Mã hồ sơ</th>
                  <th>Người yêu cầu</th>
                  <th>Phạm vi</th>
                  <th>Thời hạn</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {requests.map((req) => {
                  const isOwn = currentAdmin?.id === req.requester_id;
                  const canDecide = req.status === "PENDING_APPROVAL" && !isOwn;
                  const canRevoke =
                    req.status === "PENDING_APPROVAL" || req.status === "ACTIVE";
                  const canViewScope = req.status === "ACTIVE" && isOwn;

                  return (
                    <tr key={req.id}>
                      <td className="font-bold tabular-nums">{req.incident_code}</td>
                      <td className="font-bold tabular-nums">{req.patient_id}</td>
                      <td>
                        <div className="font-semibold">
                          {req.requester_username || `#${req.requester_id}`}
                        </div>
                        <div className="text-xs" style={{ color: "var(--text-muted)" }}>
                          {req.requester_role === "ADMIN" ? "Quản trị viên" : "Bác sĩ"}
                        </div>
                      </td>
                      <td className="text-xs">{req.resources.join(", ")}</td>
                      <td className="tabular-nums text-xs">
                        <div>{req.duration_minutes} phút</div>
                        {req.expires_at && (
                          <div style={{ color: "var(--text-muted)" }}>
                            Hết hạn: {formatDateTimeVn(req.expires_at)}
                          </div>
                        )}
                      </td>
                      <td>
                        <span className={badgeClassForPhi(req.status)}>
                          {formatPhiStatusLabel(req.status)}
                        </span>
                      </td>
                      <td>
                        <div className="flex flex-wrap items-center gap-2">
                          {req.status === "PENDING_APPROVAL" && (
                            <>
                              <input
                                type="number"
                                min={15}
                                max={480}
                                aria-label={`Thời lượng duyệt cho ${req.incident_code}`}
                                className="field-input tabular-nums"
                                style={{ width: 88 }}
                                value={approveMinutes[req.id] ?? req.duration_minutes}
                                onChange={(e) =>
                                  setApproveMinutes((prev) => ({
                                    ...prev,
                                    [req.id]: Number(e.target.value),
                                  }))
                                }
                              />
                              <button
                                type="button"
                                disabled={!canDecide}
                                title={
                                  isOwn
                                    ? "Không thể tự phê duyệt yêu cầu do chính bạn tạo."
                                    : undefined
                                }
                                className="primary-button"
                                onClick={() => void handleApprove(req)}
                              >
                                Duyệt
                              </button>
                              <button
                                type="button"
                                disabled={!canDecide}
                                title={
                                  isOwn
                                    ? "Không thể tự từ chối yêu cầu do chính bạn tạo."
                                    : undefined
                                }
                                className="danger-button"
                                onClick={() => void handleReject(req)}
                              >
                                Từ chối
                              </button>
                            </>
                          )}
                          {canRevoke && (
                            <button
                              type="button"
                              className="danger-button"
                              onClick={() => void handleRevoke(req)}
                            >
                              Thu hồi
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={!canViewScope}
                            title={
                              !isOwn
                                ? "Chỉ người tạo yêu cầu đang hiệu lực mới được xem phạm vi metadata."
                                : req.status !== "ACTIVE"
                                  ? "Yêu cầu chưa được duyệt hoặc đã hết hiệu lực."
                                  : undefined
                            }
                            className="secondary-button"
                            onClick={() => openScopeDrawer(req.id)}
                          >
                            Xem phạm vi
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: "rgba(9, 30, 66, 0.55)" }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-phi-title"
        >
          <div className="card max-w-lg w-full space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 id="create-phi-title" className="text-lg font-bold">
                Tạo yêu cầu truy cập PHI khẩn cấp
              </h2>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setCreateOpen(false)}
              >
                Đóng
              </button>
            </div>

            <form onSubmit={handleCreate} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="phi-pid" className="block text-sm font-semibold mb-1">
                    Mã hồ sơ (SYN-...)
                  </label>
                  <input
                    id="phi-pid"
                    type="text"
                    required
                    className="field-input"
                    value={patientId}
                    onChange={(e) => setPatientId(e.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="phi-inc" className="block text-sm font-semibold mb-1">
                    Mã sự cố (tùy chọn)
                  </label>
                  <input
                    id="phi-inc"
                    type="text"
                    className="field-input"
                    value={incidentCode}
                    onChange={(e) => setIncidentCode(e.target.value)}
                    placeholder="Tự sinh nếu để trống"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="phi-dur" className="block text-sm font-semibold mb-1">
                  Thời lượng hiệu lực (15–480 phút)
                </label>
                <input
                  id="phi-dur"
                  type="number"
                  min={15}
                  max={480}
                  required
                  className="field-input tabular-nums"
                  value={durationMinutes}
                  onChange={(e) => setDurationMinutes(Number(e.target.value))}
                />
              </div>

              <div>
                <span className="block text-sm font-semibold mb-1">Loại tài nguyên được phép xem</span>
                <div className="grid grid-cols-2 gap-2">
                  {PHI_RESOURCE_TYPES.map((rt) => (
                    <label
                      key={rt}
                      className="flex items-center gap-2 text-xs p-2 rounded-lg cursor-pointer"
                      style={{
                        background: "var(--bg-subtle)",
                        border: "1px solid var(--border-subtle)",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={resources.includes(rt)}
                        onChange={() =>
                          setResources((prev) =>
                            prev.includes(rt) ? prev.filter((x) => x !== rt) : [...prev, rt],
                          )
                        }
                      />
                      <span>{rt}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label htmlFor="phi-reason" className="block text-sm font-semibold mb-1">
                  Lý do xử lý sự cố
                </label>
                <textarea
                  id="phi-reason"
                  required
                  className="field-textarea"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setCreateOpen(false)}
                >
                  Hủy
                </button>
                <button type="submit" disabled={creating} className="primary-button">
                  {creating ? "Đang tạo..." : "Gửi yêu cầu"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {scopeRequestId !== null && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: "rgba(9, 30, 66, 0.55)" }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="phi-scope-title"
        >
          <div className="card max-w-3xl w-full max-h-[85vh] overflow-y-auto space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 id="phi-scope-title" className="text-lg font-bold">
                  Phạm vi dữ liệu PHI (Chỉ metadata — Không hiển thị nội dung gốc)
                </h2>
                {scopeData && (
                  <p className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                    Hồ sơ: {scopeData.patient_id} • Hết hạn:{" "}
                    {scopeData.expires_at ? formatDateTimeVn(scopeData.expires_at) : "—"}
                    {remainingSec !== null ? ` (Còn ${remainingSec} giây)` : ""}
                  </p>
                )}
              </div>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setScopeRequestId(null)}
              >
                Đóng
              </button>
            </div>

            {scopeStatus !== "active" || scopeError ? (
              <div
                role="alert"
                className="p-3 rounded-lg text-sm font-semibold"
                style={{
                  background: "var(--critical-bg)",
                  color: "var(--critical-fg)",
                  border: "1px solid var(--critical-border)",
                }}
              >
                {scopeError ?? "Quyền xem phạm vi PHI đã hết hạn hoặc bị thu hồi."}
              </div>
            ) : !scopeData ? (
              <p className="text-sm py-4 text-center" style={{ color: "var(--text-muted)" }}>
                Đang tải phạm vi metadata...
              </p>
            ) : (
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Loại tài nguyên</th>
                      <th>Mã tài nguyên</th>
                      <th>Phiên bản</th>
                      <th>Mã kỹ thuật</th>
                      <th>Thời điểm hiệu lực</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scopeData.resources.map((res) => (
                      <tr key={`${res.resource_type}-${res.resource_id}-${res.version_id}`}>
                        <td className="font-semibold">{res.resource_type}</td>
                        <td className="tabular-nums">{res.resource_id}</td>
                        <td className="tabular-nums">{res.version_id}</td>
                        <td className="font-mono text-xs">{res.code || "—"}</td>
                        <td className="tabular-nums text-xs">
                          {res.effective_at ? formatDateTimeVn(res.effective_at) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
