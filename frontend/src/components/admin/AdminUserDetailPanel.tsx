"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  adminApi,
  type AdminPatientOptionOut,
  type AssignmentOut,
} from "@/lib/admin-api";
import { getCachedUser, type AuthUser, type UserRole } from "@/lib/auth";
import { formatDateTimeVn } from "@/lib/format";

export function AdminUserDetailPanel({ userId }: { userId: number }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [assignments, setAssignments] = useState<AssignmentOut[]>([]);
  const [patientOptions, setPatientOptions] = useState<AdminPatientOptionOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // New assignment form
  const [patientId, setPatientId] = useState("SYN-001");
  const [canApprove, setCanApprove] = useState(false);
  const [reason, setReason] = useState("Phân công điều trị theo lịch trực");
  const [expiresLocal, setExpiresLocal] = useState("");
  const [saving, setSaving] = useState(false);

  const currentAdmin = getCachedUser();

  async function reload() {
    setLoading(true);
    setError(null);
    try {
      const [u, assignRows, opts] = await Promise.all([
        adminApi.getUser(userId),
        adminApi.listAssignments({ doctor_id: userId }),
        adminApi.listPatientOptions(),
      ]);
      setUser(u);
      setAssignments(assignRows);
      setPatientOptions(opts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải thông tin tài khoản.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([
      adminApi.getUser(userId),
      adminApi.listAssignments({ doctor_id: userId }),
      adminApi.listPatientOptions(),
    ])
      .then(([u, assignRows, opts]) => {
        if (active) {
          setUser(u);
          setAssignments(assignRows);
          setPatientOptions(opts);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải thông tin tài khoản.");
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
  }, [userId]);

  async function handleRoleChange(nextRole: UserRole) {
    if (!user) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      const updated = await adminApi.updateUser(user.id, { role: nextRole });
      setUser(updated);
      setNotice("Đã cập nhật vai trò và thu hồi các phiên đăng nhập cũ.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật vai trò.");
    }
  }

  async function handleCreateAssignment(e: FormEvent) {
    e.preventDefault();
    if (!user) {
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const expiresIso = expiresLocal ? new Date(expiresLocal).toISOString() : null;
      await adminApi.createAssignment({
        doctor_id: user.id,
        patient_id: patientId,
        can_approve: canApprove,
        reason: reason.trim(),
        expires_at: expiresIso,
      });
      setNotice(`Đã cấp phân công hồ sơ ${patientId}.`);
      setExpiresLocal("");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo phân công điều trị.");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleApprove(item: AssignmentOut) {
    setError(null);
    setNotice(null);
    try {
      await adminApi.updateAssignment(item.id, { can_approve: !item.can_approve });
      setNotice(`Đã cập nhật quyền phê duyệt cho phân công #${item.id}.`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật phân công.");
    }
  }

  async function handleRevoke(item: AssignmentOut) {
    setError(null);
    setNotice(null);
    try {
      await adminApi.revokeAssignment(item.id);
      setNotice(`Đã thu hồi phân công hồ sơ ${item.patient_id}.`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thu hồi phân công.");
    }
  }

  if (loading) {
    return (
      <div className="card text-center py-8 text-sm" style={{ color: "var(--text-muted)" }}>
        Đang tải chi tiết tài khoản...
      </div>
    );
  }

  if (!user) {
    return (
      <div className="card space-y-3">
        <p className="text-sm">{error ?? "Không tìm thấy tài khoản."}</p>
        <Link href="/admin/users" className="secondary-button">
          Quay lại danh sách tài khoản
        </Link>
      </div>
    );
  }

  const isSelf = currentAdmin?.id === user.id;

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">
            {user.full_name} ({user.username})
          </h1>
          <p className="text-sm mt-1 tabular-nums" style={{ color: "var(--text-secondary)" }}>
            Mã tài khoản: USR-{user.id} • Vai trò:{" "}
            {user.role === "ADMIN" ? "Quản trị viên" : "Bác sĩ"} • Trạng thái:{" "}
            {user.is_active ? "Đang hoạt động" : "Đã khóa"}
          </p>
        </div>
        <div className="admin-toolbar-actions">
          <Link href="/admin/users" className="secondary-button">
            Danh sách tài khoản
          </Link>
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

      <section className="admin-card space-y-3">
        <h2 className="text-lg font-bold">Điều chỉnh vai trò</h2>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={isSelf || user.role === "DOCTOR"}
            title={isSelf ? "Không thể tự thay đổi vai trò của chính mình." : undefined}
            className={user.role === "DOCTOR" ? "primary-button" : "secondary-button"}
            onClick={() => void handleRoleChange("DOCTOR")}
          >
            Bác sĩ
          </button>
          <button
            type="button"
            disabled={isSelf || user.role === "ADMIN"}
            title={isSelf ? "Tài khoản đang mang vai trò quản trị viên." : undefined}
            className={user.role === "ADMIN" ? "primary-button" : "secondary-button"}
            onClick={() => void handleRoleChange("ADMIN")}
          >
            Quản trị viên
          </button>
        </div>
      </section>

      {user.role === "DOCTOR" && (
        <div className="summary-grid">
          <section className="admin-card space-y-3">
            <h2 className="text-lg font-bold">Danh sách phân công điều trị</h2>
            {assignments.length === 0 ? (
              <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                Bác sĩ này chưa có phân công nào.
              </p>
            ) : (
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Mã hồ sơ</th>
                      <th>Phê duyệt PHI</th>
                      <th>Hạn hiệu lực</th>
                      <th>Trạng thái</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {assignments.map((item) => (
                      <tr key={item.id}>
                        <td className="font-bold tabular-nums">{item.patient_id}</td>
                        <td>
                          <span
                            className={item.can_approve ? "badge badge-success" : "badge badge-info"}
                          >
                            {item.can_approve ? "Có quyền duyệt" : "Thường"}
                          </span>
                        </td>
                        <td className="tabular-nums text-xs">
                          {item.expires_at ? formatDateTimeVn(item.expires_at) : "Không giới hạn"}
                        </td>
                        <td>
                          <span
                            className={item.is_active ? "badge badge-success" : "badge badge-critical"}
                          >
                            {item.is_active ? "Hiệu lực" : "Hết hạn / Thu hồi"}
                          </span>
                        </td>
                        <td>
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              disabled={!item.is_active}
                              title={!item.is_active ? "Phân công đã hết hạn hoặc thu hồi." : undefined}
                              className="secondary-button"
                              onClick={() => void handleToggleApprove(item)}
                            >
                              {item.can_approve ? "Tắt quyền duyệt" : "Bật quyền duyệt"}
                            </button>
                            <button
                              type="button"
                              disabled={!item.is_active}
                              title={!item.is_active ? "Phân công đã hết hạn hoặc thu hồi." : undefined}
                              className="danger-button"
                              onClick={() => void handleRevoke(item)}
                            >
                              Thu hồi
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="admin-card space-y-3">
            <h2 className="text-lg font-bold">Cấp phân công mới</h2>
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>
              Nguyên tắc bốn mắt: quản trị viên tạo tài khoản bác sĩ sẽ không thể tự bật quyền phê
              duyệt PHI cho chính bác sĩ đó.
            </p>
            <form onSubmit={handleCreateAssignment} className="space-y-3">
              <div>
                <label htmlFor="assign-patient" className="block text-sm font-semibold mb-1">
                  Mã hồ sơ (ẩn danh)
                </label>
                <select
                  id="assign-patient"
                  className="field-select tabular-nums"
                  value={patientId}
                  onChange={(e) => setPatientId(e.target.value)}
                >
                  {patientOptions.map((opt) => (
                    <option key={opt.patient_id} value={opt.patient_id}>
                      {opt.patient_id} ({opt.active_doctors.length} bác sĩ đang phụ trách)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="assign-expires" className="block text-sm font-semibold mb-1">
                  Thời hạn kết thúc (UTC+7, bỏ trống nếu không giới hạn)
                </label>
                <input
                  id="assign-expires"
                  type="datetime-local"
                  className="field-input tabular-nums"
                  value={expiresLocal}
                  onChange={(e) => setExpiresLocal(e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="assign-reason" className="block text-sm font-semibold mb-1">
                  Lý do phân công
                </label>
                <input
                  id="assign-reason"
                  type="text"
                  required
                  className="field-input"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </div>

              <label className="flex items-center gap-2 text-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={canApprove}
                  onChange={(e) => setCanApprove(e.target.checked)}
                />
                <span>Cho phép phê duyệt yêu cầu PHI khẩn cấp</span>
              </label>

              <button
                type="submit"
                disabled={saving || !user.is_active}
                title={!user.is_active ? "Không thể phân công cho tài khoản đang khóa." : undefined}
                className="primary-button w-full"
              >
                {saving ? "Đang lưu phân công..." : "Cấp phân công"}
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
