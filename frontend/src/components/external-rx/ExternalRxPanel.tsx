"use client";

import { useCallback, useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from "react";
import {
  doctorApi,
  type ExternalRxLine,
  type ExternalRxOut,
  type ExternalRxScanResult,
} from "@/lib/api";
import {
  findExposedIdentityRegions,
  type BoxRect,
  type IdentityRegion,
} from "@/lib/deid-image";
import { readPage } from "@/lib/deid-reader";
import { maskedJpegBase64, prepareImage } from "@/lib/external-rx";
import { findSaveBlockers, maskSendRule } from "@/lib/external-rx-rules";
import { formatDateVn } from "@/lib/format";
import { MaskEditor } from "./MaskEditor";

interface ExternalRxPanelProps {
  patientId: string;
}

export function ExternalRxPanel({ patientId }: ExternalRxPanelProps) {
  const [savedList, setSavedList] = useState<ExternalRxOut[]>([]);
  const [featureDisabled, setFeatureDisabled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Local client-side masking state
  const [processingLocal, setProcessingLocal] = useState(false);
  const [sourceCanvas, setSourceCanvas] = useState<HTMLCanvasElement | null>(null);
  const [masks, setMasks] = useState<BoxRect[]>([]);
  const [autoMasks, setAutoMasks] = useState<BoxRect[]>([]);
  const [identityRegions, setIdentityRegions] = useState<IdentityRegion[]>([]);
  const [foundBody, setFoundBody] = useState(true);
  const [confirmContinuation, setConfirmContinuation] = useState(false);
  const [confirmReview, setConfirmReview] = useState(false);

  // Scan result & review state
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState<ExternalRxScanResult | null>(null);
  const [draftLines, setDraftLines] = useState<ExternalRxLine[]>([]);
  const [rxDate, setRxDate] = useState("");
  const [facility, setFacility] = useState("");
  const [prescriptionCode, setPrescriptionCode] = useState("");
  const [patientConfirmed, setPatientConfirmed] = useState(false);
  const [confirmDuplicate, setConfirmDuplicate] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await doctorApi.listExternalRx(patientId);
      setSavedList(rows);
      setFeatureDisabled(false);
    } catch (err) {
      if (err instanceof Error && "status" in err && (err as { status: number }).status === 404) {
        setFeatureDisabled(true);
      } else {
        setError(err instanceof Error ? err.message : "Không thể tải danh sách đơn thuốc ngoài.");
      }
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    let active = true;
    doctorApi
      .listExternalRx(patientId)
      .then((rows) => {
        if (active) {
          setSavedList(rows);
          setFeatureDisabled(false);
          setError(null);
        }
      })
      .catch((err) => {
        if (!active) {
          return;
        }
        if (err instanceof Error && "status" in err && (err as { status: number }).status === 404) {
          setFeatureDisabled(true);
        } else {
          setError(
            err instanceof Error ? err.message : "Không thể tải danh sách đơn thuốc ngoài.",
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

  const exposedRegions = useMemo(
    () => findExposedIdentityRegions(identityRegions, masks, 0.6),
    [identityRegions, masks],
  );

  const sendState = useMemo(
    () =>
      maskSendRule({
        maskCount: masks.length,
        hasExposed: exposedRegions.length > 0,
        foundBody,
      }),
    [masks.length, exposedRegions.length, foundBody],
  );

  const canSendScan = useMemo(() => {
    if (!sourceCanvas || scanning) {
      return false;
    }
    if (sendState === "cover-first") {
      return false;
    }
    if (sendState === "continuation") {
      return confirmContinuation;
    }
    if (sendState === "review") {
      return confirmReview;
    }
    return true;
  }, [sourceCanvas, scanning, sendState, confirmContinuation, confirmReview]);

  const saveBlockers = useMemo(
    () =>
      findSaveBlockers({
        lines: draftLines,
        rxDate,
        patientCheck: scanResult?.patient_check ?? "missing",
        patientConfirmed,
        duplicateCode: Boolean(
          prescriptionCode &&
            savedList.some((item) => item.prescription_code === prescriptionCode),
        ),
        confirmDuplicate,
      }),
    [
      draftLines,
      rxDate,
      scanResult?.patient_check,
      patientConfirmed,
      prescriptionCode,
      savedList,
      confirmDuplicate,
    ],
  );

  async function handleFileSelect(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) {
      return;
    }
    setError(null);
    setNotice(null);
    setScanResult(null);
    setProcessingLocal(true);
    setConfirmContinuation(false);
    setConfirmReview(false);

    try {
      const prepared = await prepareImage(file);
      setSourceCanvas(prepared.canvas);

      try {
        const detected = await readPage(prepared.canvas);
        setIdentityRegions(detected.identityRegions);
        setAutoMasks(detected.autoMasks);
        setMasks(detected.autoMasks);
        setFoundBody(detected.foundBody);
      } catch {
        // Fallback cleanly to manual masking if offline worker cannot run
        setIdentityRegions([]);
        setAutoMasks([]);
        setMasks([]);
        setFoundBody(false);
      }
    } catch (err) {
      setSourceCanvas(null);
      setError(err instanceof Error ? err.message : "Không thể kiểm tra ảnh đơn thuốc.");
    } finally {
      setProcessingLocal(false);
    }
  }

  async function handleUploadMaskedScan() {
    if (!sourceCanvas || !canSendScan) {
      return;
    }
    setScanning(true);
    setError(null);
    setNotice(null);
    try {
      const dataUrl = maskedJpegBase64(sourceCanvas, masks);
      const res = await doctorApi.scanExternalRx(patientId, dataUrl);
      setScanResult(res);
      setDraftLines(res.lines);
      setRxDate(res.rx_date ?? "");
      setFacility(res.facility ?? "");
      setPrescriptionCode(res.prescription_code ?? "");
      setPatientConfirmed(res.patient_check === "match");
      setConfirmDuplicate(false);
      setNotice("Đã trích xuất thông tin thuốc từ ảnh đã che. Vui lòng rà soát từng dòng.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể quét đơn thuốc đã che.");
    } finally {
      setScanning(false);
    }
  }

  async function handleSaveRx(e: FormEvent) {
    e.preventDefault();
    if (!scanResult || saveBlockers.length > 0) {
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await doctorApi.saveExternalRx(patientId, {
        scan_ids: [scanResult.scan_id],
        rx_date: rxDate || null,
        facility: facility.trim() || null,
        prescription_code: prescriptionCode.trim() || null,
        patient_confirmed: patientConfirmed,
        confirm_duplicate: confirmDuplicate,
        lines: draftLines,
      });
      setScanResult(null);
      setSourceCanvas(null);
      setDraftLines([]);
      setNotice("Đã lưu đơn thuốc ngoài vào hồ sơ người bệnh.");
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu đơn thuốc ngoài.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteRx(rxId: number) {
    setError(null);
    setNotice(null);
    try {
      await doctorApi.deleteExternalRx(patientId, rxId);
      setNotice("Đã xóa đơn thuốc ngoài.");
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa đơn thuốc ngoài.");
    }
  }

  if (featureDisabled) {
    return (
      <div className="card text-sm py-8 text-center" style={{ color: "var(--text-secondary)" }}>
        Tính năng nhập đơn thuốc ngoài hiện đang tạm tắt trên cấu hình máy chủ.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <section className="card space-y-4">
        <div>
          <h2 className="text-xl font-bold">Nhập đơn thuốc từ cơ sở khác</h2>
          <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
            Ảnh gốc chỉ được xử lý cục bộ trên trình duyệt để che kín họ tên, ngày sinh, số điện
            thoại và địa chỉ trước khi gửi ảnh đã che lên máy chủ.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="primary-button cursor-pointer">
            <span>Chọn ảnh đơn thuốc</span>
            <input
              type="file"
              accept="image/*"
              className="sr-only"
              onChange={(e) => void handleFileSelect(e)}
            />
          </label>
          {processingLocal && (
            <span className="text-sm" style={{ color: "var(--text-muted)" }}>
              Đang kiểm tra độ nét và phát hiện thông tin định danh trên trình duyệt...
            </span>
          )}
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

        {sourceCanvas && (
          <div className="space-y-4 pt-2">
            <MaskEditor
              sourceCanvas={sourceCanvas}
              masks={masks}
              autoMasks={autoMasks}
              identityRegions={identityRegions}
              exposedRegions={exposedRegions}
              onChangeMasks={setMasks}
            />

            {sendState === "cover-first" && (
              <p className="text-sm font-semibold" style={{ color: "var(--critical-fg)" }}>
                Phát hiện thông tin định danh chưa được che. Vui lòng kéo vẽ ô đen che kín trước khi
                gửi.
              </p>
            )}

            {sendState === "continuation" && (
              <label className="flex items-center gap-2 text-sm erx-check cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmContinuation}
                  onChange={(e) => setConfirmContinuation(e.target.checked)}
                />
                <span>Trang phụ — không in thông tin người bệnh</span>
              </label>
            )}

            {sendState === "review" && (
              <label className="flex items-center gap-2 text-sm erx-check cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmReview}
                  onChange={(e) => setConfirmReview(e.target.checked)}
                />
                <span>Tôi đã kiểm tra ảnh và xác nhận gửi</span>
              </label>
            )}

            <button
              type="button"
              disabled={!canSendScan}
              className="primary-button erx-control"
              onClick={() => void handleUploadMaskedScan()}
            >
              {scanning ? "Đang đọc đơn thuốc đã che..." : "Gửi ảnh đã che để trích xuất"}
            </button>
          </div>
        )}

        {scanResult && (
          <form onSubmit={handleSaveRx} className="card space-y-4 mt-4">
            <h3 className="text-lg font-bold">Rà soát thông tin thuốc đã đọc</h3>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label htmlFor="erx-facility" className="block text-xs font-semibold mb-1">
                  Cơ sở khám bệnh
                </label>
                <input
                  id="erx-facility"
                  type="text"
                  className="field-input"
                  value={facility}
                  onChange={(e) => setFacility(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="erx-date" className="block text-xs font-semibold mb-1">
                  Ngày kê đơn
                </label>
                <input
                  id="erx-date"
                  type="date"
                  className="field-input"
                  value={rxDate}
                  onChange={(e) => setRxDate(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="erx-code" className="block text-xs font-semibold mb-1">
                  Mã đơn thuốc
                </label>
                <input
                  id="erx-code"
                  type="text"
                  className="field-input"
                  value={prescriptionCode}
                  onChange={(e) => setPrescriptionCode(e.target.value)}
                />
              </div>
            </div>

            <div className="space-y-2">
              {draftLines.map((line, idx) => (
                <div key={idx} className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <input
                    type="text"
                    className="field-input"
                    aria-label={`Tên thuốc dòng ${idx + 1}`}
                    value={String(line.drug ?? "")}
                    onChange={(e) => {
                      const next = [...draftLines];
                      next[idx] = { ...next[idx], drug: e.target.value, uncertain: false };
                      setDraftLines(next);
                    }}
                    placeholder="Tên thuốc và hàm lượng"
                  />
                  <input
                    type="text"
                    className="field-input"
                    aria-label={`Liều dùng dòng ${idx + 1}`}
                    value={String(line.dose ?? "")}
                    onChange={(e) => {
                      const next = [...draftLines];
                      next[idx] = { ...next[idx], dose: e.target.value, uncertain: false };
                      setDraftLines(next);
                    }}
                    placeholder="Liều dùng mỗi ngày"
                  />
                  <input
                    type="text"
                    className="field-input"
                    aria-label={`Thời gian dùng dòng ${idx + 1}`}
                    value={String(line.duration ?? "")}
                    onChange={(e) => {
                      const next = [...draftLines];
                      next[idx] = { ...next[idx], duration: e.target.value, uncertain: false };
                      setDraftLines(next);
                    }}
                    placeholder="Số ngày dùng"
                  />
                </div>
              ))}
            </div>

            {scanResult.patient_check !== "match" && (
              <label className="flex items-center gap-2 text-sm erx-check cursor-pointer">
                <input
                  type="checkbox"
                  checked={patientConfirmed}
                  onChange={(e) => setPatientConfirmed(e.target.checked)}
                />
                <span>Tôi xác nhận đơn thuốc này đúng là của người bệnh đang mở</span>
              </label>
            )}

            {saveBlockers.length > 0 && (
              <ul className="text-xs space-y-1" style={{ color: "var(--critical-fg)" }}>
                {saveBlockers.map((msg, idx) => (
                  <li key={idx}>• {msg}</li>
                ))}
              </ul>
            )}

            <button
              type="submit"
              disabled={saving || saveBlockers.length > 0}
              className="primary-button"
            >
              {saving ? "Đang lưu đơn..." : "Lưu đơn thuốc ngoài"}
            </button>
          </form>
        )}
      </section>

      <section className="card space-y-3">
        <h3 className="text-lg font-bold">Đơn thuốc ngoài đã lưu</h3>
        {loading ? (
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>
            Đang tải danh sách...
          </p>
        ) : savedList.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>
            Chưa có đơn thuốc ngoài nào được lưu cho người bệnh này.
          </p>
        ) : (
          <div className="space-y-3">
            {savedList.map((rx) => (
              <article
                key={rx.id}
                className="p-3 rounded-lg space-y-2 text-sm"
                style={{
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-subtle)",
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-bold">{rx.facility || "Cơ sở khám ngoài"}</span>{" "}
                    {rx.prescription_code && (
                      <span className="badge badge-info">{rx.prescription_code}</span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs tabular-nums" style={{ color: "var(--text-muted)" }}>
                      Ngày kê: {formatDateVn(rx.rx_date)}
                    </span>
                    <button
                      type="button"
                      className="danger-button"
                      onClick={() => void handleDeleteRx(rx.id)}
                    >
                      Xóa
                    </button>
                  </div>
                </div>
                <ul className="list-disc pl-5 space-y-1">
                  {rx.lines.map((line, idx) => (
                    <li key={idx}>
                      {String(line.drug ?? "")} — {String(line.dose ?? "")}{" "}
                      {line.duration ? `(${String(line.duration)})` : ""}
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
