"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  doctorApi,
  type BlockView,
  type CustomBlockData,
  type ExchangeView,
} from "@/lib/api";
import { formatDateTimeVn } from "@/lib/format";

interface AssistantChatProps {
  patientId: string;
}

export function AssistantChat({ patientId }: AssistantChatProps) {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<ExchangeView[]>([]);
  const [blockView, setBlockView] = useState<BlockView>({ block: null, created_at: null });
  const [blockTitle, setBlockTitle] = useState("Theo dõi chỉ số lâm sàng");
  const [blockType, setBlockType] = useState<"table" | "chart">("table");
  const [blockContent, setBlockContent] = useState("Ghi chú theo dõi đường huyết ngoại trú");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [savingBlock, setSavingBlock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [histRows, savedBlock] = await Promise.all([
        doctorApi.getAssistantHistory(patientId),
        doctorApi.getAssistantBlock(patientId),
      ]);
      setHistory(histRows);
      setBlockView(savedBlock);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải dữ liệu trợ lý lâm sàng.");
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      doctorApi.getAssistantHistory(patientId),
      doctorApi.getAssistantBlock(patientId),
    ])
      .then(([histRows, savedBlock]) => {
        if (active) {
          setHistory(histRows);
          setBlockView(savedBlock);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Không thể tải dữ liệu trợ lý lâm sàng.",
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

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    const q = question.trim();
    if (!q) {
      return;
    }
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      const chatHist = history
        .slice(0, 5)
        .reverse()
        .flatMap((ex) => [
          { role: "user" as const, content: ex.question },
          { role: "assistant" as const, content: ex.reply.answer },
        ]);
      const reply = await doctorApi.askAssistant(patientId, q, chatHist);
      setQuestion("");
      if (reply.blocked) {
        setError(reply.answer);
      } else {
        setNotice("Đã trả lời câu hỏi dựa trên hồ sơ người bệnh.");
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể gửi câu hỏi tới trợ lý.");
    } finally {
      setSending(false);
    }
  }

  async function handleClearHistory() {
    setError(null);
    setNotice(null);
    try {
      await doctorApi.clearAssistantHistory(patientId);
      setHistory([]);
      setNotice("Đã xóa lịch sử hỏi đáp của người bệnh này.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa lịch sử hỏi đáp.");
    }
  }

  async function handleSaveBlock(e: FormEvent) {
    e.preventDefault();
    setSavingBlock(true);
    setError(null);
    setNotice(null);
    try {
      const block: CustomBlockData = {
        type: blockType,
        title: blockTitle.trim(),
        data: { summary: blockContent.trim() },
      };
      const signed = await doctorApi.signAssistantBlock(patientId, block);
      const saved = await doctorApi.putAssistantBlock(
        patientId,
        block,
        signed.token,
        blockView.block !== null,
      );
      setBlockView(saved);
      setNotice("Đã lưu khối ghi chú tổng hợp có chữ ký xác thực.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu khối dữ liệu tùy chỉnh.");
    } finally {
      setSavingBlock(false);
    }
  }

  async function handleDeleteBlock() {
    setSavingBlock(true);
    setError(null);
    setNotice(null);
    try {
      await doctorApi.deleteAssistantBlock(patientId);
      setBlockView({ block: null, created_at: null });
      setNotice("Đã xóa khối ghi chú tùy chỉnh.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa khối ghi chú.");
    } finally {
      setSavingBlock(false);
    }
  }

  return (
    <div className="summary-grid">
      <section className="card space-y-4">
        <div className="admin-toolbar" style={{ marginBottom: 0 }}>
          <h2 className="text-xl font-bold">Hỏi đáp trợ lý lâm sàng</h2>
          {history.length > 0 && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => void handleClearHistory()}
            >
              Xóa lịch sử
            </button>
          )}
        </div>

        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          Trợ lý chỉ truy xuất dữ liệu trong hồ sơ đang mở, tự động ẩn danh thông tin cá nhân và
          trích dẫn nguồn tài liệu.
        </p>

        <form onSubmit={handleAsk} className="space-y-3">
          <label htmlFor="assistant-question" className="block text-sm font-semibold">
            Câu hỏi về hồ sơ người bệnh
          </label>
          <textarea
            id="assistant-question"
            className="field-textarea"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ví dụ: Bệnh nhân đang được ghi nhận chẩn đoán nào?"
          />
          <button type="submit" disabled={sending} className="primary-button">
            {sending ? "Đang xử lý..." : "Gửi câu hỏi"}
          </button>
        </form>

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

        <div className="space-y-3 pt-2">
          <h3 className="text-sm font-bold">Lịch sử trao đổi gần đây</h3>
          {loading ? (
            <p className="text-sm" style={{ color: "var(--text-muted)" }}>
              Đang tải lịch sử...
            </p>
          ) : history.length === 0 ? (
            <p className="text-sm" style={{ color: "var(--text-muted)" }}>
              Chưa có câu hỏi nào trong 24 giờ qua.
            </p>
          ) : (
            <div className="space-y-3">
              {history.map((item) => (
                <article
                  key={item.id}
                  className="p-3 rounded-lg space-y-2 text-sm"
                  style={{
                    background: "var(--bg-subtle)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <div className="flex justify-between gap-2 text-xs" style={{ color: "var(--text-muted)" }}>
                    <span className="font-semibold">Câu hỏi của bác sĩ</span>
                    <span className="tabular-nums">{formatDateTimeVn(item.created_at)}</span>
                  </div>
                  <p className="font-semibold">{item.question}</p>
                  <p>{item.reply.answer}</p>
                  {item.reply.citations && item.reply.citations.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {item.reply.citations.map((cite, idx) => (
                        <span key={idx} className="badge badge-info">
                          [{String(cite.tag ?? idx + 1)}] {String(cite.resource_type ?? "")}/
                          {String(cite.resource_id ?? "")}
                        </span>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="card space-y-4">
        <h3 className="text-lg font-bold">Khối theo dõi tùy chỉnh</h3>
        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          Mỗi bác sĩ có thể lưu tối đa một khối bảng hoặc biểu đồ theo dõi đã xác thực chữ ký cho
          hồ sơ này.
        </p>

        {blockView.block && (
          <div
            className="p-3 rounded-lg space-y-2 text-sm"
            style={{
              background: "var(--bg-subtle)",
              border: "1px solid var(--border-subtle)",
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-bold">{blockView.block.title}</span>
              <span className="badge badge-success">
                {blockView.block.type === "chart" ? "Biểu đồ" : "Bảng tổng hợp"}
              </span>
            </div>
            <pre className="text-xs whitespace-pre-wrap overflow-x-auto">
              {JSON.stringify(blockView.block.data ?? {}, null, 2)}
            </pre>
            <button
              type="button"
              disabled={savingBlock}
              className="danger-button"
              onClick={() => void handleDeleteBlock()}
            >
              Xóa khối đang lưu
            </button>
          </div>
        )}

        <form onSubmit={handleSaveBlock} className="space-y-3">
          <div>
            <label htmlFor="block-title" className="block text-sm font-semibold mb-1">
              Tiêu đề khối
            </label>
            <input
              id="block-title"
              type="text"
              required
              className="field-input"
              value={blockTitle}
              onChange={(e) => setBlockTitle(e.target.value)}
            />
          </div>

          <div>
            <label htmlFor="block-type" className="block text-sm font-semibold mb-1">
              Kiểu hiển thị
            </label>
            <select
              id="block-type"
              className="field-select"
              value={blockType}
              onChange={(e) => setBlockType(e.target.value === "chart" ? "chart" : "table")}
            >
              <option value="table">Bảng dữ liệu</option>
              <option value="chart">Biểu đồ xu hướng</option>
            </select>
          </div>

          <div>
            <label htmlFor="block-content" className="block text-sm font-semibold mb-1">
              Nội dung ghi chú
            </label>
            <textarea
              id="block-content"
              className="field-textarea"
              value={blockContent}
              onChange={(e) => setBlockContent(e.target.value)}
            />
          </div>

          <button type="submit" disabled={savingBlock} className="primary-button w-full">
            {savingBlock
              ? "Đang ký và lưu..."
              : blockView.block
                ? "Cập nhật khối theo dõi"
                : "Lưu khối theo dõi"}
          </button>
        </form>
      </section>
    </div>
  );
}
