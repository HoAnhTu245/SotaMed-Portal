"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import type { BoxRect, IdentityRegion } from "@/lib/deid-image";

interface MaskEditorProps {
  sourceCanvas: HTMLCanvasElement;
  masks: BoxRect[];
  autoMasks: BoxRect[];
  identityRegions: IdentityRegion[];
  exposedRegions: IdentityRegion[];
  onChangeMasks: (next: BoxRect[]) => void;
}

export function MaskEditor({
  sourceCanvas,
  masks,
  autoMasks,
  exposedRegions,
  onChangeMasks,
}: MaskEditorProps) {
  const viewCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [history, setHistory] = useState<BoxRect[][]>([]);
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [draftRect, setDraftRect] = useState<BoxRect | null>(null);

  useEffect(() => {
    const canvas = viewCanvasRef.current;
    if (!canvas) {
      return;
    }
    canvas.width = sourceCanvas.width;
    canvas.height = sourceCanvas.height;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return;
    }

    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(sourceCanvas, 0, 0);

    // Draw solid black privacy masks
    masks.forEach((rect, idx) => {
      ctx.fillStyle = "#000000";
      ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
      if (idx === selectedIndex) {
        ctx.strokeStyle = "#5AA2FF";
        ctx.lineWidth = 3;
        ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
      }
    });

    // Highlight any uncovered identity regions (<60% covered) with red dashed border
    ctx.save();
    ctx.setLineDash([8, 6]);
    ctx.strokeStyle = "#B42318";
    ctx.lineWidth = 3;
    for (const region of exposedRegions) {
      ctx.strokeRect(region.x, region.y, region.w, region.h);
    }
    ctx.restore();

    if (draftRect) {
      ctx.save();
      ctx.fillStyle = "rgba(0, 0, 0, 0.72)";
      ctx.fillRect(draftRect.x, draftRect.y, draftRect.w, draftRect.h);
      ctx.strokeStyle = "#1667C0";
      ctx.lineWidth = 2;
      ctx.strokeRect(draftRect.x, draftRect.y, draftRect.w, draftRect.h);
      ctx.restore();
    }
  }, [sourceCanvas, masks, exposedRegions, selectedIndex, draftRect]);

  function toCanvasCoords(e: PointerEvent<HTMLCanvasElement>): { x: number; y: number } {
    const canvas = viewCanvasRef.current!;
    const bounds = canvas.getBoundingClientRect();
    const scaleX = canvas.width / bounds.width;
    const scaleY = canvas.height / bounds.height;
    return {
      x: Math.max(0, Math.min(canvas.width, (e.clientX - bounds.left) * scaleX)),
      y: Math.max(0, Math.min(canvas.height, (e.clientY - bounds.top) * scaleY)),
    };
  }

  function handlePointerDown(e: PointerEvent<HTMLCanvasElement>) {
    const pt = toCanvasCoords(e);
    const hitIdx = masks.findIndex(
      (m) => pt.x >= m.x && pt.x <= m.x + m.w && pt.y >= m.y && pt.y <= m.y + m.h,
    );
    if (hitIdx >= 0) {
      setSelectedIndex(hitIdx);
      return;
    }
    setSelectedIndex(null);
    setDragStart(pt);
    setDraftRect({ x: pt.x, y: pt.y, w: 1, h: 1 });
  }

  function handlePointerMove(e: PointerEvent<HTMLCanvasElement>) {
    if (!dragStart) {
      return;
    }
    const pt = toCanvasCoords(e);
    setDraftRect({
      x: Math.min(dragStart.x, pt.x),
      y: Math.min(dragStart.y, pt.y),
      w: Math.max(2, Math.abs(pt.x - dragStart.x)),
      h: Math.max(2, Math.abs(pt.y - dragStart.y)),
    });
  }

  function handlePointerUp() {
    if (dragStart && draftRect && draftRect.w >= 10 && draftRect.h >= 10) {
      setHistory((prev) => [...prev, masks]);
      onChangeMasks([...masks, draftRect]);
      setSelectedIndex(masks.length);
    }
    setDragStart(null);
    setDraftRect(null);
  }

  function handleUndo() {
    if (history.length === 0) {
      return;
    }
    const previous = history[history.length - 1];
    setHistory((prev) => prev.slice(0, -1));
    setSelectedIndex(null);
    onChangeMasks(previous);
  }

  function handleDeleteSelected() {
    if (selectedIndex === null) {
      return;
    }
    setHistory((prev) => [...prev, masks]);
    onChangeMasks(masks.filter((_, idx) => idx !== selectedIndex));
    setSelectedIndex(null);
  }

  function handleClearAuto() {
    setHistory((prev) => [...prev, masks]);
    setSelectedIndex(null);
    onChangeMasks([]);
  }

  function handleRestoreAuto() {
    setHistory((prev) => [...prev, masks]);
    setSelectedIndex(null);
    onChangeMasks([...autoMasks]);
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="secondary-button erx-control"
          disabled={history.length === 0}
          onClick={handleUndo}
        >
          Hoàn tác
        </button>
        <button
          type="button"
          className="secondary-button erx-control"
          disabled={selectedIndex === null}
          onClick={handleDeleteSelected}
        >
          Xóa vùng đang chọn
        </button>
        <button
          type="button"
          className="secondary-button erx-control"
          disabled={masks.length === 0}
          onClick={handleClearAuto}
        >
          Xóa tất cả vùng che
        </button>
        <button
          type="button"
          className="secondary-button erx-control"
          onClick={handleRestoreAuto}
        >
          Khôi phục che tự động
        </button>
      </div>

      <p className="text-xs" style={{ color: "var(--text-muted)" }}>
        Kéo chuột trên ảnh để vẽ thêm ô đen che thông tin cá nhân. Viền nét đứt màu đỏ đánh dấu vùng
        định danh chưa được che đủ.
      </p>

      <div
        className="rounded-lg overflow-auto max-h-[520px] p-2"
        style={{
          background: "var(--bg-subtle)",
          border: "1px solid var(--border-subtle)",
        }}
      >
        <canvas
          ref={viewCanvasRef}
          className="max-w-full h-auto cursor-crosshair block mx-auto"
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
        />
      </div>
    </div>
  );
}
