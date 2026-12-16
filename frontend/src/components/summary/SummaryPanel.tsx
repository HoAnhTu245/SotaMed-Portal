"use client";

import { useEffect, useState } from "react";
import { doctorApi, type SummaryView } from "@/lib/api";
import { formatCalendarDate, formatDateTimeFullVn } from "@/lib/format";

interface SummaryPanelProps {
  patientId: string;
}

interface SourceRef {
  resource_type: string;
  resource_id: string;
  version_id: number;
}

interface HistoryBlockDraft {
  title: string;
  entries: Array<{ text: string; source?: SourceRef }>;
}

export function SummaryPanel({ patientId }: SummaryPanelProps) {
  const [summary, setSummary] = useState<SummaryView | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draftBlocks, setDraftBlocks] = useState<HistoryBlockDraft[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    doctorApi
      .getLatestSummary(patientId)
      .then((latest) => {
        if (active) {
          setSummary(latest);
          setError(null);
        }
      })
      .catch((err) => {
        if (!active) {
          return;
        }
        if (err instanceof Error && "status" in err && (err as { status: number }).status === 404) {
          setSummary(null);
        } else {
          setError(
            err instanceof Error ? err.message : "Không thể tải bản tóm tắt lâm sàng.",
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
  }, [patientId]);

  async function handleGenerate() {
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await doctorApi.generateSummary(patientId);
      setSummary(created);
      setEditing(false);
      setNotice(
        created.cache_hit
          ? "Đã tạo bản tóm tắt từ bộ nhớ đệm đã kiểm chứng."
          : "Đã tạo bản tóm tắt lâm sàng mới. Vui lòng rà soát trước khi xác nhận.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo bản tóm tắt lúc này.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleConfirm() {
    if (!summary) {
      return;
    }
    setConfirming(true);
    setError(null);
    setNotice(null);
    try {
      const confirmed = await doctorApi.confirmSummary(summary.id);
      setSummary(confirmed);
      setNotice("Đã xác nhận bản tóm tắt lâm sàng.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xác nhận bản tóm tắt.");
    } finally {
      setConfirming(false);
    }
  }

  function startEditing() {
    if (!summary) {
      return;
    }
    const history = (summary.payload.history as { blocks?: HistoryBlockDraft[] } | undefined) ?? {};
    const blocks = (history.blocks ?? []).map((b) => ({
      title: b.title || "Bệnh nền",
      entries: (b.entries ?? []).map((entry) => ({
        text: String(entry.text ?? ""),
        source: entry.source,
      })),
    }));
    if (blocks.length === 0) {
      blocks.push({ title: "Bệnh nền", entries: [] });
    }
    setDraftBlocks(blocks);
    setEditing(true);
    setError(null);
    setNotice(null);
  }

  async function handleSaveEdits() {
    if (!summary) {
      return;
    }
    setSavingEdit(true);
    setError(null);
    setNotice(null);
    try {
      const payloadBlocks = draftBlocks.map((b) => ({
        title: b.title,
        column: "right",
        entries: b.entries.map((entry) => ({
          text: entry.text,
          ...(entry.source ? { source: entry.source } : {}),
        })),
      }));
      const updated = await doctorApi.editSummary(summary.id, {
        version: 1,
        blocks: payloadBlocks,
      });
      setSummary(updated);
      setEditing(false);
      setNotice("Đã lưu bản chỉnh sửa mới ở trạng thái chờ xác nhận.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu chỉnh sửa bản tóm tắt.");
    } finally {
      setSavingEdit(false);
    }
  }

  const payload = summary?.payload ?? {};
  const overview = (payload.overview as Record<string, unknown> | undefined) ?? {};
  const labs = (payload.labs as Record<string, unknown> | undefined) ?? {};
  const medications = (payload.medications as Record<string, unknown> | undefined) ?? {};
  const history = (payload.history as { blocks?: HistoryBlockDraft[] } | undefined) ?? {};
  const lastVisit = (payload.last_visit as Record<string, unknown> | undefined) ?? {};
  const sources = (payload.sources as SourceRef[] | undefined) ?? [];
  const isConfirmed = summary?.status === "CONFIRMED";

  return (
    <div className="space-y-4">
      <div className="admin-toolbar">
        <div>
          <h2 className="text-xl font-bold">Tóm tắt hồ sơ lâm sàng</h2>
          {summary && (
            <p className="text-xs tabular-nums mt-1" style={{ color: "var(--text-muted)" }}>
              Mã bản tóm tắt: {summary.summary_code} • Tạo lúc:{" "}
              {formatDateTimeFullVn(summary.generated_at)}
            </p>
          )}
        </div>

        <div className="admin-toolbar-actions">
          {summary && !editing && (
            <button type="button" className="secondary-button" onClick={startEditing}>
              Chỉnh sửa nội dung
            </button>
          )}
          {summary && !isConfirmed && (
            <button
              type="button"
              className="primary-button"
              disabled={confirming || editing}
              title={editing ? "Vui lòng lưu hoặc hủy chỉnh sửa trước khi xác nhận" : undefined}
              onClick={() => void handleConfirm()}
            >
              {confirming ? "Đang xác nhận..." : "Xác nhận bản tóm tắt"}
            </button>
          )}
          <button
            type="button"
            className="primary-button"
            disabled={generating}
            onClick={() => void handleGenerate()}
          >
            {generating ? "Đang tổng hợp..." : summary ? "Tổng hợp lại" : "Tạo bản tóm tắt"}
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

      {loading ? (
        <div className="card text-center py-8 text-sm" style={{ color: "var(--text-muted)" }}>
          Đang tải bản tóm tắt...
        </div>
      ) : !summary ? (
        <div className="card text-center py-8 space-y-3">
          <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
            Hồ sơ này chưa có bản tóm tắt được lưu. Nhấn nút tạo bản tóm tắt để hệ thống tổng hợp dữ
            liệu lâm sàng.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className={isConfirmed ? "badge badge-success" : "badge badge-warning"}>
              {isConfirmed ? "Bác sĩ đã xác nhận" : "Bản nháp chờ bác sĩ xác nhận"}
            </span>
            {summary.confirmed_by_name && summary.confirmed_at && (
              <span className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                Xác nhận bởi {summary.confirmed_by_name} lúc{" "}
                {formatDateTimeFullVn(summary.confirmed_at)}
              </span>
            )}
          </div>

          <div className="summary-grid">
            {/* Left column: Overview + Locked Labs */}
            <div className="space-y-4">
              <section className="card space-y-2">
                <h3 className="text-base font-bold">Thông tin tổng quan</h3>
                <div className="text-sm space-y-1">
                  <p>
                    <span className="font-semibold">Người bệnh:</span>{" "}
                    {String(overview.full_name ?? "Chưa cập nhật")}
                  </p>
                  <p className="tabular-nums">
                    <span className="font-semibold">Ngày sinh:</span>{" "}
                    {formatCalendarDate(overview.birth_date as string | null)}
                  </p>
                </div>
                <ul className="list-disc pl-5 text-sm space-y-1">
                  {((overview.main_conditions as Array<{ code?: string; text?: string }>) ?? []).map(
                    (cond, idx) => (
                      <li key={idx}>
                        {cond.code ? `[${cond.code}] ` : ""}
                        {cond.text}
                      </li>
                    ),
                  )}
                </ul>
              </section>

              <section className="card space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-bold">Chỉ số xét nghiệm và sinh hiệu</h3>
                  <span className="badge badge-info">Khóa chỉnh sửa từ gốc</span>
                </div>
                <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                  Các chỉ số cận lâm sàng được trích xuất trực tiếp từ hồ sơ gốc và không cho phép
                  sửa thủ công nhằm bảo đảm độ chính xác.
                </p>
                {((labs.items as Array<{ label?: string; effective_at?: string }>) ?? []).length ===
                0 ? (
                  <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                    Chưa có kết quả xét nghiệm được ghi nhận trong đợt này.
                  </p>
                ) : (
                  <ul className="space-y-1 text-sm">
                    {((labs.items as Array<{ label?: string; code?: string }>) ?? []).map(
                      (item, idx) => (
                        <li key={idx}>
                          • {item.label || item.code}
                        </li>
                      ),
                    )}
                  </ul>
                )}
              </section>
            </div>

            {/* Right column: History (editable), Last Visit, Medications */}
            <div className="space-y-4">
              <section className="card space-y-3">
                <h3 className="text-base font-bold">Tiền sử và bệnh lý nền</h3>
                {editing ? (
                  <div className="space-y-3">
                    {draftBlocks.map((block, bIdx) => (
                      <div key={bIdx} className="space-y-2">
                        <input
                          type="text"
                          className="field-input font-semibold"
                          value={block.title}
                          onChange={(e) => {
                            const next = [...draftBlocks];
                            next[bIdx] = { ...next[bIdx], title: e.target.value };
                            setDraftBlocks(next);
                          }}
                        />
                        {block.entries.map((entry, eIdx) => (
                          <div key={eIdx} className="flex gap-2 items-start">
                            <textarea
                              className="field-textarea flex-1"
                              value={entry.text}
                              onChange={(e) => {
                                const next = [...draftBlocks];
                                const entries = [...next[bIdx].entries];
                                entries[eIdx] = { ...entries[eIdx], text: e.target.value };
                                next[bIdx] = { ...next[bIdx], entries };
                                setDraftBlocks(next);
                              }}
                            />
                            <button
                              type="button"
                              className="danger-button"
                              onClick={() => {
                                const next = [...draftBlocks];
                                next[bIdx] = {
                                  ...next[bIdx],
                                  entries: next[bIdx].entries.filter((_, i) => i !== eIdx),
                                };
                                setDraftBlocks(next);
                              }}
                            >
                              Xóa
                            </button>
                          </div>
                        ))}
                        <button
                          type="button"
                          className="secondary-button"
                          onClick={() => {
                            const next = [...draftBlocks];
                            next[bIdx] = {
                              ...next[bIdx],
                              entries: [
                                ...next[bIdx].entries,
                                { text: "", source: sources[0] },
                              ],
                            };
                            setDraftBlocks(next);
                          }}
                        >
                          Thêm dòng ghi nhận
                        </button>
                      </div>
                    ))}
                    <div className="flex gap-2 justify-end pt-2">
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => setEditing(false)}
                      >
                        Hủy
                      </button>
                      <button
                        type="button"
                        disabled={savingEdit}
                        className="primary-button"
                        onClick={() => void handleSaveEdits()}
                      >
                        {savingEdit ? "Đang lưu..." : "Lưu bản chỉnh sửa"}
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {(history.blocks ?? []).map((block, idx) => (
                      <div key={idx} className="space-y-1">
                        <h4 className="text-sm font-semibold">{block.title}</h4>
                        <ul className="list-disc pl-5 text-sm space-y-1">
                          {(block.entries ?? []).map((entry, eIdx) => (
                            <li key={eIdx}>{entry.text}</li>
                          ))}
                        </ul>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="card space-y-2">
                <h3 className="text-base font-bold">Lần khám gần nhất</h3>
                <ul className="list-disc pl-5 text-sm space-y-1">
                  {((lastVisit.items as Array<{ text?: string }>) ?? []).map((item, idx) => (
                    <li key={idx}>{item.text}</li>
                  ))}
                </ul>
              </section>

              <section className="card space-y-2">
                <h3 className="text-base font-bold">Thuốc đang ghi nhận</h3>
                {((medications.other as Array<{ text?: string }>) ?? []).length === 0 ? (
                  <p className="text-sm" style={{ color: "var(--text-muted)" }}>
                    Chưa có đơn thuốc ngoại trú nào trong phần tổng hợp này.
                  </p>
                ) : (
                  <ul className="list-disc pl-5 text-sm space-y-1">
                    {((medications.other as Array<{ text?: string }>) ?? []).map((m, idx) => (
                      <li key={idx}>{m.text}</li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
