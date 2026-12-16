"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import { doctorApi, type PatientListItem, type PhiRequestOut } from "@/lib/api";
import { foldAccents, formatCalendarDate, formatDateTimeVn } from "@/lib/format";

type SummaryFilter = "all" | "unseen" | "none" | "confirmed";

const RESOURCE_SCOPE_OPTIONS = [
  { value: "Patient", label: "Thông tin hành chính cơ bản" },
  { value: "Condition", label: "Chẩn đoán và bệnh lý" },
  { value: "Observation", label: "Chỉ số xét nghiệm và sinh hiệu" },
  { value: "MedicationRequest", label: "Đơn thuốc điều trị" },
  { value: "Encounter", label: "Lịch sử lượt khám" },
  { value: "DocumentReference", label: "Tài liệu lâm sàng đính kèm" },
];

function summaryLabel(status: PatientListItem["summary_status"]): {
  text: string;
  badgeClass: string;
} {
  if (status === "confirmed") {
    return { text: "Đã xác nhận", badgeClass: "badge badge-success" };
  }
  if (status === "unseen") {
    return { text: "Chưa xem", badgeClass: "badge badge-warning" };
  }
  return { text: "Chưa có tóm tắt", badgeClass: "badge badge-info" };
}

function requestStatusLabel(status: string): string {
  switch (status) {
    case "PENDING_APPROVAL":
      return "Đang chờ duyệt";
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

export function PatientList() {
  const [patients, setPatients] = useState<PatientListItem[]>([]);
  const [myRequests, setMyRequests] = useState<PhiRequestOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<SummaryFilter>("all");

  // Break-glass request modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [reqPatientId, setReqPatientId] = useState("");
  const [reqReason, setReqReason] = useState("");
  const [reqDuration, setReqDuration] = useState(60);
  const [reqResources, setReqResources] = useState<string[]>(["Patient", "Condition"]);
  const [submitting, setSubmitting] = useState(false);
  const [reqMessage, setReqMessage] = useState<string | null>(null);
  const [reqError, setReqError] = useState<string | null>(null);

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const [patientRows, requestRows] = await Promise.all([
        doctorApi.listPatients(),
        doctorApi.listMyPhiRequests(),
      ]);
      setPatients(patientRows);
      setMyRequests(requestRows);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tải danh sách người bệnh.",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([doctorApi.listPatients(), doctorApi.listMyPhiRequests()])
      .then(([patientRows, requestRows]) => {
        if (active) {
          setPatients(patientRows);
          setMyRequests(requestRows);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Không thể tải danh sách người bệnh.",
          );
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

  const filtered = useMemo(() => {
    const foldedQuery = foldAccents(query);
    return patients.filter((item) => {
      if (filter !== "all" && item.summary_status !== filter) {
        return false;
      }
      if (!foldedQuery) {
        return true;
      }
      const haystack = foldAccents(`${item.id} ${item.full_name ?? ""}`);
      return haystack.includes(foldedQuery);
    });
  }, [patients, query, filter]);

  function toggleResource(value: string) {
    setReqResources((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value],
    );
  }

  async function submitBreakGlass(e: FormEvent) {
    e.preventDefault();
    setReqError(null);
    setReqMessage(null);
    if (reqResources.length === 0) {
      setReqError("Vui lòng chọn ít nhất một nhóm dữ liệu cần xem.");
      return;
    }
    setSubmitting(true);
    try {
      await doctorApi.requestBreakGlass({
        patient_id: reqPatientId.trim().toUpperCase(),
        reason: reqReason.trim(),
        resources: reqResources,
        duration_minutes: reqDuration,
      });
      setReqMessage("Đã gửi yêu cầu truy cập khẩn cấp. Vui lòng chờ phê duyệt.");
      setReqPatientId("");
      setReqReason("");
      setModalOpen(false);
      await loadAll();
    } catch (err) {
      setReqError(
        err instanceof Error ? err.message : "Không thể gửi yêu cầu truy cập khẩn cấp.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  const filterButtons: Array<{ key: SummaryFilter; label: string }> = [
    { key: "all", label: "Tất cả" },
    { key: "unseen", label: "Chưa xem" },
    { key: "none", label: "Chưa có tóm tắt" },
    { key: "confirmed", label: "Đã xác nhận" },
  ];

  return (
    <div className="space-y-5">
      <div className="admin-toolbar">
        <div>
          <h1 className="text-2xl font-bold">Danh sách người bệnh</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Hiển thị các hồ sơ thuộc phân công điều trị đang hiệu lực hoặc truy cập khẩn cấp được duyệt.
          </p>
        </div>

        <div className="admin-toolbar-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              setReqError(null);
              setModalOpen(true);
            }}
          >
            Yêu cầu truy cập khẩn cấp
          </button>
          <button type="button" className="secondary-button" onClick={() => void loadAll()}>
            Làm mới
          </button>
        </div>
      </div>

      {reqMessage && (
        <div
          role="status"
          className="p-3 rounded-lg text-sm font-medium"
          style={{
            background: "var(--success-bg)",
            color: "var(--success-fg)",
            border: "1px solid var(--success-border)",
          }}
        >
          {reqMessage}
        </div>
      )}

      <div className="card space-y-4">
        <div className="flex flex-col md:flex-row gap-3 md:items-center md:justify-between">
          <div className="flex-1 max-w-md">
            <label htmlFor="patient-search" className="sr-only">
              Tìm người bệnh theo mã hoặc họ tên
            </label>
            <input
              id="patient-search"
              type="search"
              className="field-input records-search-box"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Tìm theo mã hồ sơ hoặc họ tên..."
            />
          </div>

          <div className="flex flex-wrap gap-2" role="group" aria-label="Lọc trạng thái tóm tắt">
            {filterButtons.map((btn) => {
              const active = filter === btn.key;
              return (
                <button
                  key={btn.key}
                  type="button"
                  onClick={() => setFilter(btn.key)}
                  className={active ? "primary-button" : "secondary-button"}
                  aria-pressed={active}
                >
                  {btn.label}
                </button>
              );
            })}
          </div>
        </div>

        {loading ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Đang tải danh sách hồ sơ...
          </p>
        ) : error ? (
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
        ) : filtered.length === 0 ? (
          <p className="text-sm py-6 text-center" style={{ color: "var(--text-muted)" }}>
            Không có hồ sơ người bệnh phù hợp với bộ lọc hiện tại.
          </p>
        ) : (
          <>
            <div className="admin-table-wrap patient-table-desktop">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Mã hồ sơ</th>
                    <th>Họ và tên</th>
                    <th>Ngày sinh</th>
                    <th>Quyền truy cập</th>
                    <th>Hạn hiệu lực</th>
                    <th>Trạng thái tóm tắt</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((item) => {
                    const summaryBadge = summaryLabel(item.summary_status);
                    return (
                      <tr key={item.id}>
                        <td className="font-bold tabular-nums">{item.id}</td>
                        <td>
                          <div className="font-semibold">{item.full_name || "Chưa cập nhật"}</div>
                          <div className="text-xs" style={{ color: "var(--text-muted)" }}>
                            {item.gender === "male"
                              ? "Nam"
                              : item.gender === "female"
                                ? "Nữ"
                                : "Không rõ"}
                          </div>
                        </td>
                        <td className="tabular-nums">{formatCalendarDate(item.birth_date)}</td>
                        <td>
                          <div className="flex flex-wrap gap-1.5">
                            <span
                              className={
                                item.access_source === "break_glass"
                                  ? "badge badge-warning"
                                  : "badge badge-info"
                              }
                            >
                              {item.access_source === "break_glass"
                                ? "Truy cập khẩn cấp"
                                : "Phân công điều trị"}
                            </span>
                            {item.can_approve && (
                              <span className="badge badge-success">Có quyền phê duyệt</span>
                            )}
                          </div>
                        </td>
                        <td className="tabular-nums text-xs">
                          {item.expires_at ? formatDateTimeVn(item.expires_at) : "Không giới hạn"}
                        </td>
                        <td>
                          <span className={summaryBadge.badgeClass}>{summaryBadge.text}</span>
                        </td>
                        <td>
                          <Link
                            href={`/patients/${encodeURIComponent(item.id)}`}
                            className="primary-button text-xs"
                          >
                            Mở hồ sơ
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="patient-cards-mobile">
              {filtered.map((item) => {
                const summaryBadge = summaryLabel(item.summary_status);
                return (
                  <article key={item.id} className="card space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold tabular-nums">{item.id}</span>
                      <span className={summaryBadge.badgeClass}>{summaryBadge.text}</span>
                    </div>
                    <div className="font-semibold">{item.full_name || "Chưa cập nhật"}</div>
                    <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
                      Ngày sinh: {formatCalendarDate(item.birth_date)} •{" "}
                      {item.access_source === "break_glass"
                        ? "Truy cập khẩn cấp"
                        : "Phân công điều trị"}
                    </div>
                    {item.can_approve && (
                      <div>
                        <span className="badge badge-success">Có quyền phê duyệt</span>
                      </div>
                    )}
                    <div className="pt-2">
                      <Link
                        href={`/patients/${encodeURIComponent(item.id)}`}
                        className="primary-button w-full"
                      >
                        Mở hồ sơ
                      </Link>
                    </div>
                  </article>
                );
              })}
            </div>
          </>
        )}
      </div>

      {myRequests.length > 0 && (
        <section className="card space-y-3" aria-label="Yêu cầu truy cập khẩn cấp của tôi">
          <h2 className="text-lg font-bold">Yêu cầu truy cập khẩn cấp đã gửi</h2>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Mã sự cố</th>
                  <th>Mã hồ sơ</th>
                  <th>Thời lượng</th>
                  <th>Hết hạn</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {myRequests.map((req) => (
                  <tr key={req.id}>
                    <td className="font-semibold tabular-nums">{req.incident_code}</td>
                    <td className="font-bold tabular-nums">{req.patient_id}</td>
                    <td className="tabular-nums">{req.duration_minutes} phút</td>
                    <td className="tabular-nums text-xs">
                      {req.expires_at ? formatDateTimeVn(req.expires_at) : "—"}
                    </td>
                    <td>
                      <span className="badge badge-info">{requestStatusLabel(req.status)}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {modalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: "rgba(9, 30, 66, 0.55)" }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="break-glass-title"
        >
          <div className="card max-w-lg w-full space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 id="break-glass-title" className="text-lg font-bold">
                Yêu cầu truy cập khẩn cấp
              </h2>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setModalOpen(false)}
              >
                Đóng
              </button>
            </div>

            <form onSubmit={submitBreakGlass} className="space-y-3">
              <div>
                <label htmlFor="bg-patient-id" className="block text-sm font-semibold mb-1">
                  Mã hồ sơ người bệnh
                </label>
                <input
                  id="bg-patient-id"
                  type="text"
                  required
                  className="field-input"
                  value={reqPatientId}
                  onChange={(e) => setReqPatientId(e.target.value)}
                  placeholder="Ví dụ: SYN-001"
                />
              </div>

              <div>
                <label htmlFor="bg-duration" className="block text-sm font-semibold mb-1">
                  Thời gian cần truy cập (phút, từ 15 đến 480)
                </label>
                <input
                  id="bg-duration"
                  type="number"
                  min={15}
                  max={480}
                  required
                  className="field-input tabular-nums"
                  value={reqDuration}
                  onChange={(e) => setReqDuration(Number(e.target.value))}
                />
              </div>

              <div>
                <span className="block text-sm font-semibold mb-1">Phạm vi tài liệu cần xem</span>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {RESOURCE_SCOPE_OPTIONS.map((opt) => (
                    <label
                      key={opt.value}
                      className="flex items-center gap-2 text-sm p-2 rounded-lg cursor-pointer"
                      style={{
                        background: "var(--bg-subtle)",
                        border: "1px solid var(--border-subtle)",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={reqResources.includes(opt.value)}
                        onChange={() => toggleResource(opt.value)}
                      />
                      <span>{opt.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label htmlFor="bg-reason" className="block text-sm font-semibold mb-1">
                  Lý do lâm sàng khẩn cấp
                </label>
                <textarea
                  id="bg-reason"
                  required
                  className="field-textarea"
                  value={reqReason}
                  onChange={(e) => setReqReason(e.target.value)}
                  placeholder="Mô tả ngắn gọn tình huống cấp cứu hoặc hội chẩn cần xem hồ sơ..."
                />
              </div>

              {reqError && (
                <div
                  role="alert"
                  className="p-3 rounded-lg text-sm"
                  style={{
                    background: "var(--critical-bg)",
                    color: "var(--critical-fg)",
                    border: "1px solid var(--critical-border)",
                  }}
                >
                  {reqError}
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setModalOpen(false)}
                >
                  Hủy
                </button>
                <button type="submit" disabled={submitting} className="primary-button">
                  {submitting ? "Đang gửi..." : "Gửi yêu cầu"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
