"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { adminApi } from "@/lib/admin-api";
import { getCachedUser, type AuthUser, type UserRole } from "@/lib/auth";

export function AdminUsersPanel() {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState("");

  // Create user modal
  const [createOpen, setCreateOpen] = useState(false);
  const [newUsername, setNewUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newFullName, setNewFullName] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("DOCTOR");
  const [newPractitionerId, setNewPractitionerId] = useState("");
  const [creating, setCreating] = useState(false);

  const currentAdmin = getCachedUser();
  const activeAdminsCount = users.filter((u) => u.role === "ADMIN" && u.is_active).length;

  async function loadUsers() {
    setLoading(true);
    setError(null);
    try {
      const rows = await adminApi.listUsers({
        q: q.trim() || undefined,
        role: roleFilter || undefined,
        is_active: activeFilter || undefined,
      });
      setUsers(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách tài khoản.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    adminApi
      .listUsers({
        q: q.trim() || undefined,
        role: roleFilter || undefined,
        is_active: activeFilter || undefined,
      })
      .then((rows) => {
        if (active) {
          setUsers(rows);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải danh sách tài khoản.");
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
  }, [q, roleFilter, activeFilter]);

  async function handleCreateUser(e: FormEvent) {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await adminApi.createUser({
        username: newUsername.trim(),
        password: newPassword,
        full_name: newFullName.trim(),
        role: newRole,
        practitioner_id: newPractitionerId.trim() || null,
      });
      setCreateOpen(false);
      setNewUsername("");
      setNewPassword("");
      setNewFullName("");
      setNewPractitionerId("");
      setNotice(`Đã tạo tài khoản ${created.username} thành công.`);
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo tài khoản mới.");
    } finally {
      setCreating(false);
    }
  }

  async function handleToggleActive(target: AuthUser) {
    setError(null);
    setNotice(null);
    try {
      const updated = await adminApi.updateUser(target.id, { is_active: !target.is_active });
      setNotice(
        updated.is_active
          ? `Đã mở khóa tài khoản ${updated.username}.`
          : `Đã khóa tài khoản ${updated.username} và vô hiệu hóa phiên đăng nhập.`,
      );
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật trạng thái tài khoản.");
    }
  }

  async function handleRevokeSessions(target: AuthUser) {
    setError(null);
    setNotice(null);
    try {
      await adminApi.revokeUserSessions(target.id);
      setNotice(`Đã thu hồi toàn bộ phiên đăng nhập của ${target.username}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thu hồi phiên đăng nhập.");
    }
  }

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Quản lý người dùng và phân công</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Quản lý tài khoản bác sĩ, quản trị viên, trạng thái kích hoạt và điều chỉnh phân công
            điều trị.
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
            Tạo tài khoản mới
          </button>
          <button type="button" className="secondary-button" onClick={() => void loadUsers()}>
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
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <input
            type="search"
            className="field-input"
            aria-label="Tìm tài khoản"
            placeholder="Tìm theo tên đăng nhập, họ tên, mã USR-..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select
            aria-label="Lọc theo vai trò"
            className="field-select"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
          >
            <option value="">Tất cả vai trò</option>
            <option value="DOCTOR">Bác sĩ</option>
            <option value="ADMIN">Quản trị viên</option>
          </select>
          <select
            aria-label="Lọc theo trạng thái"
            className="field-select"
            value={activeFilter}
            onChange={(e) => setActiveFilter(e.target.value)}
          >
            <option value="">Tất cả trạng thái</option>
            <option value="true">Đang hoạt động</option>
            <option value="false">Đã khóa</option>
          </select>
        </div>

        {loading ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Đang tải danh sách tài khoản...
          </p>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Mã</th>
                  <th>Tên đăng nhập</th>
                  <th>Họ và tên</th>
                  <th>Vai trò</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const isSelf = currentAdmin?.id === u.id;
                  const isSoleActiveAdmin =
                    u.role === "ADMIN" && u.is_active && activeAdminsCount <= 1;
                  const lockDisabled = u.is_active && (isSelf || isSoleActiveAdmin);
                  const disabledHint = isSelf
                    ? "Không thể tự khóa tài khoản đang đăng nhập."
                    : isSoleActiveAdmin
                      ? "Không thể khóa quản trị viên hoạt động duy nhất."
                      : undefined;

                  return (
                    <tr key={u.id}>
                      <td className="tabular-nums font-semibold">USR-{u.id}</td>
                      <td className="font-bold">{u.username}</td>
                      <td>{u.full_name}</td>
                      <td>
                        <span className={u.role === "ADMIN" ? "badge badge-warning" : "badge badge-info"}>
                          {u.role === "ADMIN" ? "Quản trị viên" : "Bác sĩ"}
                        </span>
                      </td>
                      <td>
                        <span className={u.is_active ? "badge badge-success" : "badge badge-critical"}>
                          {u.is_active ? "Hoạt động" : "Đã khóa"}
                        </span>
                      </td>
                      <td>
                        <div className="flex flex-wrap gap-2">
                          <Link href={`/admin/users/${u.id}`} className="secondary-button">
                            Chi tiết & Phân công
                          </Link>
                          <button
                            type="button"
                            disabled={lockDisabled}
                            title={disabledHint}
                            className={u.is_active ? "danger-button" : "primary-button"}
                            onClick={() => void handleToggleActive(u)}
                          >
                            {u.is_active ? "Khóa tài khoản" : "Mở khóa"}
                          </button>
                          <button
                            type="button"
                            className="secondary-button"
                            onClick={() => void handleRevokeSessions(u)}
                          >
                            Thu hồi phiên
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
          aria-labelledby="create-user-title"
        >
          <div className="card max-w-md w-full space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 id="create-user-title" className="text-lg font-bold">
                Tạo tài khoản người dùng mới
              </h2>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setCreateOpen(false)}
              >
                Đóng
              </button>
            </div>

            <form onSubmit={handleCreateUser} className="space-y-3">
              <div>
                <label htmlFor="cu-username" className="block text-sm font-semibold mb-1">
                  Tên đăng nhập
                </label>
                <input
                  id="cu-username"
                  type="text"
                  required
                  minLength={3}
                  className="field-input"
                  value={newUsername}
                  onChange={(e) => setNewUsername(e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="cu-fullname" className="block text-sm font-semibold mb-1">
                  Họ và tên hiển thị
                </label>
                <input
                  id="cu-fullname"
                  type="text"
                  required
                  className="field-input"
                  value={newFullName}
                  onChange={(e) => setNewFullName(e.target.value)}
                />
              </div>

              <div>
                <label htmlFor="cu-role" className="block text-sm font-semibold mb-1">
                  Vai trò
                </label>
                <select
                  id="cu-role"
                  className="field-select"
                  value={newRole}
                  onChange={(e) =>
                    setNewRole(e.target.value === "ADMIN" ? "ADMIN" : "DOCTOR")
                  }
                >
                  <option value="DOCTOR">Bác sĩ</option>
                  <option value="ADMIN">Quản trị viên</option>
                </select>
              </div>

              {newRole === "DOCTOR" && (
                <div>
                  <label htmlFor="cu-practitioner" className="block text-sm font-semibold mb-1">
                    Mã hành nghề (tùy chọn)
                  </label>
                  <input
                    id="cu-practitioner"
                    type="text"
                    className="field-input"
                    value={newPractitionerId}
                    onChange={(e) => setNewPractitionerId(e.target.value)}
                    placeholder="Ví dụ: pr-minh"
                  />
                </div>
              )}

              <div>
                <label htmlFor="cu-password" className="block text-sm font-semibold mb-1">
                  Mật khẩu (tối thiểu 8 ký tự, tối đa 72 byte)
                </label>
                <input
                  id="cu-password"
                  type="password"
                  required
                  minLength={8}
                  className="field-input"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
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
                  {creating ? "Đang tạo..." : "Tạo tài khoản"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
