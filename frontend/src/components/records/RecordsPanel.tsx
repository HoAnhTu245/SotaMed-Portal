"use client";

import { useEffect, useState } from "react";
import {
  doctorApi,
  type DocumentLink,
  type ResourceDetail,
  type ResourceOut,
} from "@/lib/api";
import { formatDateTimeVn } from "@/lib/format";

interface RecordsPanelProps {
  patientId: string;
}

const RESOURCE_TYPE_LABELS: Array<{ value: string; label: string }> = [
  { value: "", label: "Tất cả loại tài liệu" },
  { value: "Condition", label: "Chẩn đoán bệnh lý" },
  { value: "Encounter", label: "Lượt khám" },
  { value: "Observation", label: "Kết quả đo và xét nghiệm" },
  { value: "MedicationRequest", label: "Đơn thuốc chỉ định" },
  { value: "DocumentReference", label: "Phiếu ghi chú lâm sàng" },
];

const RESOURCE_LABEL_MAP: Record<string, string> = Object.fromEntries(
  RESOURCE_TYPE_LABELS.filter((item) => item.value).map((item) => [item.value, item.label]),
);

export function RecordsPanel({ patientId }: RecordsPanelProps) {
  const [typeFilter, setTypeFilter] = useState("");
  const [resources, setResources] = useState<ResourceOut[]>([]);
  const [documents, setDocuments] = useState<DocumentLink[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<ResourceDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      doctorApi.listResources(patientId, typeFilter || undefined),
      doctorApi.listDocuments(patientId),
    ])
      .then(([resRows, docRows]) => {
        if (active) {
          setResources(resRows);
          setDocuments(docRows);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Không thể tải danh sách hồ sơ gốc.");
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
  }, [patientId, typeFilter]);

  async function inspectResource(res: ResourceOut) {
    setError(null);
    try {
      const detail = await doctorApi.getResourceDetail(
        patientId,
        res.resource_type,
        res.resource_id,
      );
      setSelectedDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể mở chi tiết tài nguyên.");
    }
  }

  return (
    <div className="space-y-4">
      <div className="admin-toolbar">
        <h2 className="text-xl font-bold">Hồ sơ gốc và tài liệu lâm sàng</h2>
        <div className="admin-toolbar-actions">
          <select
            aria-label="Lọc theo nhóm dữ liệu"
            className="field-select"
            style={{ width: "auto", minWidth: 220 }}
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
          >
            {RESOURCE_TYPE_LABELS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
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

      {documents.some((d) => d.stale) && (
        <div
          role="status"
          className="p-3 rounded-lg text-sm font-medium"
          style={{
            background: "var(--warning-bg)",
            color: "var(--warning-fg)",
            border: "1px solid var(--warning-border)",
          }}
        >
          Lưu ý: Một số phiếu biểu mẫu đính kèm được tạo từ phiên bản dữ liệu cũ hơn phiên bản mới
          nhất hiện có trong hồ sơ.
        </div>
      )}

      <div className="summary-grid">
        <section className="card space-y-3">
          <h3 className="text-base font-bold">Dòng thời gian dữ liệu lâm sàng</h3>
          {loading ? (
            <p className="text-sm py-4" style={{ color: "var(--text-muted)" }}>
              Đang tải dữ liệu...
            </p>
          ) : resources.length === 0 ? (
            <p className="text-sm py-4" style={{ color: "var(--text-muted)" }}>
              Không có bản ghi nào phù hợp.
            </p>
          ) : (
            <div className="space-y-2">
              {resources.map((res) => (
                <div
                  key={`${res.resource_type}-${res.resource_id}-${res.version_id}`}
                  className="p-3 rounded-lg flex items-center justify-between gap-3"
                  style={{
                    background: "var(--bg-subtle)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <div className="min-w-0">
                    <div className="text-sm font-semibold truncate">
                      {res.code_text || res.code || res.resource_id}
                    </div>
                    <div className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                      Phân loại: {RESOURCE_LABEL_MAP[res.resource_type] || "Tài liệu y khoa"} • Phiên bản{" "}
                      {res.version_id} •{" "}
                      {res.effective_at ? formatDateTimeVn(res.effective_at) : "Chưa ghi ngày"}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => void inspectResource(res)}
                  >
                    Xem chi tiết
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <div className="space-y-4">
          <section className="card space-y-3">
            <h3 className="text-base font-bold">Chi tiết mục đang chọn</h3>
            {!selectedDetail ? (
              <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                Chọn một mục bên trái để xem nội dung chi tiết đã giải mã và lịch sử phiên bản.
              </p>
            ) : (
              <div className="space-y-2 text-sm">
                <p>
                  <span className="font-semibold">Phân loại:</span>{" "}
                  {RESOURCE_LABEL_MAP[selectedDetail.resource_type] || "Tài liệu y khoa"}
                </p>
                <p className="tabular-nums">
                  <span className="font-semibold">Các phiên bản có sẵn:</span>{" "}
                  {selectedDetail.available_versions.join(", ")}
                </p>
                {selectedDetail.content_text && (
                  <div
                    className="p-3 rounded-lg whitespace-pre-wrap"
                    style={{
                      background: "var(--bg-subtle)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    {selectedDetail.content_text}
                  </div>
                )}
              </div>
            )}
          </section>

          <section className="card space-y-3">
            <h3 className="text-base font-bold">Tài liệu biểu mẫu đính kèm</h3>
            {documents.length === 0 ? (
              <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                Chưa có tài liệu đính kèm nào cho hồ sơ này.
              </p>
            ) : (
              <ul className="space-y-2">
                {documents.map((doc) => (
                  <li
                    key={doc.id}
                    className="p-3 rounded-lg flex items-center justify-between gap-2 text-sm"
                    style={{
                      background: "var(--bg-subtle)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div>
                      <div className="font-semibold">{doc.title}</div>
                      <div className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                        {doc.effective_at ? formatDateTimeVn(doc.effective_at) : "—"}
                      </div>
                    </div>
                    {doc.stale && <span className="badge badge-warning">Bản cũ</span>}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
