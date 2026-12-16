"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ApiError, doctorApi, type PatientDetail } from "@/lib/api";
import { setPatientCache } from "@/lib/auth";
import { formatCalendarDate, formatDateTimeVn } from "@/lib/format";
import { AssistantChat } from "./assistant/AssistantChat";
import { ExternalRxPanel } from "./external-rx/ExternalRxPanel";
import { RecordsPanel } from "./records/RecordsPanel";
import { SummaryPanel } from "./summary/SummaryPanel";

type PatientTab = "summary" | "records" | "assistant" | "external-rx";

export function PatientView({ patientId }: { patientId: string }) {
  const [patient, setPatient] = useState<PatientDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<PatientTab>("summary");

  useEffect(() => {
    let active = true;
    doctorApi
      .getPatientDetail(patientId)
      .then((detail) => {
        if (active) {
          setPatient(detail);
          setError(null);
          setPatientCache(patientId, { id: detail.id, access_source: detail.access_source });
        }
      })
      .catch((err) => {
        if (!active) {
          return;
        }
        setPatient(null);
        if (err instanceof ApiError && (err.status === 403 || err.status === 404)) {
          setError(
            "Bạn không còn quyền truy cập hồ sơ này hoặc thời hạn truy cập đã hết.",
          );
        } else {
          setError(err instanceof Error ? err.message : "Không thể mở hồ sơ người bệnh.");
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

  if (loading) {
    return (
      <div className="card text-center py-8 text-sm" style={{ color: "var(--text-muted)" }}>
        Đang tải thông tin người bệnh...
      </div>
    );
  }

  if (error || !patient) {
    return (
      <div className="card space-y-4">
        <div
          role="alert"
          className="p-3 rounded-lg text-sm font-medium"
          style={{
            background: "var(--critical-bg)",
            color: "var(--critical-fg)",
            border: "1px solid var(--critical-border)",
          }}
        >
          {error ?? "Không tìm thấy hồ sơ người bệnh."}
        </div>
        <Link href="/patients" className="secondary-button">
          Quay lại danh sách người bệnh
        </Link>
      </div>
    );
  }

  const tabs: Array<{ id: PatientTab; label: string }> = [
    { id: "summary", label: "Tóm tắt lâm sàng" },
    { id: "records", label: "Hồ sơ và tài liệu" },
    { id: "assistant", label: "Trợ lý lâm sàng" },
    { id: "external-rx", label: "Đơn thuốc ngoài" },
  ];

  return (
    <div className="space-y-5">
      <header className="card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold">{patient.full_name || patient.id}</h1>
              <span className="badge badge-info tabular-nums">{patient.id}</span>
              <span
                className={
                  patient.access_source === "break_glass"
                    ? "badge badge-warning"
                    : "badge badge-success"
                }
              >
                {patient.access_source === "break_glass"
                  ? "Truy cập khẩn cấp"
                  : "Phân công điều trị"}
              </span>
              {patient.can_approve && (
                <span className="badge badge-success">Có quyền phê duyệt</span>
              )}
            </div>
            <p className="text-sm mt-1 tabular-nums" style={{ color: "var(--text-secondary)" }}>
              Giới tính:{" "}
              {patient.gender === "male" ? "Nam" : patient.gender === "female" ? "Nữ" : "Không rõ"} •
              Ngày sinh: {formatCalendarDate(patient.birth_date)} • Hạn truy cập:{" "}
              {patient.expires_at ? formatDateTimeVn(patient.expires_at) : "Không giới hạn"}
            </p>
          </div>

          <Link href="/patients" className="secondary-button">
            Danh sách người bệnh
          </Link>
        </div>

        <div className="flex flex-wrap gap-2 pt-2" role="tablist" aria-label="Phân khu hồ sơ">
          {tabs.map((tab) => {
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={selected}
                className={selected ? "primary-button" : "secondary-button"}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
      </header>

      <div role="tabpanel">
        {activeTab === "summary" && <SummaryPanel patientId={patient.id} />}
        {activeTab === "records" && <RecordsPanel patientId={patient.id} />}
        {activeTab === "assistant" && <AssistantChat patientId={patient.id} />}
        {activeTab === "external-rx" && <ExternalRxPanel patientId={patient.id} />}
      </div>
    </div>
  );
}
