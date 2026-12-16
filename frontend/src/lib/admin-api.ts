/** Zero-PHI Admin Governance API client. */

import { apiFetch } from "./api";
import type { AuthUser, UserRole } from "./auth";

export interface AssignmentOut {
  id: number;
  doctor_id: number;
  doctor_username: string | null;
  doctor_full_name: string | null;
  patient_id: string;
  can_approve: boolean;
  reason: string;
  granted_by: number | null;
  granted_at: string;
  expires_at: string | null;
  revoked_at: string | null;
  is_active: boolean;
}

export interface AdminPatientDoctorOption {
  doctor_id: number;
  username: string;
  full_name: string;
  can_approve: boolean;
  expires_at: string | null;
}

export interface AdminPatientOptionOut {
  patient_id: string;
  active_doctors: AdminPatientDoctorOption[];
}

export interface AdminPhiRequestOut {
  id: number;
  incident_code: string;
  patient_id: string;
  requester_id: number;
  requester_username: string | null;
  requester_role: string | null;
  reason: string;
  resources: string[];
  duration_minutes: number;
  status: string;
  decided_by: number | null;
  decision_note: string | null;
  decided_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface PhiScopeResourceOut {
  resource_type: string;
  resource_id: string;
  version_id: number;
  encounter_id: string | null;
  effective_at: string | null;
  status: string | null;
  code_system: string | null;
  code: string | null;
  code_text: string | null;
  last_updated: string | null;
}

export interface PhiScopeOut {
  request_id: number;
  patient_id: string;
  status: string;
  expires_at: string | null;
  resources: PhiScopeResourceOut[];
}

export interface AiJobOut {
  id: number;
  job_code: string;
  job_type: string;
  patient_id: string | null;
  requested_by: number | null;
  requester_username: string | null;
  parent_job_id: number | null;
  status: string;
  pipeline_version: string;
  error_code: string | NoneOrString;
  error_summary: string | NoneOrString;
  retryable: boolean;
  origin_auth_valid: boolean;
  hitl_status: string;
  duration_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

type NoneOrString = string | null;

export interface AiJobDetailOut extends AiJobOut {
  retry_eligibility: {
    eligible: boolean;
    http_status: number | null;
    reason: string | null;
  };
  child_job_ids: number[];
}

export interface AiJobStatsOut {
  total: number;
  pending: number;
  running: number;
  completed: number;
  failed: number;
  today_total: number;
  today_failed: number;
  reconciled_stale: number;
}

export interface AuditLogOut {
  id: number;
  ts: string;
  user_id: number | null;
  username: string | null;
  action: string;
  result: string;
  patient_id: string | null;
  resource: string | null;
  detail: string | null;
  anomaly_burst: boolean;
  duration_ms: number | null;
  metadata: Record<string, unknown> | null;
}

export interface IngestRunOut {
  id: number;
  started_at: string;
  source_file: string;
  sha256: string;
  patient_id: string | null;
  status: string;
  resource_count: number;
  new_versions: number;
  errors: string[];
}

export const adminApi = {
  listUsers: (params?: { q?: string; role?: string; is_active?: string }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.role) qs.set("role", params.role);
    if (params?.is_active === "true" || params?.is_active === "false") {
      qs.set("is_active", params.is_active);
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<AuthUser[]>(`/admin/users${suffix}`);
  },
  getUser: (userId: number) => apiFetch<AuthUser>(`/admin/users/${userId}`),
  createUser: (payload: {
    username: string;
    password: string;
    full_name: string;
    role: UserRole;
    practitioner_id?: string | null;
  }) =>
    apiFetch<AuthUser>("/admin/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateUser: (userId: number, payload: { is_active?: boolean; role?: UserRole }) =>
    apiFetch<AuthUser>(`/admin/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  revokeUserSessions: (userId: number) =>
    apiFetch<AuthUser>(`/admin/users/${userId}/revoke-sessions`, {
      method: "POST",
    }),

  listPatientOptions: (q?: string) => {
    const suffix = q ? `?q=${encodeURIComponent(q)}` : "";
    return apiFetch<AdminPatientOptionOut[]>(`/admin/patient-options${suffix}`);
  },
  listAssignments: (params?: { doctor_id?: number; patient_id?: string; active_only?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.doctor_id !== undefined) qs.set("doctor_id", String(params.doctor_id));
    if (params?.patient_id) qs.set("patient_id", params.patient_id);
    if (params?.active_only) qs.set("active_only", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<AssignmentOut[]>(`/admin/assignments${suffix}`);
  },
  createAssignment: (payload: {
    doctor_id: number;
    patient_id: string;
    can_approve: boolean;
    reason: string;
    expires_at?: string | null;
  }) =>
    apiFetch<AssignmentOut>("/admin/assignments", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAssignment: (
    assignmentId: number,
    payload: {
      can_approve?: boolean;
      reason?: string;
      expires_at?: string | null;
      clear_expires_at?: boolean;
    },
  ) =>
    apiFetch<AssignmentOut>(`/admin/assignments/${assignmentId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  revokeAssignment: (assignmentId: number) =>
    apiFetch<AssignmentOut>(`/admin/assignments/${assignmentId}`, {
      method: "DELETE",
    }),

  listPhiRequests: (params?: { status?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<AdminPhiRequestOut[]>(`/admin/phi-requests${suffix}`);
  },
  createPhiRequest: (payload: {
    patient_id: string;
    incident_code?: string;
    reason: string;
    resources: string[];
    duration_minutes: number;
  }) =>
    apiFetch<AdminPhiRequestOut>("/admin/phi-requests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  approvePhiRequest: (requestId: number, payload: { duration_minutes?: number; note?: string }) =>
    apiFetch<AdminPhiRequestOut>(`/admin/phi-requests/${requestId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  rejectPhiRequest: (requestId: number, note?: string) =>
    apiFetch<AdminPhiRequestOut>(`/admin/phi-requests/${requestId}/reject`, {
      method: "POST",
      body: JSON.stringify({ note: note || null }),
    }),
  revokePhiRequest: (requestId: number, note?: string) =>
    apiFetch<AdminPhiRequestOut>(`/admin/phi-requests/${requestId}/revoke`, {
      method: "POST",
      body: JSON.stringify({ note: note || null }),
    }),
  getPhiScope: (requestId: number, resourceType?: string) => {
    const suffix = resourceType ? `?resource_type=${encodeURIComponent(resourceType)}` : "";
    return apiFetch<PhiScopeOut>(`/admin/phi-requests/${requestId}/scope${suffix}`);
  },

  getAiJobStats: () => apiFetch<AiJobStatsOut>("/admin/ai-jobs/stats"),
  listAiJobs: (params?: { q?: string; status?: string; window?: string }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.status) qs.set("status", params.status);
    if (params?.window) qs.set("window", params.window);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<AiJobOut[]>(`/admin/ai-jobs${suffix}`);
  },
  getAiJobDetail: (jobId: number) => apiFetch<AiJobDetailOut>(`/admin/ai-jobs/${jobId}`),
  retryAiJob: (jobId: number) =>
    apiFetch<AiJobOut>(`/admin/ai-jobs/${jobId}/retry`, { method: "POST" }),

  listAuditLogs: (params?: {
    q?: string;
    action?: string;
    result?: string;
    anomaly_only?: boolean;
    from_ts?: string;
    to_ts?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.action) qs.set("action", params.action);
    if (params?.result) qs.set("result", params.result);
    if (params?.anomaly_only) qs.set("anomaly_only", "true");
    if (params?.from_ts) qs.set("from_ts", params.from_ts);
    if (params?.to_ts) qs.set("to_ts", params.to_ts);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch<AuditLogOut[]>(`/admin/audit-logs${suffix}`);
  },
  listIngestRuns: (limit = 50) =>
    apiFetch<IngestRunOut[]>(`/admin/ehr/ingest-runs?limit=${limit}`),
};
